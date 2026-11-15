"""
Read the facts the loader needs from `javap -v -p` output of compiled classes (DECISIONS 19, 25).

This replaces Sellami's analyzer: the same facts, read from the class files instead of the source,
so the pipeline runs unchanged on any compiled Spring + JPA system. It only reads facts; every
rule about what they mean (nodes, edges, Spring Data, cascades) stays in loader.load_static.

One javap file per service, named <service>.javap-v.txt. Per class it records:
  name, service, kind (class or interface), superclass, interfaces, the types named in its
  generic signature (Formatter<PetType>, JpaRepository<Owner, Integer>), its annotations,
  its fields (type, the types in the field's generic signature, annotations),
  and its methods: id, name, parameter types, flags, annotations, parameter annotations
  (@Qualifier), the calls it makes (receiver class, method, parameter types, invoke opcode, and
  where each argument comes from: a string constant, a parameter, a field, a new object; see
  Frame), the fields it sets and from what, and the types it names: its own
  parameter, return and local-variable types, the classes it creates, casts to or checks, and
  the classes and types of the fields it reads or writes. A called method's parameter and
  return types are not among them, because the source need not name them
  (pet.getType() == null names no PetType).

Argument sources are what lets the loader follow a queue or a URL from where it is named to where
it is used (DECISIONS 48), in any project; nothing here knows about messaging or HTTP.

Methods javac writes for us are handled as follows: a lambda body (lambda$m$0) is folded into the
method that creates it, so its calls count for that method, as in the source; a method reference
(Pet::getName) is a call from the method that creates it; bridge and other synthetic methods are
left out.

Use from the repo root:
    python -m loader.extract_bytecode data/bytecode/2026-11-07 data/static/2026-11-07/facts.json
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# A class header: "public class a.b.Owner extends a.b.Person implements x.Y<a.b.Z>"
CLASS = re.compile(r"^(?:[\w ]+ )?(class|interface|enum) ([\w.$]+)")
# A member header, two spaces in: a method has "(", a field does not.
MEMBER = re.compile(r"^  (?! )(.*);$")
DESCRIPTOR = re.compile(r"^    descriptor: (\S+)")
FLAGS = re.compile(r"^    flags: \(0x[0-9a-f]+\)(.*)")
SIGNATURE = re.compile(r"^\s*Signature: #\d+\s+// (\S+)")
SUPER = re.compile(r"^  super_class: #\d+\s+// (\S+)")
# An instruction with a constant-pool comment: "  12: invokevirtual #7  // Method a/B.c:(I)V"
INSTRUCTION = re.compile(r"^\s+\d+: (\w+)\s+#\d+(?:,\s*\d+)?\s+// (\w+) (.*)$")
# A member reference; an array's methods are written with the array type quoted: "[La/B;".clone
MEMBER_REF = re.compile(r'^(?:("\[[^"]+"|[\w/$]+)\.)?("?[\w$<>]+"?):(\S+)$')
INVOKE_DYNAMIC = re.compile(r"^#(\d+):")
BOOTSTRAP = re.compile(r"^  (\d+): #\d+ REF_\w+ ([\w/$]+)\.(\w+):")
HANDLE = re.compile(r"^      #\d+ REF_(\w+) ([\w/$]+)\.(\"?[\w$<>]+\"?):(\S+)$")
# A LocalVariableTable row: start, length, slot, name, type
LOCAL = re.compile(r"^\s+(\d+)\s+\d+\s+(\d+)\s+(\S+)\s+(\S+)$")
# Any instruction: "   4: aload_1", "  22: aload  4", "  10: ldc  #27  // String audit"
OPCODE = re.compile(r"^\s+\d+: ([a-z]\w*)\s*(.*)$")
LOAD = re.compile(r"^[ailfd]load(?:_(\d))?$")
STORE = re.compile(r"^[ailfd]store(?:_(\d))?$")
# A type in a descriptor or a generic signature: Lorg/x/Owner; or Lorg/x/Owner<...
OBJECT_TYPE = re.compile(r"L([\w/$]+)[;<]")
PARAMS = re.compile(r"\[*(?:L[\w/$]+;|[BCDFIJSZ])")
PRIMITIVE = {"B": "byte", "C": "char", "D": "double", "F": "float",
             "I": "int", "J": "long", "S": "short", "Z": "boolean"}

def erase(text):
    """Drop generic arguments: Formatter<a.b.PetType> becomes Formatter."""
    while re.search(r"<[^<>]*>", text):
        text = re.sub(r"<[^<>]*>", "", text)
    return text


def dotted(name):
    return name.replace("/", ".")


def owner_of(ref_owner, cls):
    """The class a member reference names: javap leaves out the class being printed, and an
    array's methods (clone, as an enum's values() uses) are Object's."""
    if not ref_owner:
        return cls
    return "java.lang.Object" if ref_owner.startswith('"[') else dotted(ref_owner)


