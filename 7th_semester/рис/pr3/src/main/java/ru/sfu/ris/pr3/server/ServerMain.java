package ru.sfu.ris.pr3.server;

import jakarta.xml.ws.Endpoint;
import java.nio.file.Path;

/** Публикация службы: ServerMain [адрес] [квота в байтах]. */
public final class ServerMain {
    public static void main(String[] args) throws Exception {
        String address = args.length > 0 ? args[0] : "http://localhost:8090/filestore";
        long quota = args.length > 1 ? Long.parseLong(args[1]) : 50L * 1024 * 1024;
        Endpoint.publish(address, new FileStoreImpl(Path.of("storage"), quota));
        System.out.println("Служба опубликована: " + address + "?wsdl, квота " + quota + " байт");
    }
}
