"""SpringBeanResolver — parses Spring XML <bean> definitions into a bean registry."""

import sys
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo


def _local(tag: str) -> str:
    """Strip XML namespace from a tag name."""
    return tag.split("}")[-1] if "}" in tag else tag


def _collect_xml_paths(entry: Path) -> list[Path]:
    """BFS over <import resource="..."/> directives, dedup by resolved path."""
    seen: set[Path] = {entry.resolve()}
    queue: deque[Path] = deque([entry])
    result: list[Path] = []
    while queue:
        current = queue.popleft()
        result.append(current)
        try:
            root = ET.parse(current).getroot()
        except ET.ParseError:
            print(f"Warning: could not parse '{current}', skipping", file=sys.stderr)
            continue
        for elem in root:
            if _local(elem.tag) != "import":
                continue
            resource = elem.get("resource", "")
            if not resource:
                continue
            resolved = (current.parent / resource).resolve()
            if not resolved.exists():
                print(
                    f"Warning: import '{resource}' in '{current}' not found, skipping",
                    file=sys.stderr,
                )
                continue
            if resolved not in seen:
                seen.add(resolved)
                queue.append(resolved)
    return result


def _parse_properties(elem: ET.Element) -> dict[str, dict[str, str]]:
    """Extract <property name="..." value="..."/> or <property name="..." ref="..."/> children."""
    return {
        child.get("name", ""): (
            {"ref": ref}
            if (ref := child.get("ref", ""))
            else {"value": child.get("value", "")}
        )
        for child in elem
        if _local(child.tag) == "property" and child.get("name", "")
    }


def _parse_spring_bean(elem: ET.Element) -> tuple[str, BeanInfo] | None:
    bean_id = elem.get("id", "")
    fqcn = elem.get("class", "")
    if not bean_id:
        if fqcn:
            print(
                f"Warning: bean with class '{fqcn}' has no id, skipping",
                file=sys.stderr,
            )
        return None
    if not fqcn:
        print(
            f"Warning: bean '{bean_id}' has no class attribute, skipping",
            file=sys.stderr,
        )
        return None
    scope = elem.get("scope", "singleton")
    autowire = elem.get("autowire", "")
    properties = _parse_properties(elem)
    return bean_id, BeanInfo(
        name=bean_id, fqcn=fqcn, scope=scope, properties=properties, autowire=autowire
    )


class SpringBeanResolver:
    """Implements BeanResolver for Spring XML <bean> definitions.

    Takes the whole list of contexts, not one: later contexts override earlier ones on a
    repeated id, which is a decision about the set and so belongs here rather than in a
    caller's loop.
    """

    def __init__(self, configs: list[Path]) -> None:
        self._configs = list(configs)

    def resolve(self) -> dict[str, BeanInfo]:
        beans: dict[str, BeanInfo] = {}
        for config_path in self._configs:
            beans.update(
                dict(
                    filter(
                        None,
                        (
                            _parse_spring_bean(elem)
                            for xml_path in _collect_xml_paths(config_path)
                            for elem in ET.parse(xml_path).getroot()
                            if _local(elem.tag) == "bean"
                        ),
                    )
                )
            )
        return beans
