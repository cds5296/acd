"""Route object-level documentation using the comment owner, kind and selector."""

SELECTORS = {(1, ''): 'Description', (12, '__REVISION_NOTE__'): 'RevisionNote',
             (13, 'DI_EXT_HELP'): 'AdditionalHelpText'}


def read_notes(cursor, parent, owner, fields, *, member_ref=0):
    required = {'parent', 'member_ref', 'rung_content', 'record_type', 'tag_reference', 'record_string'}
    columns = {row[1] for row in cursor.execute('PRAGMA table_info(comments)')}
    if not required.issubset(columns):
        return {}, [dict(code='object-documentation', owner=owner,
                         reason='Comment schema lacks fields needed to distinguish documentation roles')]
    groups = {}
    for kind, selector, text in cursor.execute(
        "SELECT record_type,tag_reference,record_string FROM comments "
        "WHERE parent=? AND member_ref=? AND rung_content=0 AND record_type IN (1,12,13)",
        (parent, member_ref),
    ):
        key = SELECTORS.get((kind, selector))
        if key in fields and text:
            groups.setdefault(key, set()).add(text)
    notes, issues = {}, []
    for key, values in groups.items():
        if len(values) == 1:
            notes[key] = values.pop()
        else:
            issues.append(dict(code='object-documentation', owner=owner,
                               reason=f'Conflicting {key} records'))
    return notes, issues
