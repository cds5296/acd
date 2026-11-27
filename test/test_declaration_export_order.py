from pathlib import Path
from xml.etree import ElementTree as ET

from acd.api import ConvertAcdToL5x
from acd.l5x.elements import Controller, L5xElement, Routine, ScheduledProgram, Tag


def routines(names):
    return [Routine("Routine", name, "RLL", []) for name in names]


def names(xml, path):
    return [e.get("Name") for e in ET.fromstring(xml).findall(path)]


def test_declaration_sections_use_ascii_uppercase_name_order():
    source = ["_entry", "b", "Alpha_2", "alphaa"]
    expected = ["alphaa", "Alpha_2", "b", "_entry"]
    parent = L5xElement("parent")
    parent.routines = routines(source)
    assert names(parent.to_xml(), "Routines/Routine") == expected
    assert [r.name for r in parent.routines] == source
    parent.tags = [Tag("Tag", name, "Base", "DINT", None, "Read/Write", None, None, 0, [])
                   for name in source]
    assert names(parent.to_xml(), "Tags/Tag") == expected
    assert names(Controller._section_xml(parent, "tags", "Tags"), "Tag") == expected


def test_schedule_and_unverified_character_order_are_preserved():
    parent = L5xElement("parent")
    parent.scheduled_programs = [ScheduledProgram("ScheduledProgram", name)
                                 for name in ("second", "first")]
    parent.routines = routines(["Zed", "Écho", "Alpha"])
    assert names(parent.to_xml(), "ScheduledPrograms/ScheduledProgram") == ["second", "first"]
    assert names(parent.to_xml(), "Routines/Routine") == ["Zed", "Écho", "Alpha"]

def test_bundled_studio_declaration_order(tmp_path):
    stem = Path(__file__).resolve().parents[1] / "resources" / "ACDTestsWithAOI"
    preview = tmp_path / "preview.L5X"
    ConvertAcdToL5x(stem.with_suffix(".ACD"), preview).extract()

    def sections(path):
        root = ET.parse(path).find("Controller")
        result = {}
        owners = [root, *root.findall("Programs/Program"),
                  *root.findall("AddOnInstructionDefinitions/AddOnInstructionDefinition")]
        for owner in owners:
            for section in ("Tags/Tag", "Routines/Routine"):
                entries = [e.get("Name") for e in owner.findall(section)]
                if entries:
                    result[owner.tag, owner.get("Name"), section] = entries
        return result

    expected = sections(stem.with_suffix(".L5X"))
    actual = sections(preview)
    for key, native in expected.items():
        # Compare every native declaration in scope, including its position
        # relative to its neighbors. Extra declarations are a visibility issue.
        assert [name for name in actual[key] if name in native] == native
