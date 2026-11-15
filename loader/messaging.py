"""
Queues: who sends to them and who listens on them, in any Spring project (DECISIONS 23, 33, 49).

Tables say what to look for: the library methods that send (SENDERS, RABBIT_SENDERS), the
annotations that make a method a listener (LISTENERS), and the calls that attach a listener by
hand (a consumer or listener container for some queues, then setMessageListener). Each
destination is followed back, through the argument facts of DECISIONS 48, to where it is named:

    a string constant              "OrdersQueue"
    a field                        the constructor parameter that set it, then each `new` of the class
    a @Bean method's parameter     its @Qualifier; else the bean of its type (of its name, if several)
    any other parameter            the arguments its callers pass
    a call to a @Bean method       that bean
    a @Bean of a destination       the one string it passes on (createQueue("OrdersQueue"),
                                   new Queue("labels")), else its name, which still joins both sides

RabbitMQ sends to an exchange with a routing key, not to a queue. Its topology is read from the
code (exchange beans and their types, Binding beans built with BindingBuilder or new Binding, and
bindings declared on @RabbitListener) and each send is delivered as the broker would: the default
exchange to the queue named by the key, a direct exchange to queues bound with that key, a topic
exchange to those whose pattern matches, a fanout exchange to every bound queue.

Added to the database: a queue node per queue; publishes (sending method -> queue); subscribes
(listening method -> queue); and a calls edge from each sender to each listener of the same
queue, measure "via_queue" (DECISIONS 33). Whatever cannot be placed is returned as a report.
"""
import re
from collections import Counter, defaultdict

# (class, method) of a send whose destination is its first argument. A send to a template's
# default destination has none, so it cannot be placed and is reported.
SENDERS = {(cls, m) for cls in ("org.springframework.jms.core.JmsTemplate",
                                "org.springframework.jms.core.JmsOperations",
                                "org.springframework.jms.core.JmsMessagingTemplate")
           for m in ("send", "convertAndSend", "sendAndReceive", "convertSendAndReceive")} | {
    ("jakarta.jms.Session", "createProducer"), ("javax.jms.Session", "createProducer"),
    ("org.springframework.kafka.core.KafkaTemplate", "send"),
    ("org.springframework.kafka.core.KafkaOperations", "send"),
    ("org.springframework.cloud.stream.function.StreamBridge", "send")}
# RabbitMQ: (routingKey, message) to the template's exchange, or (exchange, routingKey, message).
RABBIT_SENDERS = {(cls, m) for cls in ("org.springframework.amqp.rabbit.core.RabbitTemplate",
                                       "org.springframework.amqp.core.AmqpTemplate",
                                       "org.springframework.amqp.rabbit.core.RabbitOperations")
                  for m in ("send", "convertAndSend", "convertSendAndReceive")}

# Annotation that makes a method (or, for RabbitMQ, a class) a listener -> the attribute naming its queues.
LISTENERS = {"org.springframework.jms.annotation.JmsListener": "destination",
             "org.springframework.kafka.annotation.KafkaListener": "topics",
             "org.springframework.amqp.rabbit.annotation.RabbitListener": "queues"}
RABBIT_LISTENER = "org.springframework.amqp.rabbit.annotation.RabbitListener"
RABBIT_HANDLER = "org.springframework.amqp.rabbit.annotation.RabbitHandler"

# Attaching a listener by hand: calls that name the queues listened on, and setMessageListener.
CONSUMES = {("jakarta.jms.Session", "createConsumer"), ("javax.jms.Session", "createConsumer")} | {
    (f"org.springframework.{pkg}.{cls}", m)
    for pkg, classes, methods in (
        ("jms.listener", ("DefaultMessageListenerContainer", "SimpleMessageListenerContainer"),
         ("setDestination", "setDestinationName")),
        ("amqp.rabbit.listener", ("SimpleMessageListenerContainer", "DirectMessageListenerContainer"),
         ("setQueueNames", "setQueues")))
    for cls in classes for m in methods}
ADAPTERS = {"org.springframework.jms.listener.adapter.MessageListenerAdapter",
            "org.springframework.amqp.rabbit.listener.adapter.MessageListenerAdapter"}
ADAPTER_DEFAULT = "handleMessage"         # the delegate's method when an adapter names none
LISTENER_METHOD = "onMessage"             # of the MessageListener interfaces

# RabbitMQ topology: exchange classes and builder methods -> exchange type.
EXCHANGES = {f"org.springframework.amqp.core.{t.capitalize()}Exchange": t for t in ("direct", "topic", "fanout", "headers")}
EXCHANGE_BUILDER = {f"{t}Exchange": t for t in ("direct", "topic", "fanout", "headers")}
BINDING_BUILDER = "org.springframework.amqp.core.BindingBuilder"
BINDING = "org.springframework.amqp.core.Binding"