def java_type(descriptor):
    """One descriptor type to its Java name: [Ljava/lang/String; -> java.lang.String[]."""
    dims = len(descriptor) - len(descriptor.lstrip("["))
    base = descriptor[dims:]
    name = dotted(base[1:-1]) if base.startswith("L") else PRIMITIVE[base]
    return name + "[]" * dims


def parameters(descriptor):
    """Parameter types of a method descriptor: (ILjava/lang/String;)V -> [int, java.lang.String]."""
    return [java_type(p) for p in PARAMS.findall(descriptor[1:descriptor.index(")")])]


def named_types(text):
    """Every class named in a descriptor or generic signature."""
    return {dotted(t) for t in OBJECT_TYPE.findall(text)}


def indent(line):
    return len(line) - len(line.lstrip())


# Where a value on the operand stack came from, as far as one method's straight-line code shows:
#   ["const", "audit"]          a string constant        ["param", 1]      the method's 2nd parameter
#   ["this"]                    the object itself         ["field", "a.B", "orders"]   a field read
#   ["new", "a.B"]              an object created here    ["call", "a.B", "find"]      a call's result
#   ["class", "a.B"]            a class literal           ["dynamic", "apply"]         a lambda etc.
#   None                        anything else, or not known
BINARY = {f"{t}{op}" for t in "ilfd" for op in ("add", "sub", "mul", "div", "rem")} | \
         {f"{t}{op}" for t in "il" for op in ("and", "or", "xor", "shl", "shr", "ushr")} | \
         {"lcmp", "fcmpl", "fcmpg", "dcmpl", "dcmpg"}
UNARY = {"ineg", "lneg", "fneg", "dneg", "arraylength", "instanceof", "newarray"} | \
        {f"{a}2{b}" for a in "ilfd" for b in "ilfdbcs" if a != b}
PUSH_VALUE = {"aconst_null", "bipush", "sipush"}
PUSH_VALUE_PREFIX = ("iconst_", "lconst_", "fconst_", "dconst_")
POP = {"pop": 1, "pop2": 1, "monitorenter": 1, "monitorexit": 1, "ifeq": 1, "ifne": 1, "iflt": 1,
       "ifge": 1, "ifgt": 1, "ifle": 1, "ifnull": 1, "ifnonnull": 1, "if_icmpeq": 2, "if_icmpne": 2,
       "if_icmplt": 2, "if_icmpge": 2, "if_icmpgt": 2, "if_icmple": 2, "if_acmpeq": 2, "if_acmpne": 2,
       "iastore": 3, "lastore": 3, "fastore": 3, "dastore": 3, "bastore": 3,
       "castore": 3, "sastore": 3}
ARRAY_LOAD = {"iaload", "laload", "faload", "daload", "aaload", "baload", "caload", "saload"}
END = {"goto", "goto_w", "return", "ireturn", "lreturn", "freturn", "dreturn", "areturn", "athrow",
       "tableswitch", "lookupswitch"}


