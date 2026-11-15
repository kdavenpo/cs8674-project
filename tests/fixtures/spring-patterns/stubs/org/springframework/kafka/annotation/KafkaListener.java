package org.springframework.kafka.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface KafkaListener { String[] topics() default {}; }
