"""Independent PDF/operator regressions for rectangle winding and safe viewports."""
from argparse import Namespace
from base64 import b64encode
from copy import deepcopy
import json,math,shutil,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import NameObject,DecodedStreamObject
from playwright.sync_api import sync_playwright

from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components,encode_path
from scripts.component_extraction.component_placement import verify_placement
from scripts.component_extraction.vector_viewport import vector_paint_bounds,expand_vector_viewbox
ET.register_namespace('', 'http://www.w3.org/2000/svg')
from scripts.media import capture_slides
from scripts.visual_evaluation.render_assets import wait_for_assets


def fixture(root,content):
    pdf=root/'input.pdf';writer=PdfWriter();page=writer.add_blank_page(width=240,height=180)
    stream=DecodedStreamObject();stream.set_data(content.encode('ascii'));page[NameObject('/Contents')]=writer._add_object(stream)
    with pdf.open('wb') as out:writer.write(out)
    extracted=root/'extract';ex,_=run_extraction(pdf,1,None,extracted)
    parts=[p for p in ex['primitives'] if p['score_eligible']];key='component-path-bounds-regression'
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':key,'name':'literal PDF operator test','component_type':'Arrow','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]}
    original=deepcopy((ex,review));output=root/'export';output.mkdir();lib=export_components(ex,review,extracted,output,pdf)
    if (ex,review)!=original:raise AssertionError('Export changed the source record or review')
    return pdf,ex,lib['components'][0],output


