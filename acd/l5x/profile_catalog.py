"""Catalog fallback for identified module profiles with a verified naming contract."""
from xml.etree import ElementTree as ET


# Require the literal Catalog keyword, physical port and listed revision.
# These are not general rules mapping a firmware major to a hardware series.
VERIFIED_SERIES = (
    # SAFETY-AT172B, pp. 10 and 12.
    (('1734-IB8S', '1734-OB8S'), 'PointIO', ((2, 1),), 'B'),
    # 1734-RN020B, firmware revision history for the Series C ASCII modules.
    (('1734-232ASC', '1734-485ASC'), 'PointIO', ((4, 1), (4, 2), (4, 3)), 'C'),
    # CompactLogix 5370 release note 61912, Compact I/O series/revision table.
    (('1769-IG16', '1769-OG16'), 'Compact', ((3, 1),), 'A'),
    # Weidmüller AN0011 p. 8 (5.001); Rockwell 1734-RN017 (5.015);
    # Rockwell 1734-UM017F pp. 12 and 28 (Series C adapter).
    (('1734-AENTR',), 'PointIO', ((5, 1), (5, 15)), 'B'),
    (('1734-AENTR',), 'PointIO', ((6, 12),), 'C'),
)


def profile_catalog_number(profile, identity, major, minor):
    if profile is None or not profile.properties or not all(identity):
        return None
    section = ET.fromstring('<public>' + profile.properties + '</public>')
    numbers = section.findall('CatNum')
    if len(numbers) != 1 or numbers[0].attrib or len(numbers[0]):
        return None
    number = numbers[0].text
    ports = {port.kind for port in profile.ports.values()}

    # The POINT discrete identities reported in upstream #77 have a series
    # suffix. Qualify the source model and revision before using that spelling.
    if 'PointIO' in ports and major == 3:
        if identity == (1, 7, 216) and number == '1734-IB8' and minor in (1, 31):
            return '1734-IB8/C'
        if identity == (1, 7, 232) and number == '1734-OB8' and minor == 1:
            return '1734-OB8/C'
    if identity[0] == 1:
        for models, port, revisions, series in VERIFIED_SERIES:
            if number in models and port in ports and (major, minor) in revisions:
                return number + '/' + series

    # EDS AOP Catalog keyword, 1756-PM002. Only use the observed profile forms
    # with an explicit catalog node. Other add-on profiles can require a series suffix.
    loaders = section.findall('PL')
    vendors = section.findall('Vendor')
    if ('EN' not in ports or len(vendors) != 1 or not vendors[0].text or len(vendors[0])
            or len(loaders) != 1 or loaders[0].text not in ('01', '02')
            or len(loaders[0].findall('Version')) != 1):
        return None
    if number is None:
        return '_'.join(f'{part:04X}' for part in identity)
    return number if number.strip() == number and number else None
