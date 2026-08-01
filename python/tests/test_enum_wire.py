import json

from org.mojo.tools.xtrace_types import NodeKind, enum_value


class TestEnumValue:
    def test_serialises_members_to_their_wire_value(self):
        payload = {"kind": NodeKind.BRANCH}
        assert json.dumps(payload, default=enum_value) == '{"kind": "branch"}'
