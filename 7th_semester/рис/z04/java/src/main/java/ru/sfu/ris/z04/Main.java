package ru.sfu.ris.z04;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.json.JsonMapper;
import com.fasterxml.jackson.dataformat.xml.XmlMapper;
import com.fasterxml.jackson.dataformat.xml.ser.ToXmlGenerator;

import java.io.File;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/** JSON -> XML -> JSON для заказа с помощью Jackson (jackson-databind + jackson-dataformat-xml). */
public class Main {

    static final ObjectMapper JSON = JsonMapper.builder()
            .enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
            .enable(SerializationFeature.INDENT_OUTPUT)
            .build();

    static final XmlMapper XML = XmlMapper.builder()
            .propertyNamingStrategy(PropertyNamingStrategies.UPPER_CAMEL_CASE) // orderId -> <OrderId>
            .enable(ToXmlGenerator.Feature.WRITE_XML_DECLARATION)
            .enable(SerializationFeature.INDENT_OUTPUT)
            .build();

    public static void main(String[] args) throws Exception {
        String file = args.length > 0 ? args[0] : "order.json";
        Order order = JSON.readValue(new File(file), Order.class);

        String xml = XML.writeValueAsString(order);
        Files.writeString(Path.of("order.xml"), xml, StandardCharsets.UTF_8);
        System.out.println("=== JSON -> XML (order.xml) ===");
        System.out.println(xml);

        Order fromXml = XML.readValue(xml, Order.class);
        String json = JSON.writeValueAsString(fromXml);
        System.out.println("=== XML -> JSON ===");
        System.out.println(json);
        System.out.println("Объект после JSON -> XML -> JSON равен исходному: " + fromXml.equals(order));
        System.out.printf("Размер: JSON %d байт, XML %d байт%n",
                Files.size(Path.of(file)), xml.getBytes(StandardCharsets.UTF_8).length);

        benchmark(order);
    }

    /** 1000 заказов: JSON-текст -> XML-текст и обратно, после прогрева JIT. */
    static void benchmark(Order sample) throws Exception {
        List<String> jsons = new ArrayList<>();
        for (int i = 0; i < 1000; i++) {
            Order o = new Order(String.format("ORD-2026-%04d", i), sample.customer, sample.items,
                    sample.total.add(BigDecimal.valueOf(i)), i % 3 != 0, sample.shipping);
            jsons.add(JSON.writeValueAsString(o));
        }
        for (int w = 0; w < 5; w++) round(jsons);           // прогрев
        long[] t = new long[7];
        long[] b = new long[7];
        List<String> xmls = null;
        for (int r = 0; r < t.length; r++) {
            long s = System.nanoTime();
            xmls = toXml(jsons);
            t[r] = System.nanoTime() - s;
            s = System.nanoTime();
            toJson(xmls);
            b[r] = System.nanoTime() - s;
        }
        java.util.Arrays.sort(t);
        java.util.Arrays.sort(b);
        System.out.printf("1000 заказов (медиана 7 прогонов): JSON->XML %.1f мс, XML->JSON %.1f мс%n",
                t[3] / 1e6, b[3] / 1e6);
    }

    static List<String> toXml(List<String> jsons) throws Exception {
        List<String> out = new ArrayList<>(jsons.size());
        for (String j : jsons) out.add(XML.writeValueAsString(JSON.readValue(j, Order.class)));
        return out;
    }

    static List<String> toJson(List<String> xmls) throws Exception {
        List<String> out = new ArrayList<>(xmls.size());
        for (String x : xmls) out.add(JSON.writeValueAsString(XML.readValue(x, Order.class)));
        return out;
    }

    static void round(List<String> jsons) throws Exception {
        toJson(toXml(jsons));
    }
}
