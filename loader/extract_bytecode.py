"""
Read the facts the loader needs from `javap -v -p` output of compiled classes (DECISIONS 19, 25).

This replaces Sellami's analyzer: the same facts, read from the class files instead of the source,
so the pipeline runs unchanged on any compiled Spring + JPA system. It only reads facts; every
rule about what they mean (nodes, edges, Spring Data, cascades) stays in loader.load_static.

One javap file per service, named <service>.javap-v.txt. Per class it records:
  name, service, kind (class or interface), superclass, interfaces, the types named in its
  generic signature (Formatter<PetType>, JpaRepository<Owner, Integer>), its annotations,
  its fields (type, the types in the field's generic signature, annotations),
  and its methods: id, name, parameter types, flags, annotations, the calls it makes
  (receiver class, method, parameter types, invoke opcode), and the types it names: its own
  parameter, return and local-variable types, the classes it creates, casts to or checks, and
  the classes and types of the fields it reads or writes. A called method's parameter and
  return types are not among them, because the source need not name them
  (pet.getType() == null names no PetType).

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
MEMBER_REF = re.compile(r'^(?:([\w/$]+)\.)?("?[\w$<>]+"?):(\S+)$')
INVOKE_DYNAMIC = re.compile(r"^#(\d+):")
BOOTSTRAP = re.compile(r"^  (\d+): #\d+ REF_\w+ ([\w/$]+)\.(\w+):")
HANDLE = re.compile(r"^      #\d+ REF_(\w+) ([\w/$]+)\.(\"?[\w$<>]+\"?):(\S+)$")
LOCAL = re.compile(r"^\s+\d+\s+\d+\s+\d+\s+\S+\s+(\S+)$")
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
    cls = {"name": name, "service": service, "kind": kind, "superclass": None, 
           "interfaces": [], "signature_types": [], "annotations": [],
           "fields": [], "methods": []}
    # An interface "extends" its interfaces; a class "implements" them.
    listed = re.search(r" extends (.*)$" if kind == "interface" else r" implements (.*)$", erase(header))
    cls["interfaces"] = [t.strip() for t in listed.group(1).split(",")] if listed else []

    i = 0 
    members, bootstraps, handles = [], {}, defaultdict(list)
    while i < len(lines):
        line = lines[i]
        if SUPER.match(line) and kind != "interface":
            cls["superclass"] = dotted(SUPER.match(line).group(1))
        if line == "{":
            i += 1
            while lines[i] != "}":
                m = MEMBER.match(lines[i])
                if m and i + 1 < len(lines) and DESCRIPTOR.match(lines[i + 1]):
                    member, i = read_member(lines, i, m.group(1))
                    members.append(member)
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

    fields = [m for m in members if m["member"] == "field"]
    methods = [m for m in members if m["member"] == "method"]
    for f in fields:
        del f["member"]
    cls["fields"] = fields
    cls["methods"] = fold_lambdas(name, methods, bootstraps, handles)
    return cls


def read_member(lines, i, header): 
    """A field or a method, from its header line to the next blank line at member level."""
    descriptor = DESCRIPTOR.match(lines[i + 1]).group(1)
    flags = FLAGS.match(lines[i + 2]).group(1) if FLAGS.match(lines[i + 2]) else ""
    member = {"annotations": [], "flags": [f.strip() for f in flags.split(",") if f.strip()]}
    types = named_types(descriptor)
    if "(" not in header:
        member.update(member="field", name=header.split()[-1], type=java_type(descriptor))
    else:
        name = header[:header.index("(")].split()[-1]     # a constructor is named after its class
        member.update(member="method", name=name, parameters=parameters(descriptor),
                      calls=[], dynamic=[])
    i += 2
    while i < len(lines) and lines[i].strip() and lines[i] != "}":
        line = lines[i]
        if line.startswith("    Signature: "):
            types |= named_types(SIGNATURE.match(line).group(1))
        elif line == "    RuntimeVisibleAnnotations:":
            member["annotations"], i = annotations(lines, i)
            continue
        elif member["member"] == "method":
            ins = INSTRUCTION.match(line)
            local = LOCAL.match(line)
            if ins:
                opcode, kind, ref = ins.groups()
                if kind in ("Method", "InterfaceMethod"):
                    m = MEMBER_REF.match(ref)
                    owner = dotted(m.group(1)) if m.group(1) else None
                    member["calls"].append([owner, m.group(2).strip('"'), parameters(m.group(3)), opcode])
                elif kind == "Field":
                    m = MEMBER_REF.match(ref)
                    if m.group(1):
                        types.add(dotted(m.group(1)))
                    types |= named_types(m.group(3))
                elif kind == "class":
                    ref = ref.strip('"')
                    types |= named_types(ref) if ref.startswith("[") else {dotted(ref)}
                elif kind == "InvokeDynamic":
                    member["dynamic"].append(int(INVOKE_DYNAMIC.match(ref).group(1)))
            elif local:
                types |= named_types(local.group(1))
        i += 1
    if member["member"] == "field":     # the types inside the field's generics: List<Pet> -> Pet
        member["signature_types"] = sorted(types - named_types(descriptor))
    else:
        member["types"] = types
    return member, i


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
                    m["calls"].append([dotted(owner), name.strip('"'), list(target[1]), ref_kind.lower()])
    kept = []
    for m in methods:
        key = (m["name"], tuple(m["parameters"]))
        if key in creator:
            outer = creator[key]
            while (outer["name"], tuple(outer["parameters"])) in creator:
                outer = creator[outer["name"], tuple(outer["parameters"])]
            outer["calls"] += m["calls"]
            outer["types"] |= m["types"]
        elif "ACC_SYNTHETIC" not in m["flags"] and "ACC_BRIDGE" not in m["flags"]:
            kept.append(m)
    for m in kept:
        for call in m["calls"]:
            call[0] = call[0] or cls            # javap leaves out the class being printed
        m["types"] = sorted(m["types"] - {"java.lang.Object"})
        del m["dynamic"], m["member"]
    return kept


def extract(bytecode):
    classes = []
    for path in sorted(Path(bytecode).glob("*.javap-v.txt")):
        service = path.name.removesuffix(".javap-v.txt")
        for lines in split_classes(path.read_text(encoding="utf-8-sig")):
            if not lines[0].endswith("package-info.class"):         # package annotations only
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