class Frame:
    """The operand stack and local variables of one method, followed instruction by instruction
    to know where each call's arguments come from. Straight-line only: after a jump or a return
    the stack is not known, and an instruction it does not model empties it, so it errs toward
    "not known" rather than a wrong source."""

    def __init__(self, params, static):
        self.local, slot, self.param_at = {}, 0, {}
        if not static:
            self.local[0], slot = ["this"], 1
        for i, p in enumerate(params):
            self.local[slot], self.param_at[slot] = ["param", i], i
            slot += 2 if p in ("long", "double") else 1
        self.stack, self.stores = [], []

    def pop(self, n=1):
        out = [self.stack.pop() if self.stack else None for _ in range(n)]
        return out[::-1]

    def push(self, value):
        self.stack.append(value)

    def step(self, cls, opcode, rest, kind, ref):
        """Apply one instruction; for a call, return the sources of its arguments."""
        load, store = LOAD.match(opcode), STORE.match(opcode)
        if load:
            self.push(self.local.get(int(load.group(1) or rest.split()[0])))
        elif store:
            self.local[int(store.group(1) or rest.split()[0])] = self.pop()[0]
        elif opcode in PUSH_VALUE or opcode.startswith(PUSH_VALUE_PREFIX):
            self.push(None)
        elif opcode.startswith("ldc"):
            self.push(["const", ref] if kind == "String" else
                      ["class", dotted(ref.strip('"'))] if kind == "class" else None)
        elif opcode in ("getfield", "getstatic"):
            if opcode == "getfield":
                self.pop()
            m = MEMBER_REF.match(ref)
            self.push(["field", owner_of(m.group(1), cls), m.group(2)])
        elif opcode in ("putfield", "putstatic"):
            value = self.pop()[0]
            if opcode == "putfield":
                self.pop()
            m = MEMBER_REF.match(ref)
            self.stores.append([owner_of(m.group(1), cls), m.group(2), value])
        elif opcode == "new":
            self.push(["new", dotted(ref)])
        elif opcode == "anewarray":                 # an array of objects: varargs such as ("a", "b")
            self.pop()
            self.push(["array", []])
        elif opcode == "aastore":
            array, _, value = self.pop(3)
            if array and array[0] == "array":
                array[1].append(value)
        elif opcode == "dup":
            self.push(self.stack[-1] if self.stack else None)
        elif opcode == "dup_x1":
            a, b = self.pop(2)
            self.stack += [b, a, b]
        elif opcode == "swap":
            a, b = self.pop(2)
            self.stack += [b, a]
        elif opcode.startswith("invoke") and opcode != "invokedynamic":
            m = MEMBER_REF.match(ref)
            args = self.pop(len(parameters(m.group(3))))
            if opcode != "invokestatic":
                self.pop()
            if not m.group(3).endswith(")V"):
                self.push(["call", owner_of(m.group(1), cls), m.group(2).strip('"')])
            return args
        elif opcode == "invokedynamic":
            _, name, descriptor = ref.split(":", 2)
            self.pop(len(parameters(descriptor)))
            self.push(["dynamic", name])
        elif opcode == "checkcast" or opcode in ("iinc", "nop"):
            pass
        elif opcode in UNARY:
            self.pop()
            self.push(None)
        elif opcode in BINARY or opcode in ARRAY_LOAD:
            self.pop(2)
            self.push(None)
        elif opcode in POP:
            self.pop(POP[opcode])
        elif opcode in END:
            self.stack = []
        else:                                     # not modelled (dup2, multianewarray, ...)
            self.stack = []
        return None


def parameter_annotations(lines, i):
    """The annotations under RuntimeVisibleParameterAnnotations on line i, one list per parameter.
    Returns ([[{"type", "values"}], ...], the line after the attribute)."""
    found, depth, i = [], indent(lines[i]), i + 1
    while i < len(lines) and indent(lines[i]) > depth and lines[i].strip().startswith("parameter "):
        listed, i = annotations(lines, i)
        found.append(listed)
    return found, i


def annotations(lines, i):
    """The annotations under the RuntimeVisibleAnnotations attribute on line i.

    javap prints each one as an index line ("0: #8(#9=s#5)"), then the decoded annotation:
    its type, and, if it has values, the values one per line and a ")" at the type's indent.
    Returns ([{"type", "values"}], the line after the attribute).
    """
    found, depth, i = [], indent(lines[i]), i + 1
    while i < len(lines) and indent(lines[i]) > depth:
        decoded = lines[i + 1]
        values, i = [], i + 2
        if decoded.endswith("("):
            while not (lines[i].strip() == ")" and indent(lines[i]) == indent(decoded)):
                values.append(lines[i].strip())
                i += 1
            i += 1
        found.append({"type": decoded.strip().rstrip("("), "values": "\n".join(values)})
    return found, i


