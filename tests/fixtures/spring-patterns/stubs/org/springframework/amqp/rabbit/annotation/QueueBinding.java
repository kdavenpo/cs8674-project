package org.springframework.amqp.rabbit.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface QueueBinding { Queue value(); Exchange exchange(); String[] key() default {}; }
