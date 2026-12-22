package ru.sfu.ris.z04;

import com.fasterxml.jackson.annotation.JsonPropertyOrder;
import com.fasterxml.jackson.dataformat.xml.annotation.JacksonXmlElementWrapper;
import com.fasterxml.jackson.dataformat.xml.annotation.JacksonXmlProperty;
import com.fasterxml.jackson.dataformat.xml.annotation.JacksonXmlRootElement;

import java.math.BigDecimal;
import java.util.List;
import java.util.Objects;

/**
 * Заказ. BigDecimal сохраняет 1500.50 и 3801.00 без потери нулей и без ошибок double.
 * Обычный класс, а не record: в Jackson 2.18 обёртка списка (@JacksonXmlElementWrapper)
 * в конструкторе record конфликтует с переименованием элемента и чтение XML падает.
 */
@JsonPropertyOrder({"orderId", "customer", "items", "total", "paid", "shipping"})
@JacksonXmlRootElement(localName = "Order")
public class Order {
    public String orderId;
    public Customer customer;
    @JacksonXmlElementWrapper(localName = "Items")      // массив -> <Items><Item>...</Item></Items>
    @JacksonXmlProperty(localName = "Item")
    public List<Item> items;
    public BigDecimal total;
    public boolean paid;
    public Shipping shipping;

    public Order() {}

    public Order(String orderId, Customer customer, List<Item> items, BigDecimal total, boolean paid, Shipping shipping) {
        this.orderId = orderId; this.customer = customer; this.items = items;
        this.total = total; this.paid = paid; this.shipping = shipping;
    }

    public record Customer(String name, String email) {}

    public record Item(String productId, int quantity, BigDecimal price) {}

    public record Shipping(String address, String city, String zip) {}

    @Override
    public boolean equals(Object o) {
        return o instanceof Order x && Objects.equals(orderId, x.orderId) && Objects.equals(customer, x.customer)
                && Objects.equals(items, x.items) && Objects.equals(total, x.total) && paid == x.paid
                && Objects.equals(shipping, x.shipping);
    }

    @Override
    public int hashCode() { return Objects.hash(orderId, customer, items, total, paid, shipping); }
}
