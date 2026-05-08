package com.example;

import java.util.List;
import java.util.Map;

public class TypeRefs {
    private DataClass data;
    private List<String> names;

    public void update(DataClass newData) {
        DataClass local = newData;
        this.data = local;
    }

    public DataClass getData() {
        return data;
    }
}
