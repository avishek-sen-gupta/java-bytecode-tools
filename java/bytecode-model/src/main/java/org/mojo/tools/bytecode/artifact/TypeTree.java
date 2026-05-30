package org.mojo.tools.bytecode.artifact;

import com.fasterxml.jackson.annotation.JsonSubTypes;
import com.fasterxml.jackson.annotation.JsonTypeInfo;
import java.util.List;

@JsonTypeInfo(use = JsonTypeInfo.Id.NAME, property = "kind")
@JsonSubTypes({
  @JsonSubTypes.Type(value = TypeTree.ClassType.class, name = "class"),
  @JsonSubTypes.Type(value = TypeTree.Parameterized.class, name = "parameterized"),
  @JsonSubTypes.Type(value = TypeTree.ArrayType.class, name = "array"),
  @JsonSubTypes.Type(value = TypeTree.Wildcard.class, name = "wildcard"),
  @JsonSubTypes.Type(value = TypeTree.TypeVar.class, name = "type_var"),
})
public sealed interface TypeTree
    permits TypeTree.ClassType,
        TypeTree.Parameterized,
        TypeTree.ArrayType,
        TypeTree.Wildcard,
        TypeTree.TypeVar {

  record ClassType(String fqcn) implements TypeTree {}

  record Parameterized(String rawType, List<TypeTree> args) implements TypeTree {}

  record ArrayType(TypeTree component) implements TypeTree {}

  record Wildcard(List<TypeTree> upper, List<TypeTree> lower) implements TypeTree {}

  record TypeVar(String name) implements TypeTree {}
}
