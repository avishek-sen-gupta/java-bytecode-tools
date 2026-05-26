package com.example;

public class CircularA {
    private CircularB partner;

    public CircularA(CircularB partner) {
        this.partner = partner;
    }

    public CircularB getPartner() {
        return partner;
    }
}
