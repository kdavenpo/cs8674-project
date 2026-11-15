# Spring patterns: a test fixture for the bytecode extractor

Two tiny services, `orders` and `payments`, written to hold one example of each pattern the extractor and the loader must read in any Spring project, not only the study's two systems:

| Pattern | Where |
|---|---|
| Sending to a queue bean wired by `@Qualifier` (as DDDSample does) | `orders/demo/orders/OrderEvents.placed`, `MessagingConfig.orderEvents` |
| A queue bean created from a name (`createQueue("OrdersQueue")`) | `MessagingConfig.ordersQueue` |
| A listener attached by hand to a queue bean (`createConsumer` + `setMessageListener`) | `MessagingConfig.ordersConsumer`, `OrdersListener` |
| Sending by queue name, and a `@JmsListener` on that name | `OrderEvents.audited`, `AuditListener` |
| A destination built at runtime (cannot be resolved; must be reported) | `OrderEvents.regional` |
| Kafka: `KafkaTemplate.send("payments")` and a `@KafkaListener` in the other service | `OrderEvents.paid`, `payments/.../PaymentListener` |
| A queue bean that nothing sends to or listens on | `MessagingConfig.unusedQueue` |
| HTTP calls to another service: `RestClient` (path in a lambda) and `RestTemplate` (full URL) | `PaymentsClient`, `payments/.../PaymentController` |
| Request mappings: class prefix, `method =`, no method (any method), two paths | `OrderController` |
| Data objects: `@Entity`, `@Embeddable`, `@MappedSuperclass`, an enum, a record | `Order`, `Money`, `BaseEntity`, `Status`, `OrderView` |

`stubs/` holds empty stand-ins for the library annotations and interfaces (Spring, JMS, Kafka, JPA), with the real package names, so the fixture compiles without downloading anything. Only the two services are captured.

## Regenerating the javap files

With any JDK 17 or later, from this folder (bash; on Windows run the same commands in Git Bash):

```
javac -g -d out/stubs $(find stubs -name "*.java")
javac -g -cp out/stubs -d out/orders $(find orders -name "*.java")
javac -g -cp out/stubs -d out/payments $(find payments -name "*.java")
for s in orders payments; do (cd out/$s && javap -v -p $(find . -name "*.class" | sort) > ../../$s.javap-v.txt); done
```

`orders.javap-v.txt` and `payments.javap-v.txt` were produced this way with javac and javap 21 on 2026-11-15. The file name is the service name the extractor gives each class. `out/` is not kept.
