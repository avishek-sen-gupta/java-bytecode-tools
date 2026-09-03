package org.mojo.tools.bytecode;

import java.util.List;
import javax.annotation.Nonnull;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.java.core.views.JavaView;

/**
 * A {@link JavaView} whose {@link #getTypeHierarchy()} is wrapped in a {@link
 * CachingTypeHierarchy}, memoizing {@code subtypesOf} lookups across the whole-program call graph
 * build. See {@link CachingTypeHierarchy} for why this is safe.
 */
public class CachedHierarchyJavaView extends JavaView {

  private final List<String> dispatchPrefixes;
  private volatile CachingTypeHierarchy cachingTypeHierarchy;

  public CachedHierarchyJavaView(@Nonnull List<AnalysisInputLocation> inputLocations) {
    this(inputLocations, List.of());
  }

  /**
   * @param dispatchPrefixes when non-empty, restricts virtual-call subtype expansion to these
   *     package prefixes — see {@link CachingTypeHierarchy#subtypesOf}.
   */
  public CachedHierarchyJavaView(
      @Nonnull List<AnalysisInputLocation> inputLocations, @Nonnull List<String> dispatchPrefixes) {
    super(inputLocations);
    this.dispatchPrefixes = List.copyOf(dispatchPrefixes);
  }

  @Override
  @Nonnull
  public synchronized TypeHierarchy getTypeHierarchy() {
    if (cachingTypeHierarchy == null) {
      cachingTypeHierarchy = new CachingTypeHierarchy(super.getTypeHierarchy(), dispatchPrefixes);
    }
    return cachingTypeHierarchy;
  }

  /** Forwards to {@link CachingTypeHierarchy#setTotalTypesEstimate(long)}. */
  public void setTotalTypesEstimate(long totalTypesEstimate) {
    ((CachingTypeHierarchy) getTypeHierarchy()).setTotalTypesEstimate(totalTypesEstimate);
  }
}
