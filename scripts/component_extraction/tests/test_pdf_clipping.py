"""D07/D08: clipping dependencies checked against two PDF engines and Chrome."""
from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
from base64 import b64encode
from scripts.component_extraction.component_placement import verify_placement
from scripts.visual_evaluation.render_assets import wait_for_assets
from copy import deepcopy
from hashlib import sha256
from xml.etree import ElementTree as ET
import json,subprocess,shutil,unittest
import numpy as np
import pymupdf
from PIL import Image
from scipy.ndimage import maximum_filter,minimum_filter,binary_erosion
import test_vector_viewport_fix as previous
from test_pdf_font_mapping import control_font
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.pdf_clipping import clipping_index,ClippingError,_scene,_shape,matrix
SVG='http://www.w3.org/2000/svg'

def make_pdf(root,body,alpha=False):
    root.mkdir(parents=True,exist_ok=True);pdf=root/'input.pdf';buffer=BytesIO();im=Image.new('RGBA' if alpha else 'RGB',(16,16),(220,30,20,150) if alpha else (220,30,20));im.paste((20,60,210,150) if alpha else (20,60,210),(8,0,16,16));im.save(buffer,format='PNG')
    with pymupdf.open() as doc:
        p=doc.new_page(width=240,height=180);p.insert_font(fontname='ClipFace',fontbuffer=control_font());p.insert_image(pymupdf.Rect(0,0,10,10),stream=buffer.getvalue());name=p.get_images()[0][7];body=body.replace('/Im','/'+name)
        x=doc.get_new_xref();doc.update_object(x,'<<>>');doc.update_stream(x,body.encode('ascii'));p.set_contents(x);doc.save(pdf)
    return pdf

def fixture(root,body,alpha=False):
    pdf=make_pdf(root,body,alpha);ex,_=run_extraction(pdf,1,None,root/'extract');parts=[p for p in ex['primitives'] if p['score_eligible']];key='component-clipping-regression'
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':key,'name':'literal clipping fixture','component_type':'Other','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]};before=deepcopy((ex,review));out=root/'export';out.mkdir();lib=export_components(ex,review,root/'extract',out,pdf,stroke_device_matrix=[4,0,0,4,0,0]);assert before==(ex,review),'Export changed IDs, geometry or review';return pdf,ex,lib['components'][0],out

class ClippingContractTests(unittest.TestCase):
    def test_nonvector_clip_dependency_is_refused(self):
        root=ET.fromstring('<svg><clipPath id="x"><image href="data:image/png;base64,xx"/></clipPath></svg>');defs,_,_=_scene(root)
        with self.assertRaisesRegex(ClippingError,'NONVECTOR'):_shape(defs,'x',[1,0,0,1,0,0],'path')
    def test_evenodd_is_inherited_and_world_transform_preserved(self):
        root=ET.fromstring('<svg><defs><clipPath id="x" clip-rule="evenodd"><path d="M0 0H10V10Z" transform="matrix(2,0,0,1,5,6)"/></clipPath></defs></svg>');defs,_,_=_scene(root);s=_shape(defs,'x',[1,0,0,1,10,20],'path');self.assertEqual(s['paths'][0]['clip_rule'],'evenodd');self.assertEqual(s['paths'][0]['transform'],[2,0,0,1,15,26])
    def test_invalid_transform_is_not_guessed(self):
        with self.assertRaises(ClippingError):matrix('scale(2)')
    def test_source_hash_mismatch_is_refused(self):
        with TemporaryDirectory() as t:
            f=Path(t)/'a.pdf';f.write_bytes(b'not PDF')
            with self.assertRaisesRegex(ClippingError,'SOURCE_HASH'):clipping_index({'source':{'file':str(f),'sha256':'wrong'}})
    def test_missing_original_for_archived_clip_fails_closed(self):
        with TemporaryDirectory() as t:
            f=Path(t);(f/'pdf_operations.json').write_text(json.dumps({'operations':[{'operator':'W'}]}),encoding='utf-8')
            with self.assertRaisesRegex(ClippingError,'SOURCE_PDF_REQUIRED'):clipping_index({'source':{'file':str(f/'missing.pdf')},'artifacts':{}},source_root=f)

