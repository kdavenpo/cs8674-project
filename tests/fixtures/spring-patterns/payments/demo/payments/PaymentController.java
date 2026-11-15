package demo.payments;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/payments")
public class PaymentController {
  @GetMapping("/status") public String status() { return "ok"; }
  @GetMapping("/fee/{id}") public String fee() { return "1"; }
}