BEAN = "org.springframework.context.annotation.Bean"
QUALIFIER = "org.springframework.beans.factory.annotation.Qualifier"
QUOTED = re.compile(r'"([^"]*)"')
BEAN_NAME = re.compile(r"^#\{(\w+)\.name\}$")     # SpEL naming a queue bean: "#{labelsQueue.name}"
DEPTH = 6                                         # how many steps back a destination is followed

EDGE = ("INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
        "VALUES (?, ?, ?, 'static', 'method', ?, ?, ?)")


def attribute(annotation, name):
    """The quoted strings of one top-level attribute of an annotation: topics=["a","b"] -> [a, b]."""
    line = next((l for l in annotation["values"].splitlines() if l.startswith(name + "=")), "")
    return QUOTED.findall(line)


def args_of(call):
    """Where a call's arguments come from; None in facts extracted before DECISIONS 48."""
    return call[4] if len(call) > 4 else None


def short(method_id):
    cls, rest = method_id.split("::", 1)
    return f"{cls.rsplit('.', 1)[-1]}.{rest.split('(')[0]}"


def topic_match(pattern, key):
    """A RabbitMQ topic binding, word by word: * is one word, # is zero or more."""
    p, k = pattern.split("."), key.split(".")

    def match(i, j):
        if i == len(p):
            return j == len(k)
        if p[i] == "#":
            return any(match(i + 1, n) for n in range(j, len(k) + 1))
        return j < len(k) and p[i] in ("*", k[j]) and match(i + 1, j + 1)
    return match(0, 0)


class Wiring:
    """The facts, indexed to follow a value back to where it is named."""

    def __init__(self, facts):
        self.classes = {c["name"]: c for c in facts}
        self.beans = {}                          # bean name -> its @Bean method
        self.callers = defaultdict(list)         # (class, method name) -> [(calling method, args)]
        self.set_by = defaultdict(set)           # (class, field) -> constructor parameters that set it
        for c in facts:
            for m in c["methods"]:
                for a in m["annotations"]:
                    if a["type"] == BEAN:
                        for name in attribute(a, "value") + attribute(a, "name") or [m["name"]]:
                            self.beans[name] = m
                for call in m["calls"]:
                    self.callers[call[0], call[1]].append((m, args_of(call)))
                if m["name"] == "<init>":
                    for owner, field, value in m.get("stores", []):
                        if value and value[0] == "param":
                            self.set_by[owner, field].add(value[1])

    def destinations(self, source, method, depth=DEPTH):
        """The names (or "bean:<name>") a value can stand for; empty if it cannot be placed."""
        if not source or depth == 0:
            return set()
        kind = source[0]
        if kind == "const":
            return {source[1]}
        if kind == "array":                      # varargs: setQueueNames("a", "b")
            return set().union(*[self.destinations(s, method, depth - 1) for s in source[1]])
        if kind == "field":
            return set().union(*[self.passed(source[1], "<init>", i, depth) for i in self.set_by[source[1], source[2]]])
        if kind == "param" and method in self.beans.values():
            return set().union(*[self.bean(n) for n in self.injected(method, source[1])])
        if kind == "param":
            return self.passed(method["id"].split("::")[0], method["name"], source[1], depth)
        if kind == "call":                       # calling a @Bean method directly
            return set().union(*[self.bean(n) for n, b in self.beans.items()
                                 if b["id"].startswith(f"{source[1]}::{source[2]}(")])
        return set()

    def injected(self, method, i):
        """The bean Spring passes as parameter i of a @Bean method: by @Qualifier, else the one bean
        of that type, else the one of that type with the parameter's name."""
        listed = method.get("parameter_annotations", [])
        named = [q for a in (listed[i] if i < len(listed) else []) if a["type"] == QUALIFIER for q in attribute(a, "value")]
        if named:
            return named
        typed = [n for n, b in self.beans.items() if b.get("returns") == method["parameters"][i]]
        names = method.get("parameter_names") or []
        return typed if len(typed) == 1 else [n for n in typed if i < len(names) and n == names[i]]

    def passed(self, cls, name, i, depth):
        """What the callers of cls.name pass as argument i."""
        return set().union(*[self.destinations(args[i], caller, depth - 1)
                             for caller, args in self.callers[cls, name] if args and i < len(args)])

    def bean(self, name):
        """A destination bean: the one string it passes on, else its own name."""
        m = self.beans.get(name)
        if m is None:
            return set()
        named = {a[1] for call in m["calls"] for a in (args_of(call) or []) if a and a[0] == "const"}
        return named if len(named) == 1 else {f"bean:{name}"}

    def queue_names(self, names):
        """Queue names as a listener annotation gives them: a SpEL bean reference is resolved; a
        property placeholder (${...}) or other expression cannot be and is left out."""
        found = set()
        for n in names:
            ref = BEAN_NAME.match(n)
            found |= self.bean(ref.group(1)) if ref else set() if "{" in n else {n}
        return found

    def handlers(self, cls, name):
        """The ids of the methods of that name in an analyzed class (any parameters)."""
        return [m["id"] for m in self.classes.get(cls, {}).get("methods", []) if m["name"] == name]


