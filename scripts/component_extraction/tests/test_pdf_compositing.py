"""D09-D12 source-state, resource-audit and independent-browser regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from xml.etree import ElementTree as ET
import json,shutil,unittest
import numpy as np
import pymupdf
from pypdf import PdfWriter
from pypdf.generic import NameObject as N,DictionaryObject as D,ArrayObject as A,FloatObject as F,NumberObject as V,BooleanObject as Bool,DecodedStreamObject as Stream
from scipy.ndimage import maximum_filter,minimum_filter
import test_pdf_clipping as clipping
import test_vector_viewport_fix as viewport
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_quality_validation import audit_component
from scripts.component_extraction.pdf_compositing import flag,blend,BLENDS,CompositingError
from scripts.visual_evaluation.pdf_extractor import serial

def source_pdf(root,kind,**options):
    root.mkdir(parents=True,exist_ok=True);w=PdfWriter();page=w.add_blank_page(width=240,height=180)
    def stream(body,attrs=None):
        s=Stream();s.set_data(body.encode('ascii') if isinstance(body,str) else body)
        if attrs:s.update({N(k):v for k,v in attrs.items()})
        return w._add_object(s)
    res=D();ext=D();xobjects=D();res[N('/ExtGState')]=ext;res[N('/XObject')]=xobjects;page[N('/Resources')]=res
    bg='.2 .7 .3 rg 15 15 210 150 re f '
    if kind=='blend':
        ext[N('/GS')]=D({N('/BM'):N('/'+options.get('mode','Multiply')),N('/ca'):F(.5)})
        body=bg+'q /GS gs .9 .3 .1 rg 40 40 110 90 re f .1 .8 .4 rg 90 70 110 90 re f Q'
    elif kind=='group':
        info=D({N('/S'):N('/Transparency'),N('/CS'):N('/DeviceRGB'),N('/I'):Bool(options.get('isolated',True)),N('/K'):Bool(options.get('knockout',False))})
        inside=D({N('/ExtGState'):D({N('/Inner'):D({N('/ca'):F(options.get('child_alpha',.5)),N('/BM'):N('/'+options.get('mode','Normal'))})})})
        form=stream('/Inner gs .1 .3 .8 rg 0 0 95 90 re f .8 .2 .1 rg 45 0 95 90 re f',{'/Type':N('/XObject'),'/Subtype':N('/Form'),'/BBox':A([V(v) for v in [0,0,140,100]]),'/Resources':inside,'/Group':info})
        xobjects[N('/Form')]=form;ext[N('/GS')]=D({N('/ca'):F(.5)})
        body=bg+'q /GS gs 1 0 0 1 45 40 cm /Form Do Q'
    elif kind=='mask':
        mode=options.get('mode','Alpha');lum=mode=='Luminosity';rgb=options.get('rgb',False)
        group=D({N('/S'):N('/Transparency'),N('/CS'):N('/DeviceRGB' if not lum or rgb else '/DeviceGray'),N('/I'):Bool(True),N('/K'):Bool(False)})
        inside=D({N('/ExtGState'):D({N('/Fade'):D({N('/ca'):F(.2)})})})
        if lum:
            content='.25 g 0 0 60 100 re f .75 g 60 0 60 100 re f'
            if options.get('colored'):content='1 0 0 rg 0 0 120 100 re f'
        else:content=('0' if options.get('black') else '1')+' g 0 0 60 100 re f /Fade gs 60 0 60 100 re f'
        form=stream(content,{'/Type':N('/XObject'),'/Subtype':N('/Form'),'/BBox':A([V(v) for v in [0,0,120,100]]),'/Resources':inside,'/Group':group})
        sm=D({N('/S'):N('/'+mode),N('/G'):form,N('/BC'):A([F(.25)]*(3 if rgb or not lum else 1))})
        if options.get('transfer'):sm[N('/TR')]=D({N('/FunctionType'):V(2),N('/Domain'):A([V(0),V(1)]),N('/C0'):A([V(0)]),N('/C1'):A([V(1)]),N('/N'):V(2)})
        ext[N('/GS')]=D({N('/SMask'):sm});ext[N('/Clear')]=D({N('/SMask'):N('/None')})
        body=bg+'q '+options.get('matrix','1 0 0 1 55 40')+' cm /GS gs .1 .3 .8 rg 0 0 95 90 re f .8 .2 .1 rg 45 0 75 90 re f Q'
        if options.get('reuse'):body+=' q 1 0 0 1 55 40 cm /GS gs .9 .2 .1 rg 0 20 120 50 re f /Clear gs .1 .7 .2 rg -30 -20 20 20 re f Q'
        if options.get('image_smask'):
            alpha=stream(bytes([128]*4),{'/Type':N('/XObject'),'/Subtype':N('/Image'),'/Width':V(2),'/Height':V(2),'/ColorSpace':N('/DeviceGray'),'/BitsPerComponent':V(8)})
            image=stream(bytes([210,40,20]*4),{'/Type':N('/XObject'),'/Subtype':N('/Image'),'/Width':V(2),'/Height':V(2),'/ColorSpace':N('/DeviceRGB'),'/BitsPerComponent':V(8),'/SMask':alpha})
            xobjects[N('/Im')]=image;body=bg+'q 1 0 0 1 55 40 cm /GS gs 120 0 0 100 0 0 cm /Im Do Q'
    elif kind=='stencil':
        decode=options.get('decode',[0,1]);xref=stream(bytes([15]*16),{'/Type':N('/XObject'),'/Subtype':N('/Image'),'/Width':V(8),'/Height':V(16),'/BitsPerComponent':V(1),'/ImageMask':Bool(True),'/Decode':A([V(v) for v in decode])})
        xobjects[N('/Im')]=xref;ext[N('/GS')]=D({N('/ca'):F(options.get('alpha',1))})
        body=bg+'q /GS gs .8 .1 .2 rg '+options.get('matrix','190 0 0 110 25 35')+' cm /Im Do Q'
        if options.get('repeat'):body+=' q .1 .2 .9 rg -90 0 0 80 210 45 cm /Im Do Q'
    else:raise ValueError(kind)
    page[N('/Contents')]=stream(body);pdf=root/'input.pdf';w.write(pdf);return pdf

def fixture(root,kind,**opts):
    pdf=source_pdf(root,kind,**opts);ex,_=run_extraction(pdf,1,None,root/'extract')
    parts=[p for p in ex['primitives'] if p['score_eligible']];key='component-compositing-regression'
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':key,'name':'literal source-state test','component_type':'Other','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]}
    original=deepcopy((ex,review));out=root/'export';out.mkdir();lib=export_components(ex,review,root/'extract',out,pdf,stroke_device_matrix=[4,0,0,4,0,0])
    assert (ex,review)==original,'Export changed original primitives or review'
    return pdf,ex,review,lib['components'][0],out

class CompositingContractTests(unittest.TestCase):
    def test_pdf_false_boolean_is_not_python_object_truthiness(self):self.assertFalse(flag(Bool(False)));self.assertTrue(flag(Bool(True)))
    def test_standard_blends_and_array_fallback(self):
        self.assertEqual(blend(['/Unknown','/Multiply']),'multiply');self.assertEqual(blend('/Compatible'),'normal')
        for mode,css in BLENDS.items():self.assertEqual(blend('/'+mode),css)
    def test_unknown_blend_is_refused(self):
        with self.assertRaisesRegex(CompositingError,'BLEND_UNSUPPORTED'):blend('/NotABlendMode')
    def test_knockout_safety_rejection_is_preserved(self):
        with TemporaryDirectory() as t,self.assertRaisesRegex(CompositingError,'KNOCKOUT_UNSUPPORTED'):fixture(Path(t),'group',knockout=True)
    def test_nonisolated_internal_blend_is_explicitly_refused(self):
        with TemporaryDirectory() as t,self.assertRaisesRegex(CompositingError,'NONISOLATED'):fixture(Path(t),'group',isolated=False,mode='Multiply')
    def test_nonidentity_mask_transfer_is_refused(self):
        with TemporaryDirectory() as t,self.assertRaisesRegex(CompositingError,'TRANSFER_FUNCTION'):fixture(Path(t),'mask',transfer=True)
    def test_colored_luminosity_is_not_claimed_verified(self):
        with TemporaryDirectory() as t,self.assertRaisesRegex(CompositingError,'LUMINOSITY'):fixture(Path(t),'mask',mode='Luminosity',rgb=True,colored=True)

@unittest.skipUnless(shutil.which('pdftoppm'),'Poppler required for independent reference')
class CompositingBrowserTests(unittest.TestCase):
    setUpClass=classmethod(viewport.VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(viewport.VectorViewportPdfTests.tearDownClass.__func__)
    setUp=viewport.VectorViewportPdfTests.setUp
    reference=viewport.VectorViewportPdfTests.reference
    render=clipping.ClippingBrowserTests.render
    def audit(self,pdf,ex,e,out):
        with pymupdf.open(pdf) as d:native={v['seqno']:serial(v) for v in d[0].get_drawings(extended=True) if 'seqno' in v}
        return audit_component(e,pdf.parent/'extract',ex,{p['primitive_id']:p for p in ex['primitives']},{},native,out/e['svg'],out/e['geometry'],{},{})
    def check(self,kind,name='case',**opts):
        pdf,ex,review,e,out=fixture(self.root/name,kind,**opts);ref=self.reference(pdf)
        with pymupdf.open(pdf) as d:
            p=d[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False);mu=np.asarray(ImageFromPixmap(p))
        flat=lambda a:(maximum_filter(a,size=(5,5,1)).astype(int)-minimum_filter(a,size=(5,5,1)).astype(int)).max(2)<8
        stable=flat(ref)&flat(mu)&(np.abs(ref.astype(int)-mu.astype(int)).max(2)<8)
        self.assertGreater(int(stable.sum()),1000)
        for image in [False,True]:
            actual=self.render(e,out,image)
            bad=stable&(np.abs(actual.astype(int)-ref.astype(int)).max(2)>8)
            self.assertEqual(int(bad.sum()),0,(name,image,'flat interior mismatch'))
        result=self.audit(pdf,ex,e,out)
        self.assertEqual({k:v for k,v in result.items() if k.endswith('_errors') and v},{})
        return pdf,ex,review,e,out
    def test_five_requested_blend_modes(self):
        for mode in ['Multiply','Screen','Overlay','Darken','Lighten']:
            with self.subTest(mode=mode):self.check('blend',mode,mode=mode)
    def test_additional_standard_blend_modes(self):
        for mode in ['ColorDodge','ColorBurn','HardLight','SoftLight','Difference','Exclusion','Hue','Saturation','Color','Luminosity']:
            with self.subTest(mode=mode):self.check('blend',mode,mode=mode)
    def test_alpha_mask_black_is_opaque_by_alpha_not_luminance(self):self.check('mask',black=True)
    def test_luminosity_gray_levels_and_nonzero_backdrop(self):self.check('mask',mode='Luminosity')
    def test_luminosity_rgb_gray_palette(self):self.check('mask',mode='Luminosity',rgb=True)
    def test_mask_reuse_q_restore_and_multiple_paints(self):self.check('mask',reuse=True)
    def test_image_own_smask_overrides_graphics_state_mask_without_double_alpha(self):
        pdf,ex,review,e,out=self.check('mask',image_smask=True)
        image=next(p for p in ex['primitives'] if p['element_type']=='image');state=e['compositing']['primitives'][image['primitive_id']]['state']
        self.assertIsNone(state['mask']);self.assertTrue(state['graphics_state_mask_overridden_by_image'])
    def test_mask_full_affine_transform(self):self.check('mask',matrix='1 .2 .3 .7 25 30')
    def test_isolated_group_child_alpha_before_group_alpha(self):self.check('group',child_alpha=.5)
    def test_nonisolated_normal_group_child_alpha(self):self.check('group',isolated=False,child_alpha=.5)
    def test_isolated_internal_blend_preserves_group_scope(self):self.check('group',mode='Multiply')
    def test_stencil_decode_default(self):self.check('stencil')
    def test_stencil_decode_inverted(self):self.check('stencil',decode=[1,0])
    def test_stencil_current_color_and_repeated_mirrored_instance(self):self.check('stencil',repeat=True)
    def test_stencil_alpha_affine_missing_info_is_recovered(self):
        pdf,ex,review,e,out=self.check('stencil',alpha=.4,matrix='150 40 -30 100 55 20')
        masks=[p for p in ex['primitives'] if p['element_type']=='image']
        self.assertEqual(len(masks),1);self.assertEqual(masks[0]['source']['api'],'original_ImageMask_Do')
    def test_repeated_export_is_byte_deterministic(self):
        pdf,ex,review,e,out=fixture(self.root/'repeat','mask',reuse=True);second=self.root/'second';second.mkdir()
        other=export_components(ex,review,pdf.parent/'extract',second,pdf,stroke_device_matrix=[4,0,0,4,0,0])['components'][0]
        self.assertEqual((out/e['svg']).read_bytes(),(second/other['svg']).read_bytes())
    def test_mask_and_group_tampering_is_detected(self):
        for kind in ['mask','group','stencil']:
            pdf,ex,review,e,out=fixture(self.root/kind,kind);path=out/e['svg'];root=ET.fromstring(path.read_bytes())
            if kind=='mask':next(n for n in root.iter() if n.tag.endswith('mask')).set('mask-type','luminance')
            elif kind=='group':next(n for n in root.iter() if n.get('data-pdf-transparency-group')).set('opacity','.123')
            else:next(n for n in root.iter() if n.get('data-compositing-role')=='stencil').set('opacity','.123')
            path.write_bytes(ET.tostring(root,encoding='utf-8'));result=self.audit(pdf,ex,e,out)
            self.assertTrue(result['image_mask_errors'],kind)
    def test_dependency_only_component_keeps_identity_without_painting_mask(self):
        pdf,ex,review,e,out=fixture(self.root/'dependencies','mask')
        ids=[k for k,v in e['compositing']['primitives'].items() if v['role']=='soft_mask_dependency'];self.assertTrue(ids)
        selected=deepcopy(review);selected['components'][0]['primitive_ids']=[ids[0]];dest=self.root/'dependency-export';dest.mkdir()
        entry=export_components(ex,selected,pdf.parent/'extract',dest,pdf)['components'][0]
        self.assertTrue(entry['compositing']['dependency_only']);self.assertEqual(entry['placement']['source_primitive_ids'],[ids[0]])
        self.assertEqual({k:v for k,v in self.audit(pdf,ex,entry,dest).items() if k.endswith('_errors') and v},{})

def ImageFromPixmap(p):
    from PIL import Image
    return Image.frombytes('RGB',(p.width,p.height),p.samples)

if __name__=='__main__':unittest.main(verbosity=2)
