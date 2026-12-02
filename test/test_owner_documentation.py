import sqlite3
from acd.l5x.owner_docs import read_notes


def test_documentation_kind_scope_member_and_conflicts():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comments(parent,member_ref,rung_content,record_type,tag_reference,record_string)')
    db.executemany('INSERT INTO comments VALUES(?,?,?,?,?,?)', [
        (2,0,0,1,'','diagram ]]>'), (2,0,0,12,'__REVISION_NOTE__','rev'),
        (2,0,0,13,'DI_EXT_HELP','extra'), (2,2,0,1,'','member'),
        (2,0,1,1,'','rung'), (1,0,0,1,'','other object'), (2,0,0,7,'','other kind')])
    fields = ['Description','RevisionNote','AdditionalHelpText']
    assert read_notes(db,2,'Owner',fields) == (
        dict(Description='diagram ]]>',RevisionNote='rev',AdditionalHelpText='extra'), [])
    db.execute("INSERT INTO comments VALUES(2,0,0,1,'','different')")
    notes, issues = read_notes(db,2,'Owner',fields)
    assert 'Description' not in notes and issues[0]['owner'] == 'Owner'
    assert notes['AdditionalHelpText'] == 'extra'
    db.close()
