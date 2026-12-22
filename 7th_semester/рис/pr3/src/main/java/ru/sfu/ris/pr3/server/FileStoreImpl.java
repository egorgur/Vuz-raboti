package ru.sfu.ris.pr3.server;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.activation.DataHandler;
import jakarta.annotation.Resource;
import jakarta.jws.WebService;
import jakarta.mail.util.ByteArrayDataSource;
import jakarta.xml.ws.WebServiceContext;
import jakarta.xml.ws.handler.MessageContext;
import jakarta.xml.ws.soap.MTOM;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.logging.Logger;
import ru.sfu.ris.pr3.api.FileInfo;
import ru.sfu.ris.pr3.api.FileStore;
import ru.sfu.ris.pr3.api.UptimeInfo;

@MTOM(threshold = 0)
@WebService(endpointInterface = "ru.sfu.ris.pr3.api.FileStore", serviceName = "FileStoreService",
        portName = "FileStorePort", targetNamespace = FileStore.NS)
public class FileStoreImpl implements FileStore {
    static final long MAX_SIZE = 3L * 1024 * 1024;
    private static final Logger log = Logger.getLogger("filestore");
    private static final Map<String, String> USERS = Map.of("alice", "alice-pass", "bob", "bob-pass");
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);

    private final Instant started = Instant.now();
    private final Path storage;
    private final long quota;
    private final List<FileInfo> files = new CopyOnWriteArrayList<>();
    private final Map<String, FileInfo> lastByUser = new ConcurrentHashMap<>();
    private final AtomicInteger seq = new AtomicInteger();
    private final ExecutorService worker = Executors.newFixedThreadPool(2);
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();

    @Resource
    private WebServiceContext ctx;

    public FileStoreImpl(Path storage, long quota) throws IOException {
        this.storage = Files.createDirectories(storage);
        this.quota = quota;
    }

    /** HTTP Basic: логин и пароль берутся из заголовка Authorization запроса SOAP. */
    private String user() {
        @SuppressWarnings("unchecked")
        Map<String, List<String>> headers = (Map<String, List<String>>)
                ctx.getMessageContext().get(MessageContext.HTTP_REQUEST_HEADERS);
        List<String> auth = headers == null ? null : headers.entrySet().stream()
                .filter(e -> "authorization".equalsIgnoreCase(e.getKey()))
                .map(Map.Entry::getValue).findFirst().orElse(null);
        if (auth != null && !auth.isEmpty() && auth.get(0).startsWith("Basic ")) {
            String pair = new String(Base64.getDecoder().decode(auth.get(0).substring(6)), StandardCharsets.UTF_8);
            int i = pair.indexOf(':');
            if (i > 0 && pair.substring(i + 1).equals(USERS.get(pair.substring(0, i)))) {
                return pair.substring(0, i);
            }
        }
        log.warning("Отклонён вызов без верных учётных данных");
        throw new SecurityException("Unauthorized: нужна HTTP Basic аутентификация");
    }

    @Override
    public String uploadFile(String fileName, DataHandler content, String callbackUrl) {
        String owner = user();
        FileInfo info = new FileInfo();
        info.uploadId = "U" + seq.incrementAndGet();
        info.owner = owner;
        info.fileName = fileName;
        info.status = "PROCESSING";
        info.receivedAt = Instant.now().toString();
        byte[] data;
        try (InputStream in = content.getInputStream()) {
            data = in.readNBytes((int) MAX_SIZE + 1);  // больше 3 МБ не читаем
            info.size = data.length;
            if (data.length > MAX_SIZE) {
                info.size = data.length + in.transferTo(OutputStreamNull.INSTANCE);
            }
        } catch (IOException e) {
            throw new IllegalStateException("Не удалось прочитать вложение: " + e.getMessage());
        }
        files.add(info);
        lastByUser.put(owner, info);
        log.info("Принят " + info.uploadId + " " + fileName + " от " + owner + ", " + info.size + " байт");
        worker.submit(() -> process(info, data, callbackUrl));
        return info.uploadId;
    }

    private void process(FileInfo info, byte[] data, String callbackUrl) {
        String reason = check(info, data);
        if (reason == null) {
            try {
                Files.write(storage.resolve(info.uploadId + "_" + info.fileName.replaceAll("[\\\\/:]", "_")), data);
                info.status = "ACCEPTED";
            } catch (IOException e) {
                reason = "ошибка записи: " + e.getMessage();
            }
        }
        if (reason != null) {
            info.status = "REJECTED";
            info.reason = reason;
        }
        log.info("Итог " + info.uploadId + ": " + info.status + (reason == null ? "" : " (" + reason + ")"));
        notifyClient(info, callbackUrl);
    }

    private String check(FileInfo info, byte[] data) {
        if (info.size > MAX_SIZE) return "размер файла превышает 3 МБ";
        if (info.size == 0) return "файл пустой";
        if (info.fileName.toLowerCase().contains("ж")) return "имя файла содержит букву Ж";
        if (isJson(data)) return "файл содержит только валидный JSON";
        if (storage.toFile().getUsableSpace() < data.length || used() + data.length > quota) {
            return "нет места для хранения";
        }
        return null;
    }

    private static boolean isJson(byte[] data) {
        try {
            JSON.readTree(data);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    private long used() {
        return files.stream().filter(f -> "ACCEPTED".equals(f.status)).mapToLong(f -> f.size).sum();
    }

    private void notifyClient(FileInfo info, String url) {
        if (url == null || url.isBlank()) return;
        String body = String.format("{\"uploadId\":\"%s\",\"fileName\":\"%s\",\"status\":\"%s\",\"reason\":%s}",
                info.uploadId, info.fileName.replace("\"", "'"), info.status,
                info.reason == null ? "null" : "\"" + info.reason + "\"");
        try {
            HttpResponse<Void> r = http.send(HttpRequest.newBuilder(URI.create(url))
                    .timeout(Duration.ofSeconds(5))
                    .header("Content-Type", "application/json; charset=utf-8")
                    .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8)).build(),
                    HttpResponse.BodyHandlers.discarding());
            log.info("Уведомление " + info.uploadId + " отправлено на " + url + ", ответ " + r.statusCode());
        } catch (Exception e) {
            log.warning("Не удалось уведомить " + url + ": " + e);
        }
    }

    @Override
    public FileInfo getLastFileInfo() {
        return lastByUser.get(user());
    }

    @Override
    public DataHandler listFilesCsv() {
        user();
        StringBuilder csv = new StringBuilder("upload_id;owner;file_name;size;status;reason;received_at\n");
        for (FileInfo f : files) {
            csv.append(String.join(";", f.uploadId, f.owner, f.fileName, String.valueOf(f.size), f.status,
                    f.reason == null ? "" : f.reason, f.receivedAt)).append('\n');
        }
        return new DataHandler(new ByteArrayDataSource(csv.toString().getBytes(StandardCharsets.UTF_8),
                "text/csv; charset=utf-8"));
    }

    @Override
    public UptimeInfo getUptime() {
        user();
        UptimeInfo u = new UptimeInfo();
        u.startedAt = started.toString();
        u.uptimeSeconds = Duration.between(started, Instant.now()).toSeconds();
        u.status = "READY";
        return u;
    }

    /** Поток-приёмник для подсчёта лишних байт сверх лимита. */
    static final class OutputStreamNull extends java.io.OutputStream {
        static final OutputStreamNull INSTANCE = new OutputStreamNull();
        @Override public void write(int b) {}
        @Override public void write(byte[] b, int off, int len) {}
    }
}
