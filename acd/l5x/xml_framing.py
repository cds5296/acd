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
    Tag Comments EngineeringUnits FBDContent Sheet SFCContent Condition
""".split())


_CDATA_FIELDS = frozenset(('Description', 'Data', 'DefaultData', 'DataValueMember', 'Comment', 'EngineeringUnit',
                          'Text', 'Line', 'RevisionNote', 'AdditionalHelpText'))


def cdata_only(xml, end, owner):
    # A literal ]]> is serialized as adjacent CDATA sections. Do not insert
    # whitespace between them or into an element that also contains text.
    while xml.startswith('<![CDATA[', end):
        stop = xml.find(']]>', end + 9)
        if stop < 0:
            return False
        end = stop + 3
    while end < len(xml) and xml[end] in ' \t\r\n':
        end += 1
    return xml.startswith('</' + owner + '>', end)


_WRAPPED = frozenset(('Controller', 'Module', 'MessageParameters', 'AddOnInstructionDefinition', 'Connection', 'Step'))
_ATTRIBUTE = re.compile(r""" [\w.:-]+=(?:"[^"]*"|'[^']*')""")


# Each schema has one observed relative order for its optional attributes.
_SCHEMA_ATTRIBUTES = {
    'Tag': ('Tags',
        'Name Class TagType DataType Dimensions Radix Usage AliasFor Constant ExternalAccess'.split()),
    'Parameter': ('Parameters',
        'Name TagType DataType Dimensions Usage Radix AliasFor Required Visible ExternalAccess Constant'.split()),
    'Program': ('Programs',
        'Name TestEdits MainRoutineName FaultRoutineName Disabled Class SynchronizeRedundancyDataAfterExecution UseAsFolder'.split()),
    'Connection': ('Connections',
        'Name RPI Type InputCxnPoint OutputCxnPoint OutputSize InputSize EventID ProgrammaticallySendEventTrigger TimeoutMultiplier NetworkDelayMultiplier ReactionTimeLimit MaxObservedNetworkDelay Unicast Priority InputConnectionType InputProductionTrigger ConnectionPath InputTagSuffix OutputTagSuffix'.split()),
    'AddOnInstructionDefinition': ('AddOnInstructionDefinitions',
        'Name Class Revision RevisionExtension Vendor ExecutePrescan ExecutePostscan ExecuteEnableInFalse CreatedDate CreatedBy EditedDate EditedBy SoftwareRevision'.split()),
}


def order_opening(name, parent, token):
    schema = _SCHEMA_ATTRIBUTES.get(name)
    if schema is None or parent != schema[0]:
        return token
    end = len(name) + 1
    parts = {}
    for match in _ATTRIBUTE.finditer(token, end):
        key = match.group()[1:].split('=', 1)[0]
        if match.start() != end or key not in schema[1] or key in parts:
            return token
        parts[key] = match.group()
        end = match.end()
    if token[end:] not in ('>', '/>'):
        return token
    return '<' + name + ''.join(parts[key] for key in schema[1] if key in parts) + token[end:]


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
    framed = None
    for token in _MARKUP.finditer(xml):
        text = token.group()
        gap = xml[end:token.start()]
        match = _NAME.match(text)
        name = match[1] if match else ''
        close = text.startswith('</')
        if not close and name and "ExtendedProperties" not in owners:
            text = order_opening(name, owners[-1] if owners else None, text)
            text = wrap_opening(name, text)
        empty = (close and not gap and not previous.endswith('/>') and previous.startswith('<' + name)
                 and owners[-1:] == [name] and _NAME.match(previous)[1] == name)
        if empty and name in ('ScheduledProgram', 'Tags', 'Routine'):
            parts[-1] = previous[:-1] + '/>'
            owners.pop()
        else:
            boundary = False
            if (owners and owners[-1] in _CDATA_FIELDS and 'ExtendedProperties' not in owners
                    and text.startswith('<![CDATA[') and not gap.strip()
                    and previous.startswith('<' + owners[-1]) and _NAME.match(previous)[1] == owners[-1]
                    and cdata_only(xml, token.end(), owners[-1])):
                framed = len(owners)
                boundary = True
            elif framed == len(owners) and close and name == owners[-1]:
                boundary = True
                framed = None
            if not gap and not empty and (boundary or (owners and owners[-1] in _CONTAINERS)):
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
