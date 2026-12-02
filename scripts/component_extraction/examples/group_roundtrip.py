"""Run the ten-step data protocol example on a shared SVG fixture; no OS clipboard."""
import argparse
import json
from pathlib import Path
if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]));__package__='scripts.component_extraction.examples'
from ..group_api import operate


def roundtrip(fixture):
    fixture=Path(fixture);data=json.loads(fixture.read_text('utf-8'));state=None;trace=[]
    def call(action,**parameters):
        nonlocal state
        answer=operate(state,action,parameters)
        if answer['status']!='success':raise ValueError(answer['error'])
        state=answer['state'];trace.append({'action':action,'status':answer['status'],'verification':answer['verification']})
        return answer['result']
    ids=[]
    for component in data['components']:
        p=dict(component);p['svg']=(fixture.parent/p.pop('svg_file')).read_bytes().decode('utf-8')
        ids.append(call('component_add',**p)['component_id'])
    original_assets=json.loads(json.dumps(state['assets']))
    call('select',ids=ids[:2]);group=call('group',name='共享素材组合')['group_id']
    call('group_update',id=group,translate=[20,15]);call('group_update',id=group,scale=1.25)
    payload=call('group_copy',id=group)['payload'];pasted=call('group_paste',payload=payload,offset=[140,20])['group_id']
    call('ungroup',id=pasted);definition=call('group_save',id=group,name='共享素材组合')['definition']
    call('group_load',definition=definition,offset=[220,120]);call('group_validate')
    assert state['assets']==original_assets
    return {'schema_version':1,'status':'success','scope':'data_interface_only_no_OS_clipboard','trace':trace,'state':state,'payload':payload,'definition':definition,
        'original_assets_unchanged':True,'original_component_ids_retained':all(key in state['nodes'] for key in ids)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=roundtrip(a.fixture);a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('state','payload','definition')},ensure_ascii=False))
