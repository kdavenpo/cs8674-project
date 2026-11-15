package org.springframework.jms.annotation;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME) public @interface JmsListener { String destination(); }
