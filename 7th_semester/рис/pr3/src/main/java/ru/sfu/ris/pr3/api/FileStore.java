package ru.sfu.ris.pr3.api;

import jakarta.activation.DataHandler;
import jakarta.jws.WebMethod;
import jakarta.jws.WebParam;
import jakarta.jws.WebResult;
import jakarta.jws.WebService;
import jakarta.xml.bind.annotation.XmlMimeType;

/** Контракт веб-службы хранения файлов. По нему строится WSDL. */
@WebService(name = "FileStore", targetNamespace = FileStore.NS)
public interface FileStore {
    String NS = "http://ris.sfu.ru/filestore";

    /** Принять файл (MTOM). Проверка выполняется асинхронно, итог уходит POST-запросом на callbackUrl. */
    @WebMethod
    @WebResult(name = "uploadId")
    String uploadFile(@WebParam(name = "fileName") String fileName,
                      @WebParam(name = "content") @XmlMimeType("application/octet-stream") DataHandler content,
                      @WebParam(name = "callbackUrl") String callbackUrl);

    /** Сведения о последнем файле, присланном текущим пользователем. */
    @WebMethod
    @WebResult(name = "fileInfo")
    FileInfo getLastFileInfo();

    /** Выгрузка списка всех файлов сервера в формате CSV (вложение MTOM). */
    @WebMethod
    @WebResult(name = "csv")
    @XmlMimeType("text/csv")
    DataHandler listFilesCsv();

    /** Аптайм сервера. */
    @WebMethod
    @WebResult(name = "uptime")
    UptimeInfo getUptime();
}