def split_classes(text):
    """The javap output of one file, one block of lines per class."""
    blocks = re.split(r"(?m)^Classfile ", text)
    return [b.splitlines() for b in blocks[1:]]


def read_class(lines, service):
    header = next(l for l in lines if CLASS.match(l))
    kind, name = CLASS.match(header).groups()
    # An interface "extends" its interfaces; a class "implements" them.
    listed = re.search(r" extends (.*)$" if kind == "interface" else r" implements (.*)$", erase(header))
    cls = {"name": name, "service": service, "kind": kind, "superclass": None,
           "interfaces": [t.strip() for t in listed.group(1).split(",")] if listed else [],
           "signature_types": [], "annotations": []}
    i = 0
    members, bootstraps, handles = defaultdict(list), {}, defaultdict(list)
    while i < len(lines):
        line = lines[i]
        if SUPER.match(line) and kind != "interface":
            cls["superclass"] = dotted(SUPER.match(line).group(1))
        if line == "{":
            i += 1
            while lines[i] != "}":
                m = MEMBER.match(lines[i])
                if m and i + 1 < len(lines) and DESCRIPTOR.match(lines[i + 1]):
                    kind_of, member, i = read_member(lines, i, m.group(1), name)
                    members[kind_of].append(member)
                else:
                    i += 1
        elif line.startswith("Signature: "):
            cls["signature_types"] = sorted(named_types(SIGNATURE.match(line).group(1)) - {"java.lang.Object"})
        elif line == "RuntimeVisibleAnnotations:":
            cls["annotations"], i = annotations(lines, i)
            continue
        elif line == "BootstrapMethods:":
            i += 1
            current = None
            while i < len(lines) and lines[i].startswith(" "):
                b = BOOTSTRAP.match(lines[i])
                h = HANDLE.match(lines[i])
                if b:
                    current = int(b.group(1))
                    bootstraps[current] = b.group(3)
                elif h and current is not None:
                    handles[current].append(h.groups())
                i += 1
            continue
        i += 1

    cls["fields"] = members["field"]
    cls["methods"] = fold_lambdas(name, members["method"], bootstraps, handles)
    return cls


def read_member(lines, i, header, cls):
    """A field or a method of class cls, from its header line to the next blank line at member
    level. Returns ("field" or "method", the member, the line after it)."""
    descriptor = DESCRIPTOR.match(lines[i + 1]).group(1)
    flags = FLAGS.match(lines[i + 2]).group(1) if FLAGS.match(lines[i + 2]) else ""
    member = {"annotations": [], "flags": [f.strip() for f in flags.split(",") if f.strip()]}
    types = named_types(descriptor)
    kind_of = "method" if descriptor.startswith("(") else "field"     # "static {}" is a method too
    if kind_of == "field":
        member.update(name=header.split()[-1], type=java_type(descriptor))
    else:
        # a constructor is named after its class; a static initializer ("static {}") is <clinit>
        name = header[:header.index("(")].split()[-1] if "(" in header else "<clinit>"
        member.update(name=name, parameters=parameters(descriptor), returns=java_type(descriptor[descriptor.index(")") + 1:])
                      if not descriptor.endswith(")V") else "void", parameter_names=[None] * len(parameters(descriptor)),
                      calls=[], dynamic=[])
        frame = Frame(member["parameters"], "ACC_STATIC" in flags)
    i += 2
    while i < len(lines) and lines[i].strip() and lines[i] != "}":
        line = lines[i]
        if line.startswith("    Signature: "):
            types |= named_types(SIGNATURE.match(line).group(1))
        elif line == "    RuntimeVisibleAnnotations:":
            member["annotations"], i = annotations(lines, i)
            continue
        elif line == "    RuntimeVisibleParameterAnnotations:":
            member["parameter_annotations"], i = parameter_annotations(lines, i)
            continue
        elif kind_of == "method":
            ins = INSTRUCTION.match(line)
            local = LOCAL.match(line)
            op = OPCODE.match(line)
            args = frame.step(cls, op.group(1), op.group(2), *(ins.groups()[1:] if ins else (None, None))) \
                if op else None
            if ins:
                opcode, kind, ref = ins.groups()
                if kind in ("Method", "InterfaceMethod"):
                    m = MEMBER_REF.match(ref)
                    owner = owner_of(m.group(1), None) if m.group(1) else None
                    member["calls"].append([owner, m.group(2).strip('"'), parameters(m.group(3)), opcode, args])
                elif kind == "Field":
                    m = MEMBER_REF.match(ref)
                    if m.group(1):
                        types.add(owner_of(m.group(1), cls))
                    types |= named_types(m.group(3))
                elif kind == "class":
                    ref = ref.strip('"')
                    types |= named_types(ref) if ref.startswith("[") else {dotted(ref)}
                elif kind == "InvokeDynamic":
                    member["dynamic"].append(int(INVOKE_DYNAMIC.match(ref).group(1)))
            elif local:
                start, slot, local_name, local_type = local.groups()
                types |= named_types(local_type)
                if start == "0" and int(slot) in frame.param_at and PARAMS.fullmatch(local_type):   # a parameter's name (-g)
                    member["parameter_names"][frame.param_at[int(slot)]] = local_name
        i += 1
    if kind_of == "field":     # the types inside the field's generics: List<Pet> -> Pet
        member["signature_types"] = sorted(types - named_types(descriptor))
    else:
        member["types"] = types
        member["stores"] = frame.stores        # the fields it sets, and where each value comes from
    return kind_of, member, i


