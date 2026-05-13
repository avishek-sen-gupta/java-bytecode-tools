package com.example.app;

public interface DeepIface extends SubIface {
    // depth-3 transitive chain: DeepIface -> SubIface -> TopIface
}
