package com.example;

import java.util.ArrayList;

public class TypeRefs {
    private DataClass data;
    private ArrayList<DataClass> items;

    public void update(DataClass d) {
        this.data = d;
    }

    public DataClass getData() {
        return data;
    }

    public void processItems(ArrayList<DataClass> list) {
        DataClass local = new DataClass("test", 25);
        items = list;
    }
}
