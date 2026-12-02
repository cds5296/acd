"""Studio wrapping of complete L5K data literals. DefaultData uses another format."""
import re


_LITERAL = re.compile(r"""\[|\]|,|'(?:\$[\s\S]|[^'$])*'|-?[0-9][A-Za-z0-9.#$+_-]*""")


def wrap_data(value):
    if not value.startswith('[') or len(value) <= 80:
        return value
    size = position = 0
    parts = []
    for match in _LITERAL.finditer(value):
        if match.start() != position:
            return value
        position = match.end()
        token = match[0]
        parts.append(token)
        if token in ('[', ']', ','):
            continue
        size += len(token)
        if size > 80:
            parts.append('\n\t\t')
            size = 0
    return ''.join(parts) if position == len(value) else value
