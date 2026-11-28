"""Diagnose editor-style scoped declarations without guessing their visibility."""
import re
from xml.etree import ElementTree as ET


def compare_program_index(controller, path):
    candidates = [(p,t) for p in controller.programs for t in p.tags
                  if re.fullmatch(r'__l[0-9A-Fa-f]{16}',t.name or '')]
    if not candidates:
        return []
    index = {}
    try:
        root = ET.parse(path).getroot()
        if root.tag=='LogixTagInfo' and root.get('Name')==controller.name:
            for p in root.findall('Programs/Program'):
                key=p.get('Name')
                lists = p.findall('Tags')
                names = [t.get('Name') for t in p.findall('Tags/Tag')]
                index[key] = (None if key in index or len(lists) != 1 or any(not n for n in names)
                              or len(set(names)) != len(names) else set(names))
    except (OSError,ET.ParseError):
        pass
    issues = []
    for p,t in candidates:
        names=index.get(p.name)
        if names is not None and t.name in names:
            t._indexed_program_name = True
        if (names is not None and t.name not in names
                and getattr(t, '_program_record_type', None) == 0x108
                and getattr(t, '_modern_program_descriptor', False)):
            t._indexed_editor_storage = True
            continue
        if names is not None and t.name in names and not t._l5x_exclude:
            continue
        state='omitted from preview' if t._l5x_exclude else 'present in preview'
        evidence=('scope index unavailable or ambiguous' if names is None else
                  'listed in scoped TagInfo' if t.name in names else 'absent from scoped TagInfo')
        issues.append(dict(code='program-tag-visibility',owner=p.name+'/'+t.name,object_id=t._source_oid,
                           reason=f'Editor-style declaration {state}, {evidence}; user visibility is unverified'))
    return issues
