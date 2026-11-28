"""Studio document framing for element-only containers; leave payload bytes alone."""
import re


# Quoted attributes, comments, and CDATA are indivisible tokens.
_MARKUP = re.compile(
    r"""<!\[CDATA\[.*?\]\]>|<!--.*?-->|<\?.*?\?>|</?[\w:.-]+(?:[^<>"']|"[^"]*"|'[^']*')*>""",
    re.DOTALL,
)
_NAME = re.compile(r'</?([\w:.-]+)')
_CONTAINERS = frozenset("""
    RSLogix5000Content Controller DataTypes Modules Module Ports Port Programs Program
    Routines Routine Tasks Task ScheduledPrograms Tags AddOnInstructionDefinitions
    AddOnInstructionDefinition Parameters LocalTags Members DataType RLLContent STContent
    Tag Comments FBDContent Sheet SFCContent Condition
""".split())


_WRAPPED = frozenset(('Controller', 'Module', 'MessageParameters', 'AddOnInstructionDefinition', 'Connection', 'Step'))
_ATTRIBUTE = re.compile(r""" [\w.:-]+=(?:"[^"]*"|'[^']*')""")


def wrap_opening(name, token):
    # The native serializer starts a new line after the eleventh attribute,
    # including when only the closing delimiter remains on the next line.
    if name not in _WRAPPED or token.count('=') < 11:
        return token
    attributes = list(_ATTRIBUTE.finditer(token))
    if len(attributes) < 11:
        return token
    end = attributes[10].end()
    return token if token[end:end + 1] in ('\r', '\n') else token[:end] + '\n' + token[end:]


def studio_document(xml):
    parts = []
    owners = []
    end = 0
    previous = ''
    for token in _MARKUP.finditer(xml):
        text = token.group()
        gap = xml[end:token.start()]
        match = _NAME.match(text)
        name = match[1] if match else ''
        close = text.startswith('</')
        if not close:
            text = wrap_opening(name, text)
        empty = (close and not gap and not previous.endswith('/>') and previous.startswith('<' + name)
                 and owners[-1:] == [name] and _NAME.match(previous)[1] == name)
        if empty and name in ('ScheduledProgram', 'Tags', 'Routine'):
            parts[-1] = previous[:-1] + '/>'
            owners.pop()
        else:
            description_boundary = owners[-1:] == ['Description'] and (
                (previous == '<Description>' and text.startswith('<![CDATA['))
                or (close and name == 'Description' and previous.startswith('<![CDATA[')))
            if not gap and not empty and (description_boundary or (owners and owners[-1] in _CONTAINERS)):
                gap = '\n'
            if gap:
                parts.append(gap)
            parts.append(text)
            if close:
                owners.pop()
            elif name and not text.endswith('/>'):
                owners.append(name)
        end = token.end()
        previous = text
    parts.append(xml[end:])
    if not xml.endswith('\n'):
        parts.append('\n')
    return ''.join(parts)
