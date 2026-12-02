import sqlite3
from xml.etree import ElementTree as ET

import pytest

from acd.l5x.elements import Routine
from acd.l5x.owner_docs import read_notes


def test_description_requires_owner_member_and_zero_rung():
    cur = sqlite3.connect(":memory:").cursor()
    cur.execute("create table comments(parent, member_ref, rung_content, record_type, tag_reference, record_string)")
    cur.executemany("insert into comments values(?,?,?,?,?,?)", [
        (2, 8, 0, 1, "", "one"), (2, 9, 0, 1, "", "two"),
        (3, 8, 0, 1, "", "foreign"), (2, 8, 42, 1, "", "rung")])
    assert read_notes(cur, 2, "Routine", {"Description"}, member_ref=8) == ({"Description": "one"}, [])
    cur.execute("insert into comments values(2,8,0,1,'','conflict')")
    notes, issues = read_notes(cur, 2, "Routine", {"Description"}, member_ref=8)
    assert not notes and issues[0]["code"] == "object-documentation"


@pytest.mark.parametrize("language", ["RLL", "ST", "SFC", "FBD"])
def test_routine_documentation_is_first_and_preserves_payload(language):
    routine = Routine("Main", "Main", language, ["NOP();"])
    routine._st_lines = [(0, "// line")]
    routine._sfc_names = {"StepName": "Step"}
    routine._description = "one]]>two"
    root = ET.fromstring(routine.to_xml())
    assert root[0].tag == "Description"
    assert root[0].text == "one]]>two"
