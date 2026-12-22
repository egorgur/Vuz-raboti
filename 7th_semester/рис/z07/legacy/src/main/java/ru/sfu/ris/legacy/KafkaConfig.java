package ru.sfu.ris.legacy;

import org.apache.kafka.common.TopicPartition;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.util.backoff.ExponentialBackOff;

/** Retry + Dead Letter Channel для слушателей: 3 повтора с экспоненциальной задержкой, затем DLT. */
@Configuration
public class KafkaConfig {

    @Bean
    DefaultErrorHandler errorHandler(KafkaTemplate<String, String> template) {
        var recoverer = new DeadLetterPublishingRecoverer(template,
                (rec, ex) -> new TopicPartition(rec.topic() + "-dlt", rec.partition()));
        var backOff = new ExponentialBackOff(200, 2.0);  // 200, 400, 800 мс
        backOff.setMaxAttempts(3);
        var handler = new DefaultErrorHandler(recoverer, backOff);
        handler.addNotRetryableExceptions(PoisonMessageException.class); // заведомо битые сразу в DLT
        handler.setRetryListeners((rec, ex, attempt) ->
                org.slf4j.LoggerFactory.getLogger("retry").warn(
                        "сбой попытки {} key={} offset={}: {}", attempt, rec.key(), rec.offset(), ex.getCause().getMessage()));
        return handler;
    }
}
