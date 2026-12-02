from copy import deepcopy
from io import StringIO
from contextlib import redirect_stdout
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from scripts.component_extraction.component_placement import (
    make_placement,verify_placement,inverse,build_assembly_plan,validate_coverage)
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_catalogue import build_catalogue
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_cli import main


def fixture(back=None,vb=(-.5,-.5,37,5.16000366211)):
    back=back or [1,0,0,1,137.02099609375,82.80599975585938]
    source={'page':2,'sha256':'fixture-pdf','figure_id':'fixture-figure'}
    geometry={'unit':'pt','figure_bbox':[137.02099609375,82.80599975585938,173.02099609375,86.96600341796875],
        'component_bbox':[0,0,36,4.16000366211],
        'figure_to_component_matrix':inverse(back),'page_to_figure_matrix':[1,0,0,1,-30,-40],
        'primitives':[{'primitive_id':'p','paint_order':7,'owner_component_id':'component-fixture'}]}
    svg=('<svg xmlns="http://www.w3.org/2000/svg" data-component-id="component-fixture" viewBox="'+
         ' '.join(map(str,vb))+'"><path data-primitive-id="p" d="M0 0H36V4H0Z"/></svg>').encode()
    return source,geometry,svg


class PlacementTests(unittest.TestCase):
    def make(self,back=None,vb=(-.5,-.5,37,5.16000366211)):
        source,geo,svg=fixture(back,vb)
        return make_placement('component-fixture',geo,svg,source,[0,0,400,300],['p']),geo,svg

    def test_actual_negative_viewbox_matches_reported_arrow_viewport(self):
        p,geo,svg=self.make();v=p['axis_aligned_viewport']
        self.assertEqual(v['x'],136.52099609375);self.assertEqual(v['y'],82.30599975585938)
        self.assertEqual(v['width'],37);self.assertEqual(v['height'],5.16000366211)
        self.assertTrue(verify_placement(p,svg,geo))

    def test_distinct_padding_and_nonzero_viewbox_origins_are_read_from_svg(self):
        for vb in [(-.5,-.5,37,6),(-2.25,-2.25,40.5,9.5),(3,-7,31,29),(-9,11,45,52)]:
            with self.subTest(vb=vb):
                p,_,_=self.make(vb=vb);v=p['axis_aligned_viewport']
                self.assertEqual(v,dict(x=137.02099609375+vb[0],y=82.80599975585938+vb[1],width=vb[2],height=vb[3]))

    def test_rotation_mirror_shear_and_scale_keep_full_affine_mapping(self):
        for back in [[0,1,-1,0,100,50],[-1,0,0,1,50,20],[1,.2,.3,1,10,-10],[2,0,0,3,20,30]]:
            with self.subTest(back=back):
                p,geo,svg=self.make(back);self.assertTrue(verify_placement(p,svg,geo))
                for a,b in zip(p['component_to_figure_matrix'],back):self.assertAlmostEqual(a,b)
                self.assertEqual(p['matrix_required'],bool(back[1] or back[2] or back[0]<0 or back[3]<0))

    def test_singular_and_nonfinite_matrices_are_explicit_errors(self):
        for m in [[0,0,0,0,0,0],[1,0,0,1,float('nan'),0],[1,0,float('inf'),1,0,0]]:
            with self.subTest(matrix=m),self.assertRaises(ValueError):inverse(m)

    def test_unit_and_invalid_viewbox_are_not_guessed(self):
        source,geo,svg=fixture();geo['unit']='px'
        with self.assertRaisesRegex(ValueError,'pt'):make_placement('component-fixture',geo,svg,source,[0,0,400,300],['p'])
        with self.assertRaises(ValueError):self.make(vb=(0,0,0,10))

    def test_changed_svg_geometry_matrix_and_viewport_fail_verification(self):
        p,geo,svg=self.make()
        with self.assertRaisesRegex(ValueError,'SVG'):verify_placement(p,svg.replace(b'H36',b'H35'),geo)
        changed=deepcopy(p);changed['axis_aligned_viewport']['width']+=1
        with self.assertRaisesRegex(ValueError,'viewport'):verify_placement(changed,svg,geo)
        changed=deepcopy(p);changed['figure_to_component_matrix'][4]+=1;changed['component_to_figure_matrix']=inverse(changed['figure_to_component_matrix'])
        a,b,c,d,e,f=changed['component_to_figure_matrix'];x,y,w,h=changed['svg_viewBox']
        changed['axis_aligned_viewport']={'x':a*x+e,'y':d*y+f,'width':a*w,'height':d*h}
        with self.assertRaisesRegex(ValueError,'geometry'):verify_placement(changed,svg,geo)

    def test_duplicate_and_missing_coverage_are_rejected(self):
        plan={'expected_primitive_ids':['a','b','c']}
        result=validate_coverage(plan,['b','c']);self.assertEqual(result['missing_primitive_ids'],['a'])
        result=validate_coverage(plan,['a','b','b','c']);self.assertEqual(result['duplicate_primitive_ids'],['b'])

    def exported(self,root,parent_direct=True,interleaved=False,crop=(10,20,170,130),epsilon=0,page_number=1):
        pdf=root/'source.pdf'
        with pymupdf.open() as doc:
            if page_number==2:doc.new_page(width=200,height=160)
            page=doc.new_page(width=200,height=160)
            for n,x in enumerate([25,70,115]):page.draw_rect((x,40,x+20+(epsilon if n else 0),60),color=None,fill=(.2,.4,.6))
            doc.save(pdf)
        ex,_=run_extraction(pdf,page_number,crop,root/'extract')
        ps=[p for p in ex['primitives'] if p['score_eligible']]
        self.assertEqual(len(ps),3)
        ids=[p['primitive_id'] for p in ps];rid='component-placement-root'
        comps=[{'component_id':rid,'name':'parent','component_type':'Diagram Group','status':'confirmed','parent_id':None,
            'primitive_ids':[ids[0]] if parent_direct else []}]
        sets=[ids[1:]] if parent_direct else [[ids[0],ids[2]],[ids[1]]] if interleaved else [[i] for i in ids]
        for n,members in enumerate(sets):comps.append({'component_id':'component-placement-child-'+str(n),'name':'child',
            'component_type':'Other','status':'confirmed','parent_id':rid,'primitive_ids':members})
        review={'schema_version':1,'figure_id':ex['source']['figure_id'],'components':comps,
            'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives']}}
        output=root/'library';output.mkdir();lib=export_components(ex,review,root/'extract',output)
        exported={entry['component_id']:entry for entry in lib['components']}
        for c in comps:c['component_bbox']=exported[c['component_id']]['figure_bbox']
        return ex,review,lib,output

    def test_nonzero_crop_and_parent_direct_members_are_preserved(self):
        with TemporaryDirectory() as tmp:
            ex,rv,lib,folder=self.exported(Path(tmp))
            plan=json.loads((folder/'assembly-plan.json').read_text('utf-8'))
            parent=lib['components'][0]['placement']
            self.assertEqual(parent['canvas']['page_to_figure_matrix'],[1,0,0,1,-10,-20])
            self.assertEqual(len(parent['direct_primitive_ids']),1)
            self.assertEqual(len(plan['paint_layers']),3)
            self.assertEqual(plan['member_coverage']['status'],'verified_exact_once')
            leaves=[pid for c in lib['components'][1:] for pid in c['placement']['source_primitive_ids']]
            self.assertTrue(validate_coverage(plan,leaves)['missing_primitive_ids'])
            both=parent['source_primitive_ids']+leaves
            self.assertTrue(validate_coverage(plan,both)['duplicate_primitive_ids'])

    def test_interleaved_component_cannot_be_replaced_by_one_z_index(self):
        with TemporaryDirectory() as tmp:
            _,_,_,folder=self.exported(Path(tmp),parent_direct=False,interleaved=True)
            plan=json.loads((folder/'assembly-plan.json').read_text('utf-8'))
            self.assertEqual(plan['atomic_component_assembly']['status'],'unsafe_interleaved_or_missing_order')
            self.assertEqual([v['owner_component_id'] for v in plan['paint_layers']],
                ['component-placement-child-0','component-placement-child-1','component-placement-child-0'])

    def test_reused_material_instances_keep_their_own_svg_and_placement(self):
        with TemporaryDirectory() as tmp:
            ex,rv,lib,_=self.exported(Path(tmp),parent_direct=False)
            index=build_catalogue(ex,rv,lib,'component-placement-root')
            self.assertEqual(index['counts']['library_entries'],1)
            self.assertEqual(index['counts']['original_leaf_instances'],3)
            self.assertEqual(len({i['placement']['axis_aligned_viewport']['x'] for i in index['instances']}),3)
            self.assertEqual(len({i['placement']['verification']['svg_sha256'] for i in index['instances']}),3)
            for i in index['instances']:
                self.assertEqual(i['placement']['asset_id'],i['entry_id'])
                self.assertEqual(i['placement']['source_instance_id'],i['instance_id'])
                self.assertEqual(i['placement']['svg'],i['original_svg'])

    def test_tolerance_equivalent_geometry_never_uses_representative_dimensions(self):
        with TemporaryDirectory() as tmp:
            ex,rv,lib,_=self.exported(Path(tmp),parent_direct=False,epsilon=1/16384)
            index=build_catalogue(ex,rv,lib,'component-placement-root')
            self.assertEqual(index['counts']['library_entries'],1)
            widths={i['placement']['axis_aligned_viewport']['width'] for i in index['instances']}
            self.assertGreater(len(widths),1)
            self.assertEqual(len({i['placement']['svg'] for i in index['instances']}),3)

    def test_second_pdf_page_and_different_crop_keep_explicit_frame(self):
        with TemporaryDirectory() as tmp:
            _,_,lib,_=self.exported(Path(tmp),crop=(5,10,175,135),page_number=2)
            for entry in lib['components']:
                self.assertEqual(entry['placement']['canvas']['source_pdf_page'],2)
                self.assertEqual(entry['placement']['canvas']['page_to_figure_matrix'],[1,0,0,1,-5,-10])

    def test_json_job_generates_reference_example_without_inferred_members(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);_,_,lib,folder=self.exported(root)
            job=root/'job.json';job.write_text(json.dumps({'schema_version':1,'action':'placement-example',
                'parameters':{'library':'library/library.json','output':'example'},'result_file':'receipt.json'}),encoding='utf-8')
            with redirect_stdout(StringIO()):code=main(['run','--job',str(job)])
            self.assertEqual(code,0);self.assertTrue((root/'example/assembly.html').is_file())
            coverage=json.loads((root/'example/member-coverage.json').read_text('utf-8'))
            self.assertEqual(coverage['status'],'verified_exact_once')

    def test_wrong_direct_ownership_cannot_pass_placement_check(self):
        p,geo,svg=self.make();p['direct_primitive_ids']=[]
        with self.assertRaisesRegex(ValueError,'ownership'):verify_placement(p,svg,geo)

    def test_real_pdf_nonpainting_gap_keeps_coverage_without_invented_order(self):
        from scripts.component_extraction.tests.test_pdf_layout_whitespace import ordinary_pdf,export_all
        from scripts.component_extraction.examples.assemble_placement import write_example
        from scripts.media import capture_slides
        from playwright.sync_api import sync_playwright
        capture_slides.load_dependencies()
        with TemporaryDirectory() as tmp,sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            root=Path(tmp);ordinary_pdf(root/'source.pdf')
            ex,_=run_extraction(root/'source.pdf',1,None,root/'extract');export_all(ex,root)
            folder=root/'export';plan=json.loads((folder/'assembly-plan.json').read_text('utf-8'))
            gaps=[p['primitive_id'] for p in ex['primitives'] if p['element_type']=='span' and p['text_content']==' ']
            self.assertEqual(len(gaps),1);self.assertEqual(plan['nonpainting_primitive_ids'],gaps)
            self.assertEqual(plan['atomic_component_assembly']['missing_paint_order_ids'],[])
            marker=next(row for row in plan['paint_layers'] if row['primitive_ids']==gaps)
            self.assertIsNone(marker['paint_order']);self.assertEqual(marker['paint_role'],'nonpainting_layout_metadata')
            write_example(plan,folder,root/'example');page=browser.new_page()
            page.goto((root/'example/assembly.html').as_uri());page.wait_for_function('placementAssembly.status!=="loading"')
            self.assertEqual(page.evaluate('placementAssembly.status'),'verified')
            self.assertEqual(page.evaluate('placementAssembly.member_coverage.actual_count'),3)
            self.assertEqual(page.locator('#figure text').count(),2);page.close()
            entry=json.loads((folder/'library.json').read_text('utf-8'))['components'][0]
            placement=entry['placement'];geo=json.loads((folder/entry['geometry']).read_text('utf-8'))
            svg=(folder/entry['svg']).read_bytes();changed=deepcopy(placement)
            changed['nonpainting_primitive_ids'].append(next(p['primitive_id'] for p in ex['primitives'] if p['text_content']=='A' and p['element_type']=='span'))
            with self.assertRaisesRegex(ValueError,'nonpainting'):verify_placement(changed,svg,geo)
            missing=deepcopy(ex)
            visible=next(p for p in missing['primitives'] if p['element_type']=='span' and p['text_content']=='A')
            visible['paint_order']=None
            unsafe=build_assembly_plan(missing,[entry])
            self.assertIn(visible['primitive_id'],unsafe['atomic_component_assembly']['missing_paint_order_ids'])

    def test_reference_preserves_standalone_overflow_and_explicit_clipping(self):
        from scripts.component_extraction.examples.assemble_placement import write_example
        from scripts.media import capture_slides
        from playwright.sync_api import sync_playwright
        from PIL import Image
        from io import BytesIO
        capture_slides.load_dependencies()
        with TemporaryDirectory() as tmp,sync_playwright() as pw,capture_slides.launch_browser(pw) as browser:
            for policy in (None,'hidden'):
                with self.subTest(policy=policy):
                    root=Path(tmp)/('default' if policy is None else policy);root.mkdir()
                    source,geo,svg=fixture([1,0,0,1,20,20],(5,1,1,1))
                    geo['figure_bbox']=[20,20,56,24];geo['component_bbox']=[0,0,36,4]
                    if policy:svg=svg.replace(b'<svg ',b'<svg overflow="hidden" ',1)
                    placement=make_placement('component-fixture',geo,svg,source,[0,0,80,60],['p'])
                    (root/'component.svg').write_bytes(svg);(root/'geometry.json').write_text(json.dumps(geo),encoding='utf-8')
                    ex={'source':source,'figure':{'normalization':{'reference_bbox_pt':[0,0,80,60]}},
                        'primitives':[{'primitive_id':'p','paint_order':7,'score_eligible':True}]}
                    plan=build_assembly_plan(ex,[{'component_id':'component-fixture','svg':'component.svg','geometry':'geometry.json',
                        'placement':placement,'component_hierarchy':[{'component_id':'component-fixture','parent_id':None}]}])
                    write_example(plan,root,root/'example');page=browser.new_page()
                    page.goto((root/'example/assembly.html').as_uri());page.wait_for_function('placementAssembly.status!=="loading"')
                    self.assertEqual(page.evaluate('placementAssembly.status'),'verified')
                    image=Image.open(BytesIO(page.screenshot())).convert('RGB')
                    self.assertEqual(image.getpixel((40,29)),(0,0,0) if policy is None else (255,255,255))
                    page.close()
