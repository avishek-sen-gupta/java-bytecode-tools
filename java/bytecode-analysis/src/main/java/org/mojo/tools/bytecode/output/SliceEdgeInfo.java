package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * @param field set on HEAP edges only
 * @param value set on CONST_PARAM edges only — the literal that reached the parameter
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record SliceEdgeInfo(String kind, String field, String value) {}
