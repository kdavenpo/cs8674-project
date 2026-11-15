# Spring patterns: a test fixture for the bytecode extractor

Three tiny services, `orders`, `payments` and `shipping`, written to hold one example of each pattern the extractor and the loader must read in any Spring project, not only the study's two systems:

| Pattern | Where |
|---|---|
| JMS: sending to a queue bean wired by `@Qualifier` (as DDDSample does) | `orders/demo/orders/OrderEvents.placed`, `MessagingConfig.orderEvents` |
| JMS: a queue bean created from a name (`createQueue("OrdersQueue")`) | `MessagingConfig.ordersQueue` |
| JMS: a listener attached by hand (`createConsumer` + `setMessageListener`) | `MessagingConfig.ordersConsumer`, `OrdersListener` |
| JMS: sending by queue name, and a `@JmsListener` on that name | `OrderEvents.audited`, `AuditListener` |
| A destination built at runtime (cannot be resolved; must be reported) | `OrderEvents.regional` |
| Kafka: `KafkaTemplate.send("payments")` and a `@KafkaListener` in another service | `OrderEvents.paid`, `payments/.../PaymentListener` |
| A queue bean that nothing sends to or listens on | `MessagingConfig.unusedQueue` |
| RabbitMQ: the default exchange (routing key = queue name) to `@RabbitListener(queues = …)` | `ShippingEvents.shipped`, `shipping/.../ShipmentListener` |
| RabbitMQ: a direct exchange, a `Binding` bean built by calling other `@Bean`s, a listener naming the queue bean (`#{labelsQueue.name}`) | `ShippingEvents.label`, `RabbitConfig.labelsBinding`, `LabelListener` |
| RabbitMQ: a topic exchange (`order.*`), a `Binding` bean whose queue and exchange are injected by type and name, a class-level `@RabbitListener` with a `@RabbitHandler` | `ShippingEvents.placed`, `RabbitConfig.auditBinding`, `AuditEventsListener` |
| RabbitMQ: a fanout exchange to two queues: one bound on the annotation (`@QueueBinding`), one bound by a bean and read by a listener container with an adapter (as in Spring's RabbitMQ guide) | `ShippingEvents.broadcast`, `BroadcastListener`, `RabbitConfig.b2Binding`, `RabbitConfig.container`, `Receiver` |
| RabbitMQ: a routing key no binding matches (must be reported) | `ShippingEvents.invoiced` |
| HTTP calls to another service: `RestClient` (path in a lambda) and `RestTemplate` (full URL) | `PaymentsClient`, `payments/.../PaymentController` |
| Request mappings: class prefix, `method =`, no method (any method), two paths | `OrderController` |
| Data objects: `@Entity`, `@Embeddable`, `@MappedSuperclass`, an enum, a record | `Order`, `Money`, `BaseEntity`, `Status`, `OrderView` |

`stubs/` holds empty stand-ins for the library annotations, classes and interfaces (Spring, JMS, Kafka, RabbitMQ, JPA), with the real package names, so the fixture compiles without downloading anything. Only the three services are captured.

## Regenerating the javap files

With any JDK 17 or later, from this folder (bash; on Windows run the same commands in Git Bash):

```
javac -g -d out/stubs $(find stubs -name "*.java")
for s in orders payments shipping; do
  javac -g -cp out/stubs -d out/$s $(find $s -name "*.java")
  (cd out/$s && javap -v -p $(find . -name "*.class" | sort) > ../../$s.javap-v.txt)
done
```

The three `.javap-v.txt` files were produced this way with javac and javap 21 on 2026-11-15. The file name is the service name the extractor gives each class. `out/` is not kept.
