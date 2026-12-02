from pathlib import Path
from xml.etree import ElementTree as ET
from acd.api import ConvertAcdToL5x


def test_ordinary_radix_presence_matches_the_bundled_reference(tmp_path):
    stem = Path(__file__).resolve().parents[1] / 'resources' / 'ACDTestsWithAOI'
    output = tmp_path / 'preview.L5X'
    ConvertAcdToL5x(stem.with_suffix('.ACD'), output).extract()
    def radixes(path):
        controller = ET.parse(path).find('Controller')
        return {(owner.get('Name'), tag.get('Name')): tag.get('Radix')
                for owner in [controller, *controller.findall('Programs/Program')]
                for tag in owner.findall('Tags/Tag')}
    expected, actual = radixes(stem.with_suffix('.L5X')), radixes(output)
    absent = [key for key, value in expected.items() if value is None]
    assert absent and all(key in actual and actual[key] is None for key in absent)
    explicit = {key: value for key, value in expected.items() if value in ('Float', 'Decimal', 'Hex')}
    assert explicit and all(actual[key] == value for key, value in explicit.items())
