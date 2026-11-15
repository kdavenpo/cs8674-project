package demo.orders;
import jakarta.jms.Destination;
import jakarta.jms.MessageConsumer;
import jakarta.jms.Session;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jms.core.JmsOperations;
import org.springframework.kafka.core.KafkaTemplate;
/** Queues as named beans, a sender wired with qualifiers, and a listener attached by hand (as DDDSample does). */
@Configuration
public class MessagingConfig {
  @Bean("ordersQueue") public Destination ordersQueue() { return createQueue("OrdersQueue"); }
  @Bean("unusedQueue") public Destination unusedQueue() { return createQueue("UnusedQueue"); }
  @Bean public OrderEvents orderEvents(JmsOperations jms, KafkaTemplate<String, String> kafka,
                                       @Qualifier("ordersQueue") Destination orders, @Qualifier("unusedQueue") Destination unused) {
    return new OrderEvents(jms, kafka, orders, unused);
  }
  @Bean("ordersConsumer") public MessageConsumer ordersConsumer(Session session, @Qualifier("ordersQueue") Destination destination, Inventory inventory) {
    MessageConsumer consumer = session.createConsumer(destination);
    consumer.setMessageListener(new OrdersListener(inventory));
    return consumer;
  }
  private Destination createQueue(String name) { return null; }
}
