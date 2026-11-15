package org.springframework.amqp.core;
public final class BindingBuilder {
  public static DestinationConfigurer bind(Queue queue) { return null; }
  public static final class DestinationConfigurer {
    public DirectExchangeRoutingKeyConfigurer to(DirectExchange e) { return null; }
    public TopicExchangeRoutingKeyConfigurer to(TopicExchange e) { return null; }
    public Binding to(FanoutExchange e) { return null; }
  }
  public static final class DirectExchangeRoutingKeyConfigurer { public Binding with(String key) { return null; } }
  public static final class TopicExchangeRoutingKeyConfigurer { public Binding with(String key) { return null; } }
}
