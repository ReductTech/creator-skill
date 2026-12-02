"""D04-D06: independent PDF pens, not normalized scalar widths."""
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from base64 import b64encode
import json,math,shutil,subprocess,unittest
from xml.etree import ElementTree as ET
import numpy as np
import pymupdf
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import NameObject,DecodedStreamObject,DictionaryObject,NumberObject,FloatObject,ArrayObject
import test_vector_viewport_fix as previous
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.pdf_path_closure import closure_index
from scripts.component_extraction.pdf_stroke_state import paint_states,device_matrix,stroke_space
from scripts.component_extraction.component_quality_validation import paint_errors,path_agrees,nums
from scripts.visual_evaluation.coordinate_normalizer import compose
from scripts.visual_evaluation.render_assets import wait_for_assets
from scipy.ndimage import binary_erosion


def fixture(root,content,context=None,resources=None):
    root.mkdir(parents=True,exist_ok=True);pdf=root/'input.pdf';writer=PdfWriter();page=writer.add_blank_page(width=240,height=180)
    if resources:page[NameObject('/Resources')]=resources(writer)
    stream=DecodedStreamObject();stream.set_data(content.encode('ascii'));page[NameObject('/Contents')]=writer._add_object(stream)
    with pdf.open('wb') as f:writer.write(f)
    ex,_=run_extraction(pdf,1,None,root/'extract');parts=[p for p in ex['primitives'] if p['score_eligible']];key='component-stroke-regression'
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':key,'name':'literal stroke operators','component_type':'Other','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]}
    before=deepcopy((ex,review));out=root/'export';out.mkdir();lib=export_components(ex,review,root/'extract',out,pdf,stroke_device_matrix=context)
    if before!=(ex,review):raise AssertionError('Modified source identities/review')
    return pdf,ex,lib['components'][0],out

class StrokeStateTests(unittest.TestCase):
    def rows(self,operators):
        return {'operations':[{'operation_id':str(i),'operator':op,'operands':args,'native_ctm':[1,0,0,1,0,0],'form_instance_id':form,**extra} for i,(op,args,form,extra) in enumerate(operators)]}
    def test_pdf_default_miter_is_ten(self):
        states=paint_states(self.rows([('S',[],None,{})]));self.assertEqual(states['0']['miter_limit'],10)
    def test_q_restore_all_pen_parameters(self):
        ops=[('w',[3],None,{}),('M',[2],None,{}),('q',[],None,{}),('w',[9],None,{}),('M',[20],None,{}),('d',[[2,4],3],None,{}),('S',[],None,{}),('Q',[],None,{}),('S',[],None,{})]
        states=paint_states(self.rows(ops));self.assertEqual((states['6']['width'],states['6']['miter_limit'],states['6']['dash']),(9,20,[2,4]));self.assertEqual((states['8']['width'],states['8']['miter_limit'],states['8']['dash']),(3,2,[]))
    def test_form_inheritance_is_per_invocation(self):
        rows=self.rows([('w',[7],None,{}),('Do',[],None,{'form_child_id':'F1'}),('M',[2],'F1',{}),('S',[],'F1',{}),('S',[],None,{}),('w',[11],None,{}),('Do',[],None,{'form_child_id':'F2'}),('S',[],'F2',{})]);s=paint_states(rows)
        self.assertEqual((s['3']['width'],s['3']['miter_limit']),(7,2));self.assertEqual((s['4']['width'],s['4']['miter_limit']),(7,10));self.assertEqual(s['7']['width'],11)
    def test_device_context_rejects_singular_or_nonfinite(self):
        for matrix in [[0]*6,[1,0,0,1,0,float('nan')],[1,2]]:
            with self.subTest(matrix=matrix),self.assertRaises(ValueError):device_matrix(matrix)
    def test_json_job_uses_one_six_coefficient_argument(self):
        from scripts.component_extraction.component_cli import job_arguments,parser
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'job.json';path.write_text(json.dumps({'schema_version':1,'action':'export','parameters':{'primitives':'p.json','review':'r.json','output':'out','component_id':['component-stroke-test'],'stroke_device_matrix':[4,0,0,4,-12,6]}}),encoding='utf-8')
            argv,_=job_arguments(path);args=parser().parse_args(argv);self.assertEqual(args.stroke_device_matrix,[4,0,0,4,-12,6])
    def test_archived_gs_requires_original_pdf(self):
        s=paint_states(self.rows([('gs',['/GS'],None,{}),('S',[],None,{})]))['1'];s['paint_to_page_matrix']=[1,0,0,1,0,0]
        with self.assertRaisesRegex(ValueError,'STROKE_SOURCE_PDF_REQUIRED'):stroke_space({'pdf_stroke_state':s},[1,0,0,1,0,0],[1,0,0,1,0,0])
    def test_nonconformal_dashed_hairline_never_uses_scalar_fallback(self):
        s=paint_states(self.rows([('w',[0],None,{}),('d',[[3,2],0],None,{}),('S',[],None,{})]))['2'];s['paint_to_page_matrix']=[2,0,0,1,0,0]
        with self.assertRaisesRegex(ValueError,'HAIRLINE_DASH_NONCONFORMAL'):stroke_space({'pdf_stroke_state':s},[1,0,0,1,0,0],[1,0,0,1,0,0],[4,0,0,4,0,0])

