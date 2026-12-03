"""Bounded, fixed-width naming prefixes on modern SFC routine records."""


def naming_fields(raw):
    from acd.l5x.elements import _XML_ILLEGAL_RE
    if len(raw) not in (324, 328):
        raise ValueError('Invalid SFC naming field size')
    names = {}
    for i,key in enumerate(('StepName','TransitionName','ActionName','StopName')):
        slot = raw[i*82:(i+1)*82]
        end = next((k for k in range(0,len(slot)-1,2) if slot[k:k+2] == bytes(2)), None)
        if end is None:
            raise ValueError('Unterminated SFC naming field')
        value = slot[:end].decode('utf-16-le')
        if not value:
            continue
        if _XML_ILLEGAL_RE.search(value):
            raise ValueError('Invalid SFC naming field')
        names[key] = value
    return names