class Rabbit:
    """RabbitMQ's exchanges and bindings, as declared in the code, to deliver a send to its queues."""

    def __init__(self, facts, w):
        self.types, self.bindings = {}, []      # exchange -> type; [(queue, exchange, key or None)]
        self.default = ""                       # the templates' exchange, if one is set
        for c in facts:
            for m in c["methods"]:
                current = None                  # the BindingBuilder chain being read
                for call in m["calls"]:
                    owner, name, args = call[0], call[1], args_of(call) or []
                    first = w.destinations(args[0], m) if args else set()
                    if owner in EXCHANGES and name == "<init>":
                        self.types.update({x: EXCHANGES[owner] for x in first})
                    elif owner == "org.springframework.amqp.core.ExchangeBuilder" and name in EXCHANGE_BUILDER:
                        self.types.update({x: EXCHANGE_BUILDER[name] for x in first})
                    elif (owner, name) == ("org.springframework.amqp.rabbit.core.RabbitTemplate", "setExchange"):
                        self.default = next(iter(first), "")
                    elif owner == BINDING_BUILDER and name == "bind":
                        current = {"queues": first, "exchanges": set(), "key": None}
                        self.bindings.append(current)
                    elif owner.startswith(BINDING_BUILDER + "$") and name == "to" and current:
                        current["exchanges"] = first
                    elif owner.startswith(BINDING_BUILDER + "$") and name == "with" and current:
                        current["key"] = next(iter(first), "?")
                    elif owner == BINDING and name == "<init>" and len(args) >= 4:   # new Binding(queue, type, exchange, key, ...)
                        self.bindings.append({"queues": first, "exchanges": w.destinations(args[2], m),
                                              "key": next(iter(w.destinations(args[3], m)), "?")})
        self.bindings = [(q, x, b["key"]) for b in self.bindings for q in b["queues"] for x in b["exchanges"]]
        for item in [c for c in facts] + [m for c in facts for m in c["methods"]]:   # bindings on @RabbitListener
            for a in item["annotations"]:
                if a["type"] == RABBIT_LISTENER:
                    for queues, exchange, kind, keys in declared(a, w):
                        self.types.setdefault(exchange, kind)
                        self.bindings += [(q, exchange, k) for q in queues for k in keys]

    def listened(self, annotation, w):
        """The queues a @RabbitListener listens on: those it names and those its bindings declare."""
        return w.queue_names(attribute(annotation, "queues")) | {q for queues, *_ in declared(annotation, w) for q in queues}

    def deliver(self, exchange, keys):
        """The queues a message to an exchange with these routing keys reaches."""
        if exchange == "":
            return set(keys)                     # the default exchange: the queue named by the key
        kind = self.types.get(exchange, "direct")
        return {q for q, x, k in self.bindings if x == exchange and (
            kind in ("fanout", "headers") or
            (kind == "topic" and k is not None and any(topic_match(k, key) for key in keys)) or
            (kind == "direct" and k in keys))}


def declared(annotation, w):
    """The bindings a @RabbitListener declares (bindings = @QueueBinding(value = @Queue("q"),
    exchange = @Exchange(value = "x", type = "fanout"), key = "k")): [(queues, exchange, type, keys)]."""
    found = []
    for block in annotation["values"].split("QueueBinding(")[1:]:
        queue = block.split("Queue(", 1)[1].split(")", 1)[0] if "Queue(" in block else ""
        exchange = {"values": block.split("Exchange(", 1)[1].split(")", 1)[0] if "Exchange(" in block else ""}
        kind = (attribute(exchange, "type") or ["direct"])[0]
        for x in attribute(exchange, "value"):
            found.append((w.queue_names(QUOTED.findall(queue)), x, kind, attribute({"values": block}, "key") or [None]))
    return found


