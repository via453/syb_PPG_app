package com.chaquo.python;
/** Socket-only JVM test: model execution is deliberately unavailable. */
public class Python {
    public static Python getInstance() { throw new UnsupportedOperationException("Socket-only test"); }
    public PyObject getModule(String name) { throw new UnsupportedOperationException(); }
}
