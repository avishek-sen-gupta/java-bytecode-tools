package com.example.app;

public class InheritedCallCaller {
    public String callInherited() {
        ConcreteDaoService svc = new ConcreteDaoService();
        return svc.findAll();
    }
}