@unittest.skipUnless(shutil.which('pdftoppm'),'Poppler required')
class ClippingBrowserTests(unittest.TestCase):
    setUpClass=classmethod(previous.VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(previous.VectorViewportPdfTests.tearDownClass.__func__)
    setUp=previous.VectorViewportPdfTests.setUp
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
            if not image:self.assertEqual(page.locator('svg [data-primitive-id]').count(),len(entry['placement']['source_primitive_ids']))
            self.assertEqual(wait_for_assets(page,30000,4000000)['status'],'ready');page.screenshot(path=folder/'actual.png',clip={'x':0,'y':0,'width':240,'height':180})
        return np.asarray(Image.open(folder/'actual.png').convert('RGB'))
    reference=previous.VectorViewportPdfTests.reference
    def compare(self,body,name='case',alpha=False,editable=False):
        pdf,ex,e,out=fixture(self.root/name,body,alpha);a=self.reference(pdf)
        with pymupdf.open(pdf) as doc:
            p=doc[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False);b=np.asarray(Image.frombytes('RGB',(p.width,p.height),p.samples))
        stable=(maximum_filter(a,size=(5,5,1)).astype(int)-minimum_filter(a,size=(5,5,1)).astype(int)).max(2)<8
        stable &= (maximum_filter(b,size=(5,5,1)).astype(int)-minimum_filter(b,size=(5,5,1)).astype(int)).max(2)<8
        stable &= np.abs(a.astype(int)-b.astype(int)).max(2)<8
        root=ET.fromstring((out/e['svg']).read_bytes());self.assertEqual(len([n for n in root.iter() if n.get('data-primitive-id')]),len(e['placement']['source_primitive_ids']))
        self.assertIn('clipping',e);self.assertEqual(e['clipping']['status'],'verified_original_pdf_scope');self.assertEqual(len(list(root.iter('{'+SVG+'}image'))),sum(p['element_type']=='image' for p in ex['primitives'] if p['score_eligible']))
        if editable:self.assertTrue(list(root.iter('{'+SVG+'}text')));self.assertTrue(e['font_bindings'])
        for image in [False,True]:
            actual=self.render(e,out,image)
            # Low-resolution source images intentionally retain the existing
            # PDF-vs-browser interpolation difference (outside D07/D08). Check
            # actual clipping coverage independently, without changing RGB scores.
            white=binary_erosion((a.min(2)>250)&(b.min(2)>250),iterations=2)
            ink=binary_erosion((a.min(2)<240)&(b.min(2)<240),iterations=2)
            self.assertEqual(int((white&(actual.min(2)<235)).sum()),0,(name,image,'hidden content leaked'))
            self.assertEqual(int((ink&(actual.min(2)>250)).sum()),0,(name,image,'visible content lost'))
            if not list(root.iter('{'+SVG+'}image')):
                bad=(np.abs(actual.astype(int)-a.astype(int)).max(2)>20)&stable;self.assertEqual(int(bad.sum()),0,(name,image,'text/vector core changed'))
        return ex,e,out
    def test_image_rectangle_nonrectangular_evenodd_and_nested(self):
        for i,path in enumerate(['60 60 110 60 re W n','40 35 m 200 35 l 125 150 l h W n','35 30 175 120 re 85 65 70 50 re W* n','40 30 170 120 re W n 50 35 m 205 60 l 90 150 l h W n']):self.compare('q '+path+' q 190 0 0 110 25 35 cm /Im Do Q Q',str(i))
    def test_rotated_image_and_transformed_clip(self):
        self.compare('q 1 .2 .4 .8 10 15 cm 20 30 125 100 re W n q 125 35 -25 90 70 20 cm /Im Do Q Q')
    def test_image_clip_q_restore_and_repeated_source(self):
        self.compare('q 30 30 65 90 re W n q 190 0 0 110 25 35 cm /Im Do Q Q q 150 30 65 90 re W n q 190 0 0 110 25 35 cm /Im Do Q Q .1 .7 .2 rg 10 10 25 20 re f')
    def test_clipped_smask_image_retains_alpha(self):
        self.compare('q 60 60 110 60 re W n q 190 0 0 110 25 35 cm /Im Do Q Q',alpha=True)
    def test_ordinary_clipped_text_remains_editable(self):
        self.compare('q 45 75 55 35 re W n .2 .3 .8 rg BT /ClipFace 60 Tf 1 0 0 1 35 85 Tm <00020001> Tj ET Q',editable=True)
    def test_glyph_clip_only_preserves_outline_and_font_asset(self):
        ex,e,out=self.compare('q BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q')
        self.assertTrue(any('pdf_fonts/' in a for a in e['assets']));self.assertTrue(any(d['source_glyph_uses'] for d in e['clipping']['definitions'].values()))
    def test_glyph_clip_then_image(self):
        self.compare('q BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET q 190 0 0 110 25 35 cm /Im Do Q Q')
    def test_glyph_clip_union_same_et(self):
        self.compare('q BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <0002> Tj 1 0 0 1 85 85 Tm <0001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q')
    def test_glyph_clip_nested_et_and_state_restore(self):
        self.compare('q 20 60 100 60 re W n BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET BT /ClipFace 60 Tf 7 Tr 1 0 0 1 38 85 Tm <00020001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q .1 .7 .2 rg 10 10 25 20 re f')
    def test_fill_and_clip_retains_painted_text(self):
        self.compare('q BT /ClipFace 60 Tf 4 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET .2 .3 .8 rg 50 75 100 80 re f Q',editable=True)
    def test_repeated_export_is_byte_deterministic(self):
        pdf,ex,e,out=fixture(self.root/'repeat','q BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q')
        review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives'] if p['score_eligible']},'components':e['component_hierarchy']}
        second=self.root/'second';second.mkdir();b=export_components(ex,review,pdf.parent/'extract',second,pdf,stroke_device_matrix=[4,0,0,4,0,0])
        self.assertEqual((out/e['svg']).read_bytes(),(second/b['components'][0]['svg']).read_bytes())
        from scripts.component_extraction.pdf_clipping import audit_clips
        root=ET.fromstring((out/e['svg']).read_bytes());p=next(p for p in ex['primitives'] if p['score_eligible']);node=next(n for n in root.iter() if n.get('data-primitive-id')==p['primitive_id']);index=clipping_index(ex,pdf,pdf.parent/'extract');parents={n:g for g in root.iter() for n in g};geometry=json.loads((out/e['geometry']).read_bytes())
        self.assertEqual(audit_clips(root,node,p,index,geometry['page_to_component_matrix'],e['component_id'],parents),[])
        next(n for n in root.iter() if n.get('clip-path') and 'pdfclip' in n.get('clip-path')).attrib.pop('clip-path')
        self.assertTrue(audit_clips(root,node,p,index,geometry['page_to_component_matrix'],e['component_id'],parents))
    def test_missing_native_glyph_outline_cannot_silently_drop_text_clip(self):
        pdf,ex,e,out=fixture(self.root/'glyph-proof','q BT /ClipFace 60 Tf 7 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q')
        from unittest.mock import patch
        from scripts.component_extraction import pdf_clipping
        original=pdf_clipping._scene
        def missing(root):
            defs,events,masks=original(root);return defs,events,set()
        with patch.object(pdf_clipping,'_scene',side_effect=missing),self.assertRaisesRegex(ClippingError,'TEXT_OUTLINE_UNVERIFIED'):
            clipping_index(ex,pdf,pdf.parent/'extract')
    def test_stroked_text_clipping_is_explicitly_unsupported(self):
        root=self.root/'unsupported'
        with self.assertRaisesRegex(ClippingError,'STROKED_TEXT'):fixture(root,'q 45 75 55 35 re W n BT /ClipFace 60 Tf 5 Tr 1 0 0 1 35 85 Tm <00020001> Tj ET .2 .3 .8 rg 0 0 240 180 re f Q')

if __name__=='__main__':unittest.main(verbosity=2)
