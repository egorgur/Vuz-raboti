package ru.sfu.ris.pr3.api;

import jakarta.xml.bind.annotation.XmlAccessType;
import jakarta.xml.bind.annotation.XmlAccessorType;
import jakarta.xml.bind.annotation.XmlType;

@XmlAccessorType(XmlAccessType.FIELD)
@XmlType(name = "FileInfo", namespace = FileStore.NS)
public class FileInfo {
    public String uploadId;
    public String owner;
    public String fileName;
    public long size;
    /** PROCESSING, ACCEPTED или REJECTED. */
    public String status;
    public String reason;
    public String receivedAt;

    @Override
    public String toString() {
        return String.format("%s %s (%d байт) от %s: %s%s", uploadId, fileName, size, owner, status,
                reason == null ? "" : " - " + reason);
    }
}
