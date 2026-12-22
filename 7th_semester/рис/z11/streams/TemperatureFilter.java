import java.time.Duration;
import java.util.Properties;
import java.util.concurrent.CountDownLatch;

import org.apache.kafka.common.serialization.Serdes;
import org.apache.kafka.streams.KafkaStreams;
import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.StreamsConfig;
import org.apache.kafka.streams.kstream.Consumed;
import org.apache.kafka.streams.kstream.KStream;
import org.apache.kafka.streams.kstream.Produced;

/** Задание 5. Kafka Streams: из temperatures в high_temps пропускаются только показания выше 30 градусов. */
public class TemperatureFilter {
    public static void main(String[] args) throws Exception {
        Properties props = new Properties();
        props.put(StreamsConfig.APPLICATION_ID_CONFIG, "z11-temperature-filter");
        props.put(StreamsConfig.BOOTSTRAP_SERVERS_CONFIG, "127.0.0.1:9092");
        props.put(StreamsConfig.COMMIT_INTERVAL_MS_CONFIG, 200);

        StreamsBuilder builder = new StreamsBuilder();
        KStream<String, Double> temps =
                builder.stream("temperatures", Consumed.with(Serdes.String(), Serdes.Double()));
        temps.peek((sensor, t) -> System.out.printf("in : %-9s %5.1f%n", sensor, t))
             .filter((sensor, t) -> t != null && t > 30.0)
             .peek((sensor, t) -> System.out.printf("OUT: %-9s %5.1f -> high_temps%n", sensor, t))
             .to("high_temps", Produced.with(Serdes.String(), Serdes.Double()));

        KafkaStreams streams = new KafkaStreams(builder.build(), props);
        System.out.println("topology:\n" + builder.build().describe());
        CountDownLatch latch = new CountDownLatch(1);
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            streams.close(Duration.ofSeconds(5));
            latch.countDown();
        }));
        streams.start();
        long runMs = args.length > 0 ? Long.parseLong(args[0]) : 0;
        if (runMs > 0) {               // режим демонстрации: проработать заданное время и выйти
            Thread.sleep(runMs);
            streams.close(Duration.ofSeconds(5));
        } else {
            latch.await();
        }
    }
}