def find(facts, nodes):
    """Sends {(method, queue): call sites}, listens {(method, queue)} and a report of what was not placed."""
    w = Wiring(facts)
    rabbit = Rabbit(facts, w)
    listener_classes = {c["name"] for c in facts if any(i.endswith("MessageListener") for i in c["interfaces"])}
    sends, listens, report = Counter(), set(), Counter()

    def sent(m, queues, what):
        if not queues:
            report[f"send not placed on a queue: {short(m['id'])} ({what})"] += 1
        elif m["id"] not in nodes:
            report[f"send from a class that is not a node: {short(m['id'])}"] += 1
        else:
            sends.update((m["id"], q) for q in queues)

    for c in facts:
        class_queues = set()                     # a class-level @RabbitListener, for its @RabbitHandler methods
        for a in c["annotations"]:
            if a["type"] == RABBIT_LISTENER:
                class_queues = rabbit.listened(a, w)
        for m in c["methods"]:
            consumes, handlers = set(), []
            adapters = {}                        # adapter class -> (delegate source, method name source)
            for call in m["calls"]:
                owner, name, params, args = call[0], call[1], call[2], args_of(call) or []
                if (owner, name) in SENDERS:
                    sent(m, w.destinations(args[0] if args else None, m), "destination")
                elif (owner, name) in RABBIT_SENDERS and len(params) >= 2:
                    exchange = {rabbit.default} if len(params) == 2 else w.destinations(args[0] if args else None, m)
                    keys = w.destinations(args[len(params) - 2] if len(args) >= len(params) - 1 else None, m)
                    for x in exchange or {"?"}:
                        queues = rabbit.deliver(x, keys) if x != "?" and (keys or rabbit.types.get(x) == "fanout") else set()
                        sent(m, queues, f"exchange {x or 'default'}, key {', '.join(sorted(keys)) or '?'}")
                elif (owner, name) in CONSUMES and args:
                    consumes |= w.destinations(args[0], m)
                elif owner in ADAPTERS and name == "<init>" and args:
                    adapters[owner] = (args[0], args[1] if len(args) > 1 else None)
                elif name == "setMessageListener" and args and args[0]:
                    handlers += listener_methods(args[0], m, adapters, w, listener_classes)
            if handlers and not consumes:
                report[f"listener not placed on a queue: {short(m['id'])}"] += 1
            listens |= {(h, q) for h in handlers for q in consumes}
            for a in m["annotations"]:           # a listener by annotation
                if a["type"] in LISTENERS:
                    queues = rabbit.listened(a, w) if a["type"] == RABBIT_LISTENER else \
                        w.queue_names(attribute(a, LISTENERS[a["type"]]))
                    if not queues:
                        report[f"listener destination not resolved: {short(m['id'])}"] += 1
                    listens |= {(m["id"], q) for q in queues}
                elif a["type"] == RABBIT_HANDLER:
                    listens |= {(m["id"], q) for q in class_queues}

    placed = {i.split("::")[0] for i, _ in listens}
    for cls in sorted(listener_classes - placed):
        report[f"listener class not attached to a queue: {cls.rsplit('.', 1)[-1]}"] += 1
    sent_to, heard = {q for _, q in sends}, {q for _, q in listens}
    for q in sorted(sent_to - heard):
        report[f"queue with senders but no listener: {q}"] += 1
    for q in sorted(heard - sent_to):
        report[f"queue with listeners but no sender: {q}"] += 1
    return sends, listens, report


def listener_methods(source, m, adapters, w, listener_classes):
    """The methods a setMessageListener argument runs: a MessageListener's onMessage, or for an
    adapter, the named method of its delegate."""
    if source[0] == "new" and source[1] in adapters:
        delegate, method = adapters[source[1]]
        cls = delegate[1] if delegate and delegate[0] == "new" else \
            m["parameters"][delegate[1]] if delegate and delegate[0] == "param" else None
        name = method[1] if method and method[0] == "const" else ADAPTER_DEFAULT
        return w.handlers(cls, name)
    cls = source[1] if source[0] == "new" else m["parameters"][source[1]] if source[0] == "param" else None
    return w.handlers(cls, LISTENER_METHOD) if cls in listener_classes else []


def load_messaging(con, facts):
    """Add queue nodes and the publishes, subscribes and via_queue calls edges; return the report."""
    nodes = {n for n, in con.execute("SELECT node_id FROM node WHERE node_type = 'method'")}
    sends, listens, report = find(facts, nodes)
    listens = {(m, q) for m, q in listens if m in nodes}
    for q in sorted({q for _, q in sends} | {q for _, q in listens}):
        con.execute("INSERT INTO node (node_id, node_type, name) VALUES (?, 'queue', ?)", (f"queue:{q}", q))
    con.executemany(EDGE, [(m, f"queue:{q}", "publishes", "sends", n, "messaging") for (m, q), n in sends.items()])
    con.executemany(EDGE, [(m, f"queue:{q}", "subscribes", "consumes", 1, "messaging") for m, q in sorted(listens)])

    # One via_queue call per sender-listener pair, however many queues join them.
    pairs, queues = Counter(), defaultdict(set)
    for (sender, q), n in sends.items():
        for listener, heard in listens:
            if heard == q:
                pairs[sender, listener] += n
                queues[sender, listener].add(q)
    con.executemany(EDGE, [(s, l, "calls", "via_queue", n, "DECISIONS 33: queue " + ", ".join(sorted(queues[s, l])))
                           for (s, l), n in sorted(pairs.items())])
    return report
