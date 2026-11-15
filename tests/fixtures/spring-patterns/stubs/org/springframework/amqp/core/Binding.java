package org.springframework.amqp.core;
public class Binding {
  public enum DestinationType { QUEUE, EXCHANGE }
  public Binding(String destination, DestinationType type, String exchange, String routingKey, java.util.Map<String, Object> arguments) {}
}
