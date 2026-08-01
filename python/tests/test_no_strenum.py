from precommit_checks.no_strenum import Violation, find_violations


class TestFindViolations:
    def test_plain_import_and_subclass(self):
        source = "from enum import StrEnum\n\n\nclass Kind(StrEnum):\n    A = 'a'\n"
        assert find_violations(source) == [Violation(line=4, class_name="Kind")]

    def test_aliased_import(self):
        source = "from enum import StrEnum as SE\n\n\nclass Kind(SE):\n    A = 'a'\n"
        assert find_violations(source) == [Violation(line=4, class_name="Kind")]

    def test_module_qualified_base(self):
        source = "import enum\n\n\nclass Kind(enum.StrEnum):\n    A = 'a'\n"
        assert find_violations(source) == [Violation(line=4, class_name="Kind")]

    def test_aliased_module_qualified_base(self):
        source = "import enum as e\n\n\nclass Kind(e.StrEnum):\n    A = 'a'\n"
        assert find_violations(source) == [Violation(line=4, class_name="Kind")]

    def test_subclass_of_a_local_strenum_is_also_a_violation(self):
        source = (
            "from enum import StrEnum\n\n\n"
            "class Base(StrEnum):\n    A = 'a'\n\n\n"
            "class Child(Base):\n    B = 'b'\n"
        )
        assert find_violations(source) == [
            Violation(line=4, class_name="Base"),
            Violation(line=8, class_name="Child"),
        ]

    def test_prose_mentioning_strenum_is_not_a_violation(self):
        source = '"""Uses StrEnum for constrained fields."""\n\n# StrEnum is banned\nx = "StrEnum"\n'
        assert find_violations(source) == []

    def test_plain_enum_is_not_a_violation(self):
        source = "from enum import Enum\n\n\nclass Kind(Enum):\n    A = 'a'\n"
        assert find_violations(source) == []

    def test_importing_strenum_without_subclassing_is_not_a_violation(self):
        source = "from enum import StrEnum\n\nisinstance(x, StrEnum)\n"
        assert find_violations(source) == []
