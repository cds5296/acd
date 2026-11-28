"""Diagnose editor-style scoped declarations without guessing their visibility."""
import re
from xml.etree import ElementTree as ET


def output_parameters(program, entries):
    from collections import defaultdict
    by_source = defaultdict(list)
    for tag in program.tags:
        if getattr(tag, '_program_usage', None) == 'Output':
            by_source[tag._program_source_name].append(tag)
    problems = []
    for source, tags in by_source.items():
        if len(tags) != 1:
            continue
        public = tags[0]
        if (public.name != '__INTERNAL_' + source or public._program_record_type != 256
                or public.name in entries):
            continue
        shadow_name = f'__SHADOW_{public._source_oid:08X}'
        shadows = by_source.get(shadow_name, ())
        indexed = entries.get(source)
        if (len(shadows) != 1 or indexed is None or indexed.get('IOI') != public._program_ioi
                or indexed.get('DataType') != public.data_type or indexed.get('ExtAcc') != public.external_access
                or shadows[0]._program_record_type != 264 or shadows[0].name != source
                or shadows[0].data_type != public.data_type
                or any(t.name == source and t is not shadows[0] for t in program.tags)):
            problems.append(dict(code='program-output-parameter', owner=program.name+'/'+source,
                                 reason='Public parameter, scoped TagInfo and shadow identities disagree'))
            continue
        shadows[0]._indexed_editor_storage = True
        public.name = source
        public.usage = 'Output'
        public.constant = public._program_constant
    return problems


def compare_program_index(controller, path):
    candidates = [(p,t) for p in controller.programs for t in p.tags
                  if re.fullmatch(r'__l[0-9A-Fa-f]{16}',t.name or '')]
    outputs = [p for p in controller.programs if any(getattr(t, '_program_usage', None) == 'Output' for t in p.tags)]
    if not candidates and not outputs:
        return []
    entries = {}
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
                if index[key] is not None:
                    entries[key] = {t.get('Name'): t for t in p.findall('Tags/Tag')}
    except (OSError,ET.ParseError):
        pass
    issues = []
    for p in outputs:
        if index.get(p.name) is not None:
            issues.extend(output_parameters(p, entries[p.name]))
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
