"""Group protocol tests exercise the actual shared JavaScript via Python bridge."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.component_extraction.group_api import operate,run_request

SVG='<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 3 24 14"><path id="same" d="M0 4H20V14H0Z"/></svg>'


class GroupTests(unittest.TestCase):
    def call(self,state,action,**parameters):
        result=operate(state,action,parameters);self.assertEqual(result['status'],'success',result.get('error'))
        return result['state'],result['result']

    def fixture(self,count=3):
        state=None;ids=[]
        for n in range(count):
            state,r=self.call(state,'component_add',svg=SVG,source_component_id='source-'+str(n),source_instance_id='original-'+str(n),
                matrix=[1,0,0,1,n*40,20],placement={'unit':'pt','component_to_figure_matrix':[1,0,0,1,n*40,20]},paint_order=n)
            ids.append(r['component_id'])
        return state,ids

    def test_group_move_scale_ungroup_preserves_latest_coordinates_and_identity(self):
        s,ids=self.fixture(2);original=deepcopy(s)
        s,r=self.call(s,'group',ids=ids);g=r['group_id']
        self.assertEqual(len(s['catalogue']['definitions']),0)
        s,_=self.call(s,'group_update',id=g,translate=[10,30],scale=2,pivot=[0,0])
        s,_=self.call(s,'ungroup',id=g)
        for i,key in enumerate(ids):
            self.assertEqual(s['nodes'][key]['matrix'],[2,0,0,2,10+80*i,70])
            for field in ('id','source_component_id','source_instance_id','asset_ref','placement','source_paint_order','original_world_matrix'):
                self.assertEqual(s['nodes'][key][field],original['nodes'][key][field])
        self.assertEqual(s['assets'],original['assets'])

    def test_nested_reset_restores_all_matrices_without_flattening(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);inner=r['group_id']
        s,r=self.call(s,'group',ids=[inner,ids[2]]);outer=r['group_id'];created=deepcopy(s)
        s,_=self.call(s,'group_update',id=outer,translate=[19,-8],scale=1.7)
        s,_=self.call(s,'node_update',id=ids[0],translate=[3,7])
        s,_=self.call(s,'group_reset',id=outer)
        self.assertEqual(s['nodes'],created['nodes']);self.assertEqual(s['assets'],created['assets'])

    def test_copy_paste_twice_remaps_all_ids_and_keeps_asset_bytes_and_paint_order(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);inner=r['group_id']
        s,r=self.call(s,'group',ids=[inner,ids[2]]);outer=r['group_id']
        s,r=self.call(s,'group_copy',id=outer);payload=r['payload'];sets=[]
        for n in range(2):
            s,r=self.call(s,'group_paste',payload=payload,offset=[50*n,20]);sets.append(set(r['id_map'].values()))
            self.assertTrue(all(k not in r['id_map'] for k in r['id_map'].values()))
            members=[s['nodes'][r['id_map'][key]] for key in payload['bundle']['paint_order']]
            self.assertEqual([m['source_component_id'] for m in members],['source-0','source-1','source-2'])
            self.assertEqual([m['paint_rank'] for m in members],sorted(m['paint_rank'] for m in members))
            self.assertEqual(len({m['asset_ref'] for m in members}),1)
        self.assertFalse(sets[0]&sets[1]);self.assertEqual(len(s['assets']),1)

    def test_saved_definitions_are_deduplicated_and_load_independent_nested_instances(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);g=r['group_id']
        s,r=self.call(s,'group_save',id=g,name='可复用');d=r['definition'];self.assertFalse(r['reused_definition'])
        s,r=self.call(s,'group_save',id=g);self.assertTrue(r['reused_definition'])
        self.assertEqual(len(s['catalogue']['definitions']),1)
        s,r=self.call(s,'group_load',definition=d,offset=[100,50]);loaded=r['group_id']
        self.assertNotEqual(g,loaded)
        s,r=self.call(s,'group_save',id=loaded);self.assertTrue(r['reused_definition'])
        self.assertEqual(len(s['catalogue']['definitions']),1)

    def test_interleaved_paint_ranks_are_not_reordered_by_grouping_or_selection(self):
        s,ids=self.fixture();before=[s['nodes'][k]['paint_rank'] for k in ids]
        s,r=self.call(s,'group',ids=[ids[0],ids[2]]);g=r['group_id']
        s,_=self.call(s,'select',ids=[g]);s,_=self.call(s,'group_update',id=g,translate=[1,2])
        self.assertEqual([s['nodes'][k]['paint_rank'] for k in ids],before)

    def test_invalid_operations_are_atomic_and_return_stable_errors(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);g=r['group_id']
        for action,params,code in [
            ('group',{'ids':[ids[0],ids[2]]},'NOT_SIBLINGS'),
            ('group_update',{'id':g,'scale':0},'INVALID_SCALE'),
            ('group_update',{'id':g,'scale_x':2},'NON_UNIFORM_GROUP_SCALE'),
            ('selection_transform',{'ids':[g,ids[0]],'scale':2},'OVERLAPPING_SELECTION'),
            ('group',{'ids':[g]},'SELECTION_TOO_SMALL')]:
            with self.subTest(action=action,params=params):
                result=operate(s,action,params);self.assertEqual(result['error']['code'],code);self.assertEqual(result['state'],s)
        malformed=run_request({'schema_version':1,'state':s,'action':'group','parameters':[]})
        self.assertEqual(malformed['error']['code'],'INVALID_PARAMETERS')

    def test_tampered_svg_digest_and_definition_fail_without_partial_paste(self):
        s,ids=self.fixture(2);s,r=self.call(s,'group',ids=ids);g=r['group_id']
        s,r=self.call(s,'group_copy',id=g);p=r['payload'];a=next(iter(p['bundle']['assets'].values()));a['svg']=a['svg'].replace('H20','H19')
        result=operate(s,'group_paste',{'payload':p});self.assertEqual(result['error']['code'],'ASSET_HASH_MISMATCH');self.assertEqual(result['state'],s)
        s,r=self.call(s,'group_save',id=g);d=r['definition'];d['bundle']['nodes'][-1]['matrix'][4]+=2
        result=operate(s,'group_load',{'definition':d});self.assertEqual(result['error']['code'],'DEFINITION_HASH_MISMATCH')

    def test_reset_refuses_changed_membership_and_real_viewbox_is_not_guessed(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids);g=r['group_id']
        s,_=self.call(s,'delete',ids=[ids[0]])
        self.assertEqual(operate(s,'group_reset',{'id':g})['error']['code'],'LAYOUT_HIERARCHY_CHANGED')
        with self.assertRaisesRegex(ValueError,'viewBox'):
            operate(None,'component_add',{'svg':SVG,'viewBox':[0,0,2,2],'source_component_id':'x'})

    def test_cli_json_job_dispatches_to_shared_core_and_preserves_old_api(self):
        from scripts.component_extraction.component_cli import main
        from contextlib import redirect_stdout
        from io import StringIO
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'request.json').write_text(json.dumps({'schema_version':1,'action':'group_validate'}),encoding='utf-8')
            (p/'job.json').write_text(json.dumps({'schema_version':1,'action':'group-op','parameters':{'request':'request.json','output':'out'}}),encoding='utf-8')
            with redirect_stdout(StringIO()):code=main(['run','--job',str(p/'job.json')])
            self.assertEqual(code,0);answer=json.loads((p/'out/operation-result.json').read_text('utf-8'))
            self.assertEqual(answer['verification']['component_count'],0)

    def test_membership_update_preserves_world_geometry_and_prevents_cycles(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);g=r['group_id']
        s,_=self.call(s,'group_update',id=g,translate=[20,30],scale=2,pivot=[0,0])
        original=s['nodes'][ids[2]]['matrix'].copy()
        s,_=self.call(s,'group_update',id=g,add_ids=[ids[2]])
        self.assertEqual(s['nodes'][ids[2]]['parent_id'],g)
        s,_=self.call(s,'group_update',id=g,remove_ids=[ids[2]])
        self.assertEqual(s['nodes'][ids[2]]['matrix'],original)
        result=operate(s,'group_update',{'id':g,'add_ids':[g]})
        self.assertEqual(result['error']['code'],'CYCLE');self.assertEqual(result['state'],s)

    def test_catalogue_import_does_not_discard_existing_definitions_and_hash_audit_detects_tampering(self):
        s,ids=self.fixture();s,r=self.call(s,'group',ids=ids[:2]);g=r['group_id'];s,r=self.call(s,'group_save',id=g)
        catalogue=deepcopy(s['catalogue']);s,_=self.call(s,'group_update',id=g,scale=2);s,_=self.call(s,'group_save',id=g)
        s,_=self.call(s,'catalogue_import',catalogue=catalogue);self.assertEqual(len(s['catalogue']['definitions']),2)
        damaged=deepcopy(s);next(iter(damaged['assets'].values()))['svg']+=' '
        result=operate(damaged,'group_validate');self.assertEqual(result['error']['code'],'ASSET_HASH_MISMATCH')

    def test_rotated_and_mirrored_children_keep_full_affine_transforms_after_ungroup(self):
        s,ids=self.fixture(2)
        for key,m in zip(ids,[[0,1,-1,0,50,20],[-1,0,0,1,90,20]]):s,_=self.call(s,'component_update',id=key,matrix=m)
        s,r=self.call(s,'group',ids=ids);g=r['group_id'];s,_=self.call(s,'group_update',id=g,scale=2,pivot=[0,0]);s,_=self.call(s,'ungroup',id=g)
        self.assertEqual(s['nodes'][ids[0]]['matrix'],[0,2,-2,0,100,40]);self.assertEqual(s['nodes'][ids[1]]['matrix'],[-2,0,0,2,180,40])

    def test_browser_storage_failure_retains_new_definition_for_JSON_export(self):
        from scripts.media import capture_slides
        from playwright.sync_api import sync_playwright
        capture_slides.load_dependencies();assets=Path(__file__).resolve().parents[1]/'web'
        with TemporaryDirectory() as tmp,sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            root=Path(tmp);scripts=''.join('<script src="'+(assets/name).as_uri()+'"></script>' for name in ['component-groups.js','component-clipboard.js','group-canvas.js'])
            (root/'page.html').write_text('<!doctype html><div id="canvas" style="height:500px"></div>'+scripts+'<script>window.canvas=PaperFigureClipboard.createCanvas(document.querySelector("#canvas"))</script>',encoding='utf-8')
            page=browser.new_page();page.goto((root/'page.html').as_uri())
            result=page.evaluate('''async svg=>{
              const a=await canvas.add({svg,sourceComponentId:'a'}),b=await canvas.add({svg,sourceComponentId:'b'});
              await canvas.execute('group',{ids:[a.instanceId,b.instanceId]});const g=canvas.getSelectedId();
              await canvas.saveSelected('first');await canvas.execute('group_update',{id:g,scale:2});
              Storage.prototype.setItem=()=>{throw new DOMException('test quota','QuotaExceededError')};let code;
              try{await canvas.saveSelected('second')}catch(e){code=e.code}
              return {code,count:Object.keys(canvas.readCatalogue().definitions).length,names:Object.values(canvas.readCatalogue().definitions).map(d=>d.name)};
            }''',SVG)
            self.assertEqual(result['code'],'PERSISTENCE_FAILED');self.assertEqual(result['count'],2);self.assertIn('second',result['names'])
