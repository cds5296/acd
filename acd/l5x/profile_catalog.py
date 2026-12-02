"""Catalog fallback for identified module profiles with a verified naming contract."""
from xml.etree import ElementTree as ET


def profile_catalog_number(profile, identity, major, minor):
    if profile is None or not profile.properties or not all(identity):
        return None
    section = ET.fromstring('<public>' + profile.properties + '</public>')
    numbers = section.findall('CatNum')
    if len(numbers) != 1 or numbers[0].attrib or len(numbers[0]):
        return None
    number = numbers[0].text
    ports = {port.kind for port in profile.ports.values()}

    # SAFETY-AT172B, pp. 10 and 12, identifies these two revisions as Series B.
    if (identity[0] == 1 and (major, minor) == (2, 1) and 'PointIO' in ports
            and number in ('1734-IB8S', '1734-OB8S')):
        return number + '/B'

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

