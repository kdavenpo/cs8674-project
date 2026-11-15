package demo.orders;
import org.springframework.web.bind.annotation.*;
/** A class-level prefix; a mapping with a method, one without (any method), and one with two paths. */
@RestController
@RequestMapping("/orders")
public class OrderController {
  private final OrderEvents events; private final PaymentsClient payments;
  public OrderController(OrderEvents events, PaymentsClient payments) { this.events = events; this.payments = payments; }
  @RequestMapping(value = "/place", method = RequestMethod.POST) public void place() { events.placed(new Order("1", new Money(5), Status.NEW)); }
  @RequestMapping("/list") public String list() { return payments.status("1") + payments.fee("1"); }
  @GetMapping(path = {"/a", "/b"}) public String two() { return new OrderView("1").id() + Status.NEW.label(); }
}
