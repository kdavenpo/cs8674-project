package demo.shipping;
import org.springframework.amqp.rabbit.annotation.*;
/** RabbitMQ listeners: by queue name, by a bean's name (SpEL), at class level with a handler,
 * with a binding declared on the annotation, and a plain class called by a container's adapter. */
class ShipmentListener { @RabbitListener(queues = "shipments") public void on(String id) {} }
class LabelListener { @RabbitListener(queues = "#{labelsQueue.name}") public void on(String id) {} }
@RabbitListener(queues = "audit-events")
class AuditEventsListener { @RabbitHandler public void handle(String id) {} }
class BroadcastListener {
  @RabbitListener(bindings = @QueueBinding(value = @Queue("b1"), exchange = @Exchange(value = "broadcast", type = "fanout")))
  public void on(String id) {}
}
class Receiver { public void receive(String id) {} }
