package com.example;

public class ControlFlow {
    public void testControlFlow() {
        // for loop
        for (int i = 0; i < 10; i++) {
            System.out.println(i);
        }

        // enhanced for
        int[] arr = {1, 2, 3};
        for (int val : arr) {
            System.out.println(val);
        }

        // while loop
        int x = 0;
        while (x < 5) {
            x++;
        }

        // do-while loop
        do {
            x--;
        } while (x > 0);

        // if statement
        if (x == 0) {
            System.out.println("zero");
        }

        // switch statement
        switch (x) {
            case 0:
                System.out.println("case 0");
                break;
            default:
                System.out.println("default");
        }

        // try-catch-finally
        try {
            int div = 10 / x;
        } catch (Exception e) {
            System.out.println("error");
        } finally {
            System.out.println("done");
        }

        // synchronized
        synchronized (this) {
            System.out.println("sync");
        }
    }
}
