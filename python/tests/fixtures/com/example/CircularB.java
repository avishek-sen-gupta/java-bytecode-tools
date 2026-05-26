package com.example;

public class CircularB {
    private CircularA partner;

    public CircularB(CircularA partner) {
        this.partner = partner;
    }

    public CircularA getPartner() {
        return partner;
    }
}
