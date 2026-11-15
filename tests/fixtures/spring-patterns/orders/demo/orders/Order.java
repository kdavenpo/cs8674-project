package demo.orders;
@jakarta.persistence.Entity public class Order extends BaseEntity {
  private String id; private Money total; private Status status;
  public Order(String id, Money total, Status status) { this.id = id; this.total = total; this.status = status; }
  public String id() { return id; }
}
