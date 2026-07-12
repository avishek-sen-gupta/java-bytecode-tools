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

  private volatile CachingTypeHierarchy cachingTypeHierarchy;

  public CachedHierarchyJavaView(@Nonnull List<AnalysisInputLocation> inputLocations) {
    super(inputLocations);
  }

  @Override
  @Nonnull
  public synchronized TypeHierarchy getTypeHierarchy() {
    if (cachingTypeHierarchy == null) {
      cachingTypeHierarchy = new CachingTypeHierarchy(super.getTypeHierarchy());
    }
    return cachingTypeHierarchy;
  }

  /** Forwards to {@link CachingTypeHierarchy#setTotalTypesEstimate(long)}. */
  public void setTotalTypesEstimate(long totalTypesEstimate) {
    ((CachingTypeHierarchy) getTypeHierarchy()).setTotalTypesEstimate(totalTypesEstimate);
  }
}