class VectorViewportMathTests(unittest.TestCase):
    def test_cubic_extrema_are_not_reported_rect_or_control_hull(self):
        p={'raw_drawing':{'items':[['c',[0,0],[0,100],[100,100],[100,0]]]},'stroke':None}
        self.assertEqual(vector_paint_bounds(p,[1,0,0,1,0,0]),[0,0,100,75])

    def test_affine_cubic_bounds_contain_independent_dense_samples(self):
        p={'raw_drawing':{'items':[['c',[2,-3],[170,240],[-90,180],[120,6]]]},'stroke':None}
        for m in [[0,1,-1,0,10,20],[-1,0,0,1,-5,9],[1,.3,.6,2,30,-40],[2,0,0,.25,80,90]]:
            b=vector_paint_bounds(p,m)
            for t in np.linspace(0,1,2001):
                q=[sum(w*v for w,v in zip([(1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3],a)) for a in zip([2,-3],[170,240],[-90,180],[120,6])]
                x,y=m[0]*q[0]+m[2]*q[1]+m[4],m[1]*q[0]+m[3]*q[1]+m[5]
                self.assertTrue(b[0]-1e-9<=x<=b[2]+1e-9 and b[1]-1e-9<=y<=b[3]+1e-9)

    def test_figure_clip_limits_huge_out_of_crop_geometry(self):
        p={'raw_drawing':{'items':[['l',[-1e6,10],[1e6,10]]]},'stroke':None}
        result=expand_vector_viewbox([-.5,-.5,21,21],[p],[1,0,0,1,0,0],[0,0,20,20])
        self.assertEqual(result,[-.5,-.5,21,21])

    def test_negative_nonzero_viewbox_is_only_expanded(self):
        p={'raw_drawing':{'items':[['l',[-20,-30],[5,9]]]},'stroke':None}
        old=[3,-7,10,12];v=expand_vector_viewbox(old,[p],[1,0,0,1,0,0],[-50,-50,100,100])
        self.assertLessEqual(v[0],-20);self.assertLessEqual(v[1],-30);self.assertGreaterEqual(v[0]+v[2],13);self.assertGreaterEqual(v[1]+v[3],9)

    def test_straight_stroke_keeps_existing_sufficient_viewport(self):
        p={'raw_drawing':{'items':[['l',[0,0],[100,0]]],'lineCap':[2,2,2],'lineJoin':0},'stroke':[0,0,0],'stroke_width':12}
        self.assertEqual(expand_vector_viewbox([-18,-18,136,36],[p],[1,0,0,1,0,0],[-100,-100,500,500]),[-18,-18,136,36])

    def test_zero_length_segment_does_not_hide_acute_miter_bounds(self):
        common={'stroke':[0,0,0],'stroke_width':12}
        a={**common,'raw_drawing':{'items':[['l',[95,155],[120,60]],['l',[120,60],[145,155]]],'lineJoin':0}}
        b={**common,'raw_drawing':{'items':[['l',[95,155],[120,60]],['l',[120,60],[120,60]],['l',[120,60],[145,155]]],'lineJoin':0}}
        self.assertEqual(vector_paint_bounds(a,[1,0,0,1,0,0]),vector_paint_bounds(b,[1,0,0,1,0,0]))
        self.assertLess(vector_paint_bounds(b,[1,0,0,1,0,0])[1],42)

    def test_unrelated_closure_and_hairline_semantics_are_not_repaired(self):
        d={'items':[['l',[0,0],[10,0]],['l',[10,0],[0,0]]],'closePath':False}
        self.assertFalse(encode_path(d,[1,0,0,1,0,0]).endswith('Z'))
        p={'raw_drawing':d,'stroke':[0,0,0],'stroke_width':0};self.assertEqual(vector_paint_bounds(p,[1,0,0,1,0,0]),[0,0,10,0])


@unittest.skipUnless(shutil.which('pdftoppm'),'Independent Poppler renderer required')
class VectorViewportPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        capture_slides.load_dependencies();cls.pw=sync_playwright().start();cls.browser=capture_slides.launch_browser(cls.pw)
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
    def reference(self,pdf):
        out=pdf.parent/'reference';subprocess.run([shutil.which('pdftoppm'),'-singlefile','-r','288','-png',str(pdf),str(out)],check=True,capture_output=True)
        return np.asarray(Image.open(out.with_suffix('.png')).convert('RGB'))
    def render(self,entry,folder,image=False):
        blob=(folder/entry['svg']).read_bytes();p=entry['placement'];vb=p['svg_viewBox'];matrix=' '.join(map(str,p['component_to_figure_matrix']))
        verify_placement(p,blob,json.loads((folder/entry['geometry']).read_bytes()))
        if image:body=f'<image x="{vb[0]}" y="{vb[1]}" width="{vb[2]}" height="{vb[3]}" preserveAspectRatio="none" href="data:image/svg+xml;base64,{b64encode(blob).decode()}"/>'
        else:
            node=ET.fromstring(blob)
            for k,v in zip(['x','y','width','height'],vb):node.set(k,str(v))
            node.set('overflow','visible');node.set('preserveAspectRatio','none');body=ET.tostring(node,encoding='unicode')
        html='<style>body{margin:0;background:white}</style><svg xmlns="http://www.w3.org/2000/svg" width="240" height="180" viewBox="0 0 240 180"><g transform="matrix('+matrix+')">'+body+'</g></svg>'
        path=folder/('image.html' if image else 'inline.html');path.write_text(html,encoding='utf-8')
        with self.browser.new_context(viewport={'width':400,'height':300},device_scale_factor=4) as ctx:
            page=ctx.new_page();page.goto(path.as_uri());
            if not image:self.assertEqual(page.locator('svg path[data-primitive-id]').count(),len(entry['placement']['source_primitive_ids']))
            self.assertEqual(wait_for_assets(page,30000,4000000)['status'],'ready');page.screenshot(path=folder/'actual.png',clip={'x':0,'y':0,'width':240,'height':180})
        return np.asarray(Image.open(folder/'actual.png').convert('RGB'))
    def test_literal_arrow_overlap_and_tip_match_independent_pdf(self):
        pdf,ex,entry,out=fixture(self.root,'0 0 0 rg 35 85 125 10 re 150 65 m 195 90 l 150 115 l h f')
        ref=self.reference(pdf)
        # Source get_drawings.rect misses y=115. Preserve its record/mapping,
        # but never use it as the only evidence for the actual SVG viewport.
        self.assertEqual(entry['figure_bbox'],[35,65,195,95]);self.assertEqual(entry['placement']['component_to_figure_matrix'],[1,0,0,1,35,65])
        vb=entry['placement']['svg_viewBox'];self.assertGreaterEqual(vb[1]+vb[3]+65,115.5)
        for image in (False,True):
            actual=self.render(entry,out,image)
            for x,y in [(154,90),(151,110),(185,90)]:
                self.assertEqual(ref[y*4,x*4].tolist(),[0,0,0]);self.assertEqual(actual[y*4,x*4].tolist(),[0,0,0],(image,x,y,vb))
    def test_nonzero_evenodd_both_rectangle_and_polygon_directions(self):
        normal='75 60 m 145 60 l 155 90 l 135 120 l 85 115 l h '
        reverse='85 115 m 135 120 l 155 90 l 145 60 l 75 60 l h '
        for n,(outer,inner,paint) in enumerate((o,i,f) for o in ['40 30 160 120 re ','40 150 160 -120 re '] for i in [normal,reverse] for f in ['f','f*']):
            with self.subTest(n=n):
                root=self.root/str(n);root.mkdir();pdf,ex,entry,out=fixture(root,'0 0 0 rg '+outer+inner+paint);ref=self.reference(pdf);actual=self.render(entry,out,True)
                self.assertEqual(ref[360,200].tolist(),[0,0,0]);self.assertEqual(actual[360,200].tolist(),[0,0,0]);self.assertEqual(actual[360,440].tolist(),ref[360,440].tolist())
    def test_default_miter_paint_fits_native_svg_image(self):
        pdf,ex,entry,out=fixture(self.root,'0 0 0 RG 12 w 0 j 4 M 95 25 m 120 120 l 145 25 l S')
        ref=self.reference(pdf);actual=self.render(entry,out,True)
        self.assertEqual(ref[156,480].tolist(),[0,0,0]);self.assertEqual(actual[156,480].tolist(),[0,0,0])
    def test_stroked_rectangle_dash_direction_matches_pdf_control(self):
        pdf,ex,entry,out=fixture(self.root,'0 0 0 RG 3 w [13 7] 3 d 40 30 160 120 re S')
        ref=self.reference(pdf);actual=self.render(entry,out,True)
        # The literal positive re starts at PDF (40,30), i.e. figure (40,150).
        for x,y in [(42,150),(52,150),(60,150)]:self.assertEqual(actual[y*4,x*4].tolist(),ref[y*4,x*4].tolist())

if __name__=='__main__':unittest.main(verbosity=2)
