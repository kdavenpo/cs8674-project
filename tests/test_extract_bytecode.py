from pathlib import Path

from loader.extract_bytecode import extract, parameters, read_class

# A small javap -v -p listing in the shape javac 17 and javap print it: an annotated field with a
# generic type, an annotated handler with a lambda and a method reference, and a bridge method.
LISTING = """\
Classfile /C:/x/target/classes/a/b/Shop.class
  Compiled from "Shop.java"
public class a.b.Shop extends a.b.Base implements a.b.Named<a.b.Item>
  this_class: #1                          // a/b/Shop
  super_class: #3                         // a/b/Base
Constant pool:
   #1 = Class              #2            // a/b/Shop
{
  private java.util.List<a.b.Item> items;
    descriptor: Ljava/util/List;
    flags: (0x0002) ACC_PRIVATE
    Signature: #9                           // Ljava/util/List<La/b/Item;>;
    RuntimeVisibleAnnotations:
      0: #10(#11=[e#12.#13])
        jakarta.persistence.OneToMany(
          cascade=[Ljakarta/persistence/CascadeType;.ALL]
        )

  public a.b.Shop();
    descriptor: ()V
    flags: (0x0001) ACC_PUBLIC
    Code:
      stack=1, locals=1, args_size=1
         0: aload_0
         1: invokespecial #20                 // Method a/b/Base."<init>":()V
         4: return

  public java.lang.String list(int);
    descriptor: (I)Ljava/lang/String;
    flags: (0x0001) ACC_PUBLIC
    Code:
      stack=2, locals=2, args_size=2
         0: aload_0
         1: invokevirtual #21                 // Method count:()I
         4: invokedynamic #22,  0             // InvokeDynamic #0:get:()Ljava/util/function/Supplier;
         9: invokedynamic #23,  0             // InvokeDynamic #1:apply:()Ljava/util/function/Function;
        14: getfield      #24                 // Field a/b/Item.price:Ljava/math/BigDecimal;
      LocalVariableTable:
        Start  Length  Slot  Name   Signature
            0      20     0  this   La/b/Shop;
            0      20     1     n   I
    RuntimeVisibleAnnotations:
      0: #30(#31=[s#32])
        org.springframework.web.bind.annotation.GetMapping(
          value=["/items"]
        )

  public int count();
    descriptor: ()I
    flags: (0x0001) ACC_PUBLIC
    Code:
      stack=1, locals=1, args_size=1
         0: iconst_0
         1: ireturn

  public java.lang.Object name();
    descriptor: ()Ljava/lang/Object;
    flags: (0x1041) ACC_PUBLIC, ACC_BRIDGE, ACC_SYNTHETIC
    Code:
      stack=1, locals=1, args_size=1
         0: aload_0
         1: invokevirtual #40                 // Method count:()I

  private static a.b.Item lambda$list$0();
    descriptor: ()La/b/Item;
    flags: (0x100a) ACC_PRIVATE, ACC_STATIC, ACC_SYNTHETIC
    Code:
      stack=2, locals=0, args_size=0
         0: new           #41                 // class a/b/Item
         4: invokespecial #42                 // Method a/b/Item."<init>":()V
}
Signature: #50                          // La/b/Base;La/b/Named<La/b/Item;>;
SourceFile: "Shop.java"
RuntimeVisibleAnnotations:
  0: #51()
    org.springframework.stereotype.Controller
BootstrapMethods:
  0: #60 REF_invokeStatic java/lang/invoke/LambdaMetafactory.metafactory:(Ljava/lang/invoke/MethodHandles$Lookup;)Ljava/lang/invoke/CallSite;
    Method arguments:
      #61 ()Ljava/lang/Object;
      #62 REF_invokeStatic a/b/Shop.lambda$list$0:()La/b/Item;
      #63 ()La/b/Item;
  1: #60 REF_invokeStatic java/lang/invoke/LambdaMetafactory.metafactory:(Ljava/lang/invoke/MethodHandles$Lookup;)Ljava/lang/invoke/CallSite;
    Method arguments:
      #61 (Ljava/lang/Object;)Ljava/lang/Object;
      #64 REF_invokeVirtual a/b/Item.getName:()Ljava/lang/String;
      #65 (La/b/Item;)Ljava/lang/String;
"""

def shop():
    return read_class(LISTING.splitlines()[1:], "shop-service")

def test_parameters():
    assert parameters("(ILjava/lang/String;[[J)V") == ["int", "java.lang.String", "long[][]"]

def test_class_header_and_annotations():
    c = shop()
    assert (c["name"], c["kind"], c["service"]) == ("a.b.Shop", "class", "shop-service")
    assert c["superclass"] == "a.b.Base"
    assert c["interfaces"] == ["a.b.Named"]
    assert c["signature_types"] == ["a.b.Base", "a.b.Item", "a.b.Named"]
    assert [a["type"] for a in c["annotations"]] == ["org.springframework.stereotype.Controller"]

