package ru.sfu.ris.legacy;

/** Сообщение нельзя обработать никогда (нарушены бизнес-правила): повторять бессмысленно. */
public class PoisonMessageException extends RuntimeException {
    public PoisonMessageException(String msg) { super(msg); }
}
