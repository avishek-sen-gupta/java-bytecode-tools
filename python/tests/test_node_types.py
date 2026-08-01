import json
from enum import Enum

import pytest

from org.mojo.tools.node_types import NodeType


class TestNodeType:
    def test_is_a_plain_enum_whose_members_are_not_strings(self):
        assert issubclass(NodeType, Enum)
        assert not isinstance(NodeType.JAVA_METHOD, str)

    def test_member_values(self):
        assert NodeType.JAVA_METHOD.value == "java_method"
        assert NodeType.JSP.value == "jsp"
        assert NodeType.EL_EXPRESSION.value == "el_expression"

    def test_serialising_requires_an_explicit_value(self):
        with pytest.raises(TypeError):
            json.dumps({"node_type": NodeType.JAVA_METHOD})
        assert (
            json.dumps({"node_type": NodeType.JAVA_METHOD.value})
            == '{"node_type": "java_method"}'
        )