def test_field_keeps_its_generic_type_and_cascade():
    (f,) = shop()["fields"]
    assert (f["name"], f["type"], f["signature_types"]) == ("items", "java.util.List", ["a.b.Item"])
    assert f["annotations"] == [{"type": "jakarta.persistence.OneToMany",
                                 "values": "cascade=[Ljakarta/persistence/CascadeType;.ALL]"}]

def test_methods_bridge_and_lambdas_left_out():
    ids = [m["id"] for m in shop()["methods"]]
    assert ids == ["a.b.Shop::a.b.Shop()", "a.b.Shop::list(int)", "a.b.Shop::count()"]
    assert shop()["methods"][0]["name"] == "<init>"

def test_lambda_body_and_method_reference_count_for_the_handler():
    m = shop()["methods"][1]
    assert m["annotations"][0]["values"] == 'value=["/items"]'
    assert [c[:4] for c in m["calls"]] == [["a.b.Shop", "count", [], "invokevirtual"],
                                           ["a.b.Item", "getName", [], "invokevirtual"],
                                           ["a.b.Item", "<init>", [], "invokespecial"]]
    assert "a.b.Item" in m["types"] and "java.math.BigDecimal" in m["types"]

def test_extract_reads_one_file_per_service(tmp_path):
    (tmp_path / "shop-service.javap-v.txt").write_text("\ufeff" + LISTING, encoding="utf-8")
    facts = extract(tmp_path)
    assert [(c["name"], c["service"]) for c in facts["classes"]] == [("a.b.Shop", "shop-service")]


# The spring-patterns fixture: two small services compiled with javac 21 (tests/fixtures/spring-patterns).
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spring-patterns"


def fixture_method(cls, name):
    facts = extract(FIXTURE)
    c = next(c for c in facts["classes"] if c["name"] == cls)
    return next(m for m in c["methods"] if m["name"] == name)


def calls_to(m, name):
    return [c[4] for c in m["calls"] if c[1] == name]


def test_call_arguments_name_their_sources():
    # a constant, a parameter, a field read through a local variable, a string built at runtime
    assert calls_to(fixture_method("demo.orders.OrderEvents", "audited"), "convertAndSend") == \
        [[["const", "AuditQueue"], ["param", 0]]]
    assert calls_to(fixture_method("demo.orders.OrderEvents", "placed"), "send") == \
        [[["field", "demo.orders.OrderEvents", "ordersQueue"], ["dynamic", "apply"]]]
    assert calls_to(fixture_method("demo.orders.OrderEvents", "regional"), "convertAndSend") == \
        [[["dynamic", "makeConcatWithConstants"], ["param", 1]]]


def test_new_objects_and_constants_inside_a_lambda_count_for_the_method():
    m = fixture_method("demo.orders.MessagingConfig", "ordersConsumer")
    assert calls_to(m, "createConsumer") == [[["param", 1]]]
    assert calls_to(m, "setMessageListener") == [[["new", "demo.orders.OrdersListener"]]]
    status = fixture_method("demo.orders.PaymentsClient", "status")
    assert calls_to(status, "path") == [[["const", "/payments/status"]]]
    assert calls_to(status, "queryParam") == [[["const", "id"], None]]   # the lambda's own parameter


def test_a_constructor_records_the_fields_it_sets():
    m = fixture_method("demo.orders.OrderEvents", "<init>")
    assert ["demo.orders.OrderEvents", "ordersQueue", ["param", 2]] in m["stores"]


def test_parameter_annotations():
    m = fixture_method("demo.orders.MessagingConfig", "orderEvents")
    qualifiers = [[a["values"] for a in p] for p in m["parameter_annotations"]]
    assert qualifiers == [[], [], ['value="ordersQueue"'], ['value="unusedQueue"']]


def test_enums_and_records_are_read():
    # an enum's static initializer and its values() call on an array type
    assert fixture_method("demo.orders.Status", "<clinit>")["id"] == "demo.orders.Status::<clinit>()"
    assert fixture_method("demo.orders.OrderView", "id")


def test_return_types_parameter_names_and_varargs():
    binding = fixture_method("demo.shipping.RabbitConfig", "auditBinding")
    assert binding["returns"] == "org.springframework.amqp.core.Binding"
    assert binding["parameter_names"] == ["auditQueue", "events"]          # from the debug information
    container = fixture_method("demo.shipping.RabbitConfig", "container")
    assert calls_to(container, "setQueueNames") == [[["array", [["const", "b2"]]]]]
