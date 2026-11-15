package org.springframework.amqp.rabbit.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface RabbitListener { String[] queues() default {}; QueueBinding[] bindings() default {}; }
