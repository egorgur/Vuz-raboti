package ru.sfu.ris.pr3.api;

import jakarta.xml.bind.annotation.XmlAccessType;
import jakarta.xml.bind.annotation.XmlAccessorType;
import jakarta.xml.bind.annotation.XmlType;

@XmlAccessorType(XmlAccessType.FIELD)
@XmlType(name = "UptimeInfo", namespace = FileStore.NS)
public class UptimeInfo {
    public String startedAt;
    public long uptimeSeconds;
    public String status;
}
