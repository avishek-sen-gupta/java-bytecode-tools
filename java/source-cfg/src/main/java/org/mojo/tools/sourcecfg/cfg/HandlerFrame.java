package org.mojo.tools.sourcecfg.cfg;

import com.sun.source.util.TreePath;
import java.util.List;
import org.mojo.tools.sourcecfg.SourceSpan;

/**
 * A try statement. The try body sees its handlers; its catch bodies see the same frame with no
 * handlers. Both share {@code id}, so they share finally copies.
 */
record HandlerFrame(
    int id,
    List<Handler> handlers,
    List<TreePath> finallyBody,
    boolean hasFinally,
    SourceSpan finallySpan,
    List<Frame> outer)
    implements Frame {}
