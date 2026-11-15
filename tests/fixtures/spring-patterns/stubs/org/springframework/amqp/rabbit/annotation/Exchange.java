package org.springframework.amqp.rabbit.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface Exchange { String value() default ""; String type() default "direct"; }
