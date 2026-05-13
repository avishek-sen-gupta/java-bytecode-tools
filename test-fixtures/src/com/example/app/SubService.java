package com.example.app;

public class SubService extends BaseService {
    @Override
    public String describe() {
        return "sub:" + super.describe();
    }
}
