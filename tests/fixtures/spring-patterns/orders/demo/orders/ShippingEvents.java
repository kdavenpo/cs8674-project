package demo.orders;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
/** RabbitMQ sends: to the default exchange (routing key = queue), a direct exchange, a topic exchange, a fanout exchange, and one no binding matches. */
public class ShippingEvents {
  private final RabbitTemplate rabbit;
  public ShippingEvents(RabbitTemplate rabbit) { this.rabbit = rabbit; }
  public void shipped(String id) { rabbit.convertAndSend("shipments", id); }
  public void label(String id) { rabbit.convertAndSend("shipping", "label.print", id); }
  public void placed(String id) { rabbit.convertAndSend("events", "order.placed", id); }
  public void broadcast(String id) { rabbit.convertAndSend("broadcast", "", id); }
  public void invoiced(String id) { rabbit.convertAndSend("events", "invoice.created", id); }
}
