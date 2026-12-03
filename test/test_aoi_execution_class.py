from types import SimpleNamespace
from acd.l5x.aoi_defaults import aoi_class


def test_execution_class_requires_both_context_and_a_verified_typed_default_record():
    safety = [SimpleNamespace(cls='Safety')]
    assert aoi_class(264, safety) == 'Standard'
    assert aoi_class(265, safety) == 'Safety'
    assert aoi_class(257, safety) is None
    assert aoi_class(264, []) is None
    assert aoi_class(265, [SimpleNamespace(cls='Standard')]) is None


def test_completeness_reports_only_the_remaining_settings():
    from acd.l5x.completeness import assess

    aoi = SimpleNamespace(name='Control', cls='Standard', execute_prescan='false', execute_postscan='false',
                          execute_enable_in_false='false', routines=[])
    controller = SimpleNamespace(name='Controller', tags=[], modules=[], programs=[], aois=[aoi])
    project = SimpleNamespace(controller=controller)
    assert not [issue for issue in assess(project) if issue['code'] == 'aoi-configuration']
    aoi.execute_postscan = None
    assert [issue['reason'] for issue in assess(project) if issue['code'] == 'aoi-configuration'] == [
        'Unverified AOI settings: execute_postscan']
    aoi.cls = None
    assert [issue['reason'] for issue in assess(project) if issue['code'] == 'aoi-configuration'] == [
        'Unverified AOI settings: class, execute_postscan']
    aoi.execute_prescan = None
    assert [issue['reason'] for issue in assess(project) if issue['code'] == 'aoi-configuration'] == [
        'Unverified AOI settings: class, execute_prescan, execute_postscan']
