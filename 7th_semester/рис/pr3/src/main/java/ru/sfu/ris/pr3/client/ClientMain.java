package ru.sfu.ris.pr3.client;

import com.sun.net.httpserver.HttpServer;
import jakarta.activation.DataHandler;
import jakarta.activation.FileDataSource;
import jakarta.xml.ws.BindingProvider;
import jakarta.xml.ws.Service;
import jakarta.xml.ws.soap.MTOMFeature;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Scanner;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;
import javax.xml.namespace.QName;
import ru.sfu.ris.pr3.api.FileInfo;
import ru.sfu.ris.pr3.api.FileStore;
import ru.sfu.ris.pr3.api.UptimeInfo;

/**
 * Демонстрационный клиент: ClientMain логин пароль [порт уведомлений|none] [файл ...].
 * Без файлов в аргументах путь запрашивается у пользователя.
 */
public final class ClientMain {
    private static final String WSDL = System.getProperty("wsdl", "http://localhost:8090/filestore?wsdl");
    private static final BlockingQueue<String> inbox = new ArrayBlockingQueue<>(16);

    public static void main(String[] args) throws Exception {
        String login = args[0];
        String password = args[1];
        String portArg = args.length > 2 ? args[2] : "9091";

        // 1. Проверка доступности: WSDL отдаётся и служба отвечает READY
        HttpURLConnection c = (HttpURLConnection) new URL(WSDL).openConnection();
        c.setConnectTimeout(3000);
        if (c.getResponseCode() != 200) {
            System.out.println("Сервер недоступен: WSDL вернул " + c.getResponseCode());
            return;
        }
        System.out.println("[1] WSDL доступен: " + WSDL);

        // 2. Аутентификация: учётные данные передаются в заголовке HTTP Basic
        Service service = Service.create(new URL(WSDL), new QName(FileStore.NS, "FileStoreService"));
        FileStore port = service.getPort(FileStore.class, new MTOMFeature(true));
        BindingProvider bp = (BindingProvider) port;
        bp.getRequestContext().put(BindingProvider.USERNAME_PROPERTY, login);
        bp.getRequestContext().put(BindingProvider.PASSWORD_PROPERTY, password);
        UptimeInfo up;
        try {
            up = port.getUptime();
        } catch (Exception e) {
            System.out.println("[2] Аутентификация не пройдена: " + e.getMessage());
            return;
        }
        System.out.println("[2] Вход выполнен как " + login + ", сервер " + up.status
                + ", аптайм " + up.uptimeSeconds + " с с " + up.startedAt);

        // 4. Собственный веб-сервер для уведомлений и проверка, что он принимает запросы
        String callback = null;
        if (!"none".equals(portArg)) {
            int p = Integer.parseInt(portArg);
            HttpServer hs = HttpServer.create(new InetSocketAddress(p), 0);
            hs.createContext("/notify", ex -> {
                String body = new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                ex.sendResponseHeaders(204, -1);
                ex.close();
                if (!body.isEmpty()) inbox.offer(body);
            });
            hs.start();
            callback = "http://localhost:" + p + "/notify";
            if (!selfCheck(callback)) {
                System.out.println("[4] Сервер уведомлений не отвечает, будет опрос");
                callback = null;
            } else {
                System.out.println("[4] Сервер уведомлений слушает " + callback);
            }
        } else {
            System.out.println("[4] Сервер уведомлений не запущен, результат будет получен опросом");
        }

        // 3. Выбор файла пользователем
        Scanner in = new Scanner(System.in, StandardCharsets.UTF_8);
        int i = 3;
        while (true) {
            String path;
            if (args.length > i) {
                path = args[i++];
            } else if (args.length > 3) {
                break;
            } else {
                System.out.print("Путь к файлу (пусто - завершить): ");
                if (!in.hasNextLine() || (path = in.nextLine().trim()).isEmpty()) break;
            }
            Path file = Path.of(path);
            if (!Files.isRegularFile(file)) {
                System.out.println("Файл не найден: " + file);
                continue;
            }
            DataHandler dh = new DataHandler(new FileDataSource(file.toFile()));
            String id = port.uploadFile(file.getFileName().toString(), dh, callback);
            System.out.println("[3] Отправлен " + file.getFileName() + " (" + Files.size(file) + " байт), id " + id);
            String note = callback == null ? null : inbox.poll(5, TimeUnit.SECONDS);
            if (note != null) {
                System.out.println("[4] Уведомление от сервера: " + note);
            } else {
                // 5. Проактивная проверка через getLastFileInfo
                FileInfo info = port.getLastFileInfo();
                while (info != null && "PROCESSING".equals(info.status)) {
                    Thread.sleep(300);
                    info = port.getLastFileInfo();
                }
                System.out.println("[5] Уведомление не пришло, опрос getLastFileInfo: " + info);
            }
        }

        // 6. Файлы всех пользователей
        DataHandler csv = port.listFilesCsv();
        try (InputStream s = csv.getInputStream()) {
            System.out.println("[6] Файлы на сервере (CSV, " + csv.getContentType() + "):");
            System.out.print(new String(s.readAllBytes(), StandardCharsets.UTF_8));
        }
        System.exit(0);
    }

    /** Пустой POST на собственный адрес уведомлений: если ответа нет, сервер уведомить не сможет. */
    private static boolean selfCheck(String url) {
        try {
            HttpURLConnection c = (HttpURLConnection) URI.create(url).toURL().openConnection();
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setConnectTimeout(1000);
            c.getOutputStream().close();
            return c.getResponseCode() == 204;
        } catch (IOException e) {
            return false;
        }
    }
}
