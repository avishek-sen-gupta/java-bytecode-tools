package com.example.app;

public class TransitiveCaller {
    public String callViaTopIface(TopIface iface) {
        return iface.doWork();
    }
}
