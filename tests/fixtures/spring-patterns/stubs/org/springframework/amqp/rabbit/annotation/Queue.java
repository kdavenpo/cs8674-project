package org.springframework.amqp.rabbit.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface Queue { String value() default ""; }
