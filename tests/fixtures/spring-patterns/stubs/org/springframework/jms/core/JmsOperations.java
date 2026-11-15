package org.springframework.jms.core;
public interface JmsOperations { void send(jakarta.jms.Destination d, java.util.function.Function<Object,Object> creator); void convertAndSend(String name, Object msg); }
