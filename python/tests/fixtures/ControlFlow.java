package com.example;

import java.util.List;
import java.util.Iterator;

public class ControlFlow {
    private int threshold;

    public void allConstructs(List<String> items) {
        // for loop
        for (int i = 0; i < items.size(); i++) {
            System.out.println(items.get(i));
        }

        // enhanced for
        for (String item : items) {
            System.out.println(item);
        }

        // while loop
        int j = 0;
        while (j < 10) {
            j++;
        }

        // do-while loop
        do {
            j--;
        } while (j > 0);

        // if/else
        if (j == 0) {
            System.out.println("zero");
        } else if (j < 0) {
            System.out.println("negative");
        } else {
            System.out.println("positive");
        }

        // switch statement
        switch (j) {
            case 0:
                break;
            case 1:
                System.out.println("one");
                break;
            default:
                System.out.println("other");
        }

        // try/catch/finally
        try {
            items.get(100);
        } catch (IndexOutOfBoundsException e) {
            System.out.println("oob");
        } finally {
            System.out.println("done");
        }

        // synchronized
        synchronized (this) {
            threshold = 42;
        }

        // labeled + break
        outer:
        for (int k = 0; k < 5; k++) {
            if (k == 3) {
                break outer;
            }
        }

        // throw
        if (threshold < 0) {
            throw new IllegalStateException("bad");
        }

        // return
        return;
    }
}
