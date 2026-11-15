package demo.orders;
import jakarta.jms.Message;
import jakarta.jms.MessageListener;
public class OrdersListener implements MessageListener {
  private final Inventory inventory;
  public OrdersListener(Inventory inventory) { this.inventory = inventory; }
  public void onMessage(Message message) { inventory.reserve(); }
}
