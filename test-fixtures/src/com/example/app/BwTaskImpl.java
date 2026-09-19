package com.example.app;

/**
 * Satisfies BwRunnableIface.task() with an inherited method it does not declare itself: the only
 * fixture construct that reaches its target through the noImplementedMethod branch of
 * ClassHierarchyAnalysisAlgorithm.resolveCall.
 */
public class BwTaskImpl extends BwTaskBase implements BwRunnableIface {}
