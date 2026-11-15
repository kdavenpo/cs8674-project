package demo.orders;
import jakarta.jms.Destination;
import org.springframework.jms.core.JmsOperations;
import org.springframework.kafka.core.KafkaTemplate;
/** Sends messages: through a wired queue bean, by queue name, by a name built at runtime, and to Kafka. */
public class OrderEvents {
  private final JmsOperations jms;
  private final KafkaTemplate<String, String> kafka;
  private final Destination ordersQueue;
  private final Destination unusedQueue;
  public OrderEvents(JmsOperations jms, KafkaTemplate<String, String> kafka, Destination ordersQueue, Destination unusedQueue) {
    this.jms = jms; this.kafka = kafka; this.ordersQueue = ordersQueue; this.unusedQueue = unusedQueue;
  }
  public void placed(Order order) { jms.send(ordersQueue, session -> order.id()); }
  public void audited(String id) { jms.convertAndSend("AuditQueue", id); }
  public void regional(String region, String id) { jms.convertAndSend("orders-" + region, id); }
  public void paid(String id) { kafka.send("payments", id); }
}
