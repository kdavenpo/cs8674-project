package demo.orders;
import org.springframework.jms.annotation.JmsListener;
public class AuditListener {
  @JmsListener(destination = "AuditQueue") public void on(String id) {}
}
