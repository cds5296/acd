from types import SimpleNamespace as N
from acd.l5x.tag_visibility import compare_program_index


def test_scoped_index_cannot_delete_or_reassign_a_program_declaration(tmp_path):
    name='__l1234567890ABCDEF'
    def prog(n):
        return N(name=n,tags=[N(name=name,_source_oid=1,_l5x_exclude=False)])
    ctrl=N(name='Controller',programs=[prog('A'),prog('B')])
    path=tmp_path/'TagInfo.XML'
    path.write_text(f'<LogixTagInfo Name="Controller"><Programs><Program Name="A"><Tags><Tag Name="{name}"/>'
                    '</Tags></Program><Program Name="B"><Tags/></Program></Programs></LogixTagInfo>')
    issues=compare_program_index(ctrl,path)
    assert len(issues)==1 and issues[0]['owner']=='B/'+name
    assert 'present in preview' in issues[0]['reason'] and 'absent from scoped' in issues[0]['reason']
    assert [p.tags[0].name for p in ctrl.programs]==[name,name]
    path.write_text('<broken')
    assert all('unavailable' in i['reason'] for i in compare_program_index(ctrl,path))


def test_editor_storage_needs_record_kind_descriptor_and_scope_index(tmp_path):
    name = '__l1234567890ABCDEF'
    def tag(record_type, layout=True):
        return N(name=name, _source_oid=1, _l5x_exclude=False,
                 _program_record_type=record_type, _modern_program_descriptor=layout)
    hidden, ordinary, indexed, unknown, incomplete = tag(264),tag(256),tag(264),tag(264,False),tag(264)
    ctrl = N(name='C',programs=[N(name=p,tags=[t]) for p,t in
             zip('ABCDE',[hidden,ordinary,indexed,unknown,incomplete])])
    content = ''.join('<Program Name="'+p+'"><Tags/></Program>' for p in 'ABD')
    path = tmp_path/'TagInfo.XML'
    path.write_text('<LogixTagInfo Name="C"><Programs>'+content+
                    '<Program Name="C"><Tags><Tag Name="'+name+'"/></Tags></Program>'+
                    '<Program Name="E"/></Programs></LogixTagInfo>')
    issues = compare_program_index(ctrl,path)
    assert hidden._indexed_editor_storage and indexed._indexed_program_name
    assert {i['owner'] for i in issues} == {p+'/'+name for p in 'BDE'}
    assert all(not getattr(t,'_indexed_editor_storage',False) for t in [ordinary,indexed,unknown,incomplete])
