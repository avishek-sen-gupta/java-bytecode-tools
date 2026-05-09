package com.example.app;

/** Test fixture: calls only the String overload of OverloadedService.process(). */
public class OverloadCaller {
    private final OverloadedService svc = new OverloadedService();

    public String callStringOverload() {
        return svc.process("hello");
    }
}
