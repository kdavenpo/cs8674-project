package demo.orders;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestTemplate;
/** Calls the payments service over HTTP, with RestClient and with RestTemplate. */
public class PaymentsClient {
  private final RestClient rest; private final RestTemplate template;
  public PaymentsClient(RestClient rest, RestTemplate template) { this.rest = rest; this.template = template; }
  public String status(String id) {
    return rest.get().uri(u -> u.path("/payments/status").queryParam("id", id).build()).retrieve().body(String.class);
  }
  public String fee(String id) { return template.getForObject("http://payments/payments/fee/{id}", String.class, id); }
}