def key(m):
    return m["name"], tuple(m["parameters"])


def fold_lambdas(cls, methods, bootstraps, handles):
    """Fold each lambda body into the method that creates it; record method references as calls.

    A method's id is written as the analyzer wrote it, Class::name(param,types), with a
    constructor's name the class's full name, so the node ids do not change; its name is <init>.
    """
    for m in methods:
        m["id"] = f"{cls}::{m['name']}({','.join(m['parameters'])})"
        if m["name"] == cls:
            m["name"] = "<init>"

    # The method each lambda body belongs to, following nested lambdas out to a real method.
    creator = {}
    for m in methods:
        for k in m["dynamic"]:
            if bootstraps.get(k) != "metafactory":
                continue                        # string concatenation and the like
            for ref_kind, owner, name, descriptor in handles[k]:
                target = (name.strip('"'), tuple(parameters(descriptor)))
                if dotted(owner) == cls and name.startswith("lambda$"):
                    creator[target] = m
                else:                           # a method reference: a call from m
                    m["calls"].append([dotted(owner), name.strip('"'), list(target[1]), ref_kind.lower(), None])
    kept = []
    for m in methods:
        if key(m) in creator:
            outer = m
            while key(outer) in creator:        # nested lambdas: out to the real method
                outer = creator[key(outer)]
            # A lambda's parameters and "this" are its own (captured values), not the outer method's.
            outer["calls"] += [call[:4] + [None if call[4] is None else
                                           [None if a and a[0] in ("param", "this") else a for a in call[4]]]
                               for call in m["calls"]]
            outer["types"] |= m["types"]
        elif not {"ACC_SYNTHETIC", "ACC_BRIDGE"} & set(m["flags"]):
            kept.append(m)
    for m in kept:
        for call in m["calls"]:
            call[0] = call[0] or cls            # javap leaves out the class being printed
        m["types"] = sorted(m["types"] - {"java.lang.Object"})
        del m["dynamic"]
    return kept


def extract(bytecode):
    classes = []
    for path in sorted(Path(bytecode).glob("*.javap-v.txt")):
        service = path.name.removesuffix(".javap-v.txt")
        for lines in split_classes(path.read_text(encoding="utf-8-sig")):
            if not lines[0].endswith("package-info.class"):     # package annotations only
                classes.append(read_class(lines, service))
    return {"source": str(bytecode), "classes": classes}


def main(bytecode, out):
    facts = extract(bytecode)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(facts, indent=1), encoding="utf-8")
    methods = sum(len(c["methods"]) for c in facts["classes"])
    calls = sum(len(m["calls"]) for c in facts["classes"] for m in c["methods"])
    print(f"{len(facts['classes'])} classes, {methods} methods, {calls} calls -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

