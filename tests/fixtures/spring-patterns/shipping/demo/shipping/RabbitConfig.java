package demo.shipping;
import org.springframework.amqp.core.*;
import org.springframework.amqp.rabbit.listener.SimpleMessageListenerContainer;
import org.springframework.amqp.rabbit.listener.adapter.MessageListenerAdapter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
/** RabbitMQ topology as beans: queues, exchanges of three types, bindings by method call and by
 * parameter, and a listener container with an adapter (as in Spring's RabbitMQ guide). */
@Configuration
public class RabbitConfig {
  @Bean public Queue labelsQueue() { return new Queue("labels"); }
  @Bean public DirectExchange shippingExchange() { return new DirectExchange("shipping"); }
  @Bean public Binding labelsBinding() { return BindingBuilder.bind(labelsQueue()).to(shippingExchange()).with("label.print"); }

  @Bean public Queue auditQueue() { return new Queue("audit-events"); }
  @Bean public TopicExchange events() { return new TopicExchange("events"); }
  @Bean public Binding auditBinding(Queue auditQueue, TopicExchange events) { return BindingBuilder.bind(auditQueue).to(events).with("order.*"); }

  @Bean public FanoutExchange broadcast() { return new FanoutExchange("broadcast"); }
  @Bean public Queue b2Queue() { return new Queue("b2"); }
  @Bean public Binding b2Binding() { return BindingBuilder.bind(b2Queue()).to(broadcast()); }

  @Bean public SimpleMessageListenerContainer container(Receiver receiver) {
    SimpleMessageListenerContainer container = new SimpleMessageListenerContainer();
    container.setQueueNames("b2");
    container.setMessageListener(new MessageListenerAdapter(receiver, "receive"));
    return container;
  }
}