@unittest.skipUnless(shutil.which('pdftoppm'),'Independent Poppler required')
class StrokeBrowserTests(unittest.TestCase):
    setUpClass=classmethod(previous.VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(previous.VectorViewportPdfTests.tearDownClass.__func__)
    setUp=previous.VectorViewportPdfTests.setUp
    reference=previous.VectorViewportPdfTests.reference
    render=previous.VectorViewportPdfTests.render
    def compare(self,content,name='case',resources=None):
        pdf,ex,entry,out=fixture(self.root/name,content,[4,0,0,4,0,0],resources);a=self.reference(pdf)
        with pymupdf.open(pdf) as doc:
            px=doc[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False);b=np.asarray(Image.frombytes('RGB',(px.width,px.height),px.samples))
        black=binary_erosion((a.max(2)<16)&(b.max(2)<16),iterations=2);white=binary_erosion((a.min(2)>239)&(b.min(2)>239),iterations=2)
        geometry=json.loads((out/entry['geometry']).read_bytes());nodes={n.get('data-primitive-id'):n for n in ET.fromstring((out/entry['svg']).read_bytes()).iter() if n.get('data-primitive-id')}
        records=closure_index(ex,pdf.parent/'extract',pdf)
        for p in ex['primitives']:
            if not p.get('stroke') or p['primitive_id'] not in nodes:continue
            node=nodes[p['primitive_id']];part=next(v for v in geometry['primitives'] if v['primitive_id']==p['primitive_id']);pen=part['stroke_rendering']
            self.assertIsNotNone(pen);self.assertEqual(paint_errors(node,p,pen),[])
            from scripts.component_extraction.pdf_path_closure import attach_closure
            drawing=attach_closure(p['raw_drawing'],p,records);self.assertTrue(path_agrees(node.get('d'),drawing,pen['path_matrix']))
            self.assertTrue(path_agrees(part['component_svg_path'],drawing,geometry['page_to_component_matrix']));self.assertEqual(pen['svg_path'],node.get('d'))
            self.assertTrue(np.allclose(nums(node.get('transform')),pen['transform'],atol=1e-10,rtol=0))
        for image in [False,True]:
            actual=self.render(entry,out,image)
            self.assertEqual(int((black&(actual.min(2)>200)).sum()),0,(name,image,'missing stroke core'))
            self.assertEqual(int((white&(actual.max(2)<32)).sum()),0,(name,image,'extra stroke core'))
        return ex,entry,out
    def test_miter_angles_limits_and_bevel_fallback(self):
        for n,(half,limit) in enumerate([(8,2),(8,10),(8,20),(25,2),(25,4),(25,10),(60,1),(60,2),(60,10)]):
            with self.subTest(half=half,limit=limit):self.compare(f'0 0 0 RG 8 w 0 j {limit} M {120-half} 35 m 120 125 l {120+half} 35 l S',str(n))
    def test_pdf_default_ten_and_explicit_four_are_distinct(self):
        for n,op in enumerate(['','4 M']):self.compare('0 0 0 RG 8 w 0 j '+op+' 105 35 m 120 125 l 135 35 l S',str(n))
    def test_nonuniform_horizontal_vertical_diagonal(self):
        self.compare('q 2 0 0 .5 10 20 cm 0 0 0 RG 12 w 10 40 m 100 40 l 100 180 l S Q')
    def test_rotated_nonuniform_round_pen(self):
        self.compare('q 1.6 .6 -.2 .5 40 20 cm 0 0 0 RG 10 w 1 J 1 j 10 30 m 80 30 l 80 100 l S Q')
    def test_shear_and_square_cap(self):
        self.compare('q 1 .3 .7 1 20 20 cm 0 0 0 RG 10 w 2 J 2 j 10 15 m 80 15 l 80 75 l S Q')
    def test_mirrored_pen_and_cubic(self):
        self.compare('q -1.4 .2 .3 .7 200 30 cm 0 0 0 RG 9 w 1 J 15 20 m 25 140 90 140 110 20 c S Q')
    def test_paint_time_ctm_after_path_construction(self):
        self.compare('0 0 0 RG 10 w 30 60 m 200 60 l 200 140 l 1 0 0 2 0 0 cm S')
    def test_q_restore_and_dashed_nonuniform(self):
        self.compare('0 0 0 RG 3 w q 2 0 0 .7 10 15 cm 9 w [7 4] 3 d 10 20 m 90 20 l 90 140 l S Q 20 150 m 210 150 l S')
    def test_fill_stroke_nonuniform_preserves_winding(self):
        self.compare('q 1.7 .2 .3 .6 20 20 cm .2 .2 .2 rg 0 0 0 RG 7 w 20 20 80 100 re B Q')
    def test_extgstate_pen_parameters(self):
        def resources(writer):
            gs=DictionaryObject({NameObject('/LW'):NumberObject(7),NameObject('/ML'):NumberObject(12),NameObject('/LC'):NumberObject(2),NameObject('/LJ'):NumberObject(0),NameObject('/D'):ArrayObject([ArrayObject([NumberObject(9),NumberObject(3)]),NumberObject(2)])})
            return DictionaryObject({NameObject('/ExtGState'):DictionaryObject({NameObject('/GS'):writer._add_object(gs)})})
        self.compare('0 0 0 RG /GS gs 25 40 m 120 140 l 135 40 l S',resources=resources)
    def test_form_matrix_and_inherited_pen(self):
        def resources(writer):
            f=DecodedStreamObject();f.set_data(b'10 20 m 85 20 l 85 130 l S');f.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Form'),NameObject('/BBox'):ArrayObject([NumberObject(0),NumberObject(0),NumberObject(120),NumberObject(160)]),NameObject('/Matrix'):ArrayObject([FloatObject(1.5),FloatObject(.2),FloatObject(.3),FloatObject(.6),NumberObject(20),NumberObject(20)])})
            return DictionaryObject({NameObject('/XObject'):DictionaryObject({NameObject('/F'):writer._add_object(f)})})
        self.compare('0 0 0 RG 10 w 1 J /F Do 25 160 m 220 160 l S',resources=resources)
    def hairline(self,dpr,zoom,image,ctm='',dash=''):
        scale=dpr*zoom;pdf,ex,e,out=fixture(self.root/f'{dpr}-{zoom}-{int(image)}-{bool(ctm)}-{bool(dash)}',f'0 0 0 RG 0 w {dash} q {ctm} 20 60 m 210 60 l S Q',[scale,0,0,scale,0,0])
        blob=(out/e['svg']).read_bytes();p=e['placement'];vb=p['svg_viewBox'];matrix=' '.join(map(str,p['component_to_figure_matrix']))
        if image:body=f'<image x="{vb[0]}" y="{vb[1]}" width="{vb[2]}" height="{vb[3]}" preserveAspectRatio="none" href="data:image/svg+xml;base64,{b64encode(blob).decode()}"/>'
        else:
            node=ET.fromstring(blob)
            for k,v in zip(['x','y','width','height'],vb):node.set(k,str(v))
            node.set('overflow','visible');node.set('preserveAspectRatio','none');body=ET.tostring(node,encoding='unicode')
        html=f'<style>body{{margin:0;background:white}}</style><svg xmlns="http://www.w3.org/2000/svg" width="{240*zoom}" height="{180*zoom}" viewBox="0 0 240 180"><g transform="matrix({matrix})">{body}</g></svg>'
        path=out/'hairline.html';path.write_text(html,encoding='utf-8')
        with self.browser.new_context(viewport={'width':int(240*zoom+10),'height':int(180*zoom+10)},device_scale_factor=dpr) as ctx:
            page=ctx.new_page();page.goto(path.as_uri());self.assertEqual(wait_for_assets(page,30000,4000000)['status'],'ready');screen=page.locator('svg').first.evaluate('(e)=>{let m=e.getScreenCTM();return [m.a,m.b,m.c,m.d,m.e,m.f].map((x)=>x*devicePixelRatio)}');self.assertTrue(np.allclose(screen,[scale,0,0,scale,0,0]))
            page.screenshot(path=out/'hairline.png',clip={'x':0,'y':0,'width':240*zoom,'height':180*zoom})
        a=np.asarray(Image.open(out/'hairline.png').convert('RGB'));col=a[:,int(100*scale),0];coverage=float(((255-col.astype(float))/255).sum());self.assertGreater(coverage,.85);self.assertLess(coverage,1.15);self.assertLessEqual(int((col<255).sum()),2)
    def test_hairline_device_grid_dpr_zoom_inline_image(self):
        for dpr,zoom in [(1,1),(2,1),(4,1),(2,2),(1,3)]:
            for image in [False,True]:
                with self.subTest(dpr=dpr,zoom=zoom,image=image):self.hairline(dpr,zoom,image)
    def test_hairline_ignores_nonuniform_pdf_pen_scaling(self):
        for image in [False,True]:self.hairline(4,1,image,'1 0 0 .6 0 20 cm')
    def test_hairline_dash_conformal_keeps_visible_dashes(self):
        # x=100 pt is inside an on segment for [9 3], starting at x=20.
        for image in [False,True]:self.hairline(4,1,image,'','[9 3] 0 d')

if __name__=='__main__':unittest.main(verbosity=2)
