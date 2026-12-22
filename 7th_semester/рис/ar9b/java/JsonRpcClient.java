import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

/** Задание 2. Java-клиент того же JSON-RPC сервера (раздел 5.3). Вместо jsonrpc4j, которому нужен Maven,
 *  используется стандартный java.net.http: запрос JSON-RPC 2.0 формируется вручную. */
public class JsonRpcClient {
    public static void main(String[] args) throws Exception {
        HttpClient client = HttpClient.newHttpClient();
        String body = "{\"jsonrpc\":\"2.0\",\"method\":\"greet\",\"params\":{\"name\":\"Java\"},\"id\":1}";
        HttpRequest req = HttpRequest.newBuilder(URI.create("http://127.0.0.1:5000"))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build();
        HttpResponse<String> resp = client.send(req, HttpResponse.BodyHandlers.ofString());
        System.out.println("--> " + body);
        System.out.println("<-- HTTP " + resp.statusCode() + " " + resp.body());
        String result = resp.body().replaceAll(".*\"result\"\\s*:\\s*\"([^\"]*)\".*", "$1");
        System.out.println("Result: " + result);
    }
}
