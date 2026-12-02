"""D16 source flags, actual affine sampling scale and browser interpolation evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from io import BytesIO
from base64 import b64encode
import unittest,json,shutil,subprocess
from xml.etree import ElementTree as ET
import numpy as np
from scipy.ndimage import maximum_filter,minimum_filter
from PIL import Image
import pymupdf
from pypdf import PdfWriter,PdfReader
from pypdf.generic import NameObject as N,NumberObject as Num,DictionaryObject as D,DecodedStreamObject as Stream,BooleanObject as Bool
from scripts.component_extraction.pdf_image_sampling import sampling_index,sampling_attributes,sampling_manifest,audit_sampling,minimum_sample_scale,image_native_to_page,ImageSamplingError
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_quality_validation import audit_component
from scripts.visual_evaluation.pdf_extractor import serial
from scripts.visual_evaluation.render_assets import wait_for_assets
import test_vector_viewport_fix as viewport
import test_pdf_clipping as clipping
SVG='{http://www.w3.org/2000/svg}'

def sampling_fixture(root,flag=False,ctm=(160,0,0,120,30,25),second=None,mask_flag=None,mask_size=None,export=True,crop_rotation=False):
    root.mkdir(parents=True,exist_ok=True);pdf=root/'input.pdf';w,h=8,6;yy,xx=np.indices((h,w));colors=np.array([[220,40,25],[20,90,220],[50,190,70],[245,190,20]],dtype='uint8');raw=colors[(xx+2*yy)%4].tobytes();writer=PdfWriter();page=writer.add_blank_page(240,180);image=Stream();image.set_data(raw);image.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):Num(w),N('/Height'):Num(h),N('/BitsPerComponent'):Num(8),N('/ColorSpace'):N('/DeviceRGB')})
    if flag is not None:image[N('/Interpolate')]=Bool(flag) if isinstance(flag,bool) else Num(flag)
    if mask_flag is not None:
        mw,mh=mask_size or (w,h);mask=Stream();mask.set_data(np.tile(np.linspace(0,255,mw,dtype='uint8'),(mh,1)).tobytes());mask.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):Num(mw),N('/Height'):Num(mh),N('/BitsPerComponent'):Num(8),N('/ColorSpace'):N('/DeviceGray'),N('/Interpolate'):Bool(mask_flag)});image[N('/SMask')]=writer._add_object(mask.flate_encode())
    ref=writer._add_object(image.flate_encode());page[N('/Resources')]=D({N('/XObject'):D({N('/Im'):ref})});content='q '+' '.join(map(str,ctm))+' cm /Im Do Q'
    if second is not None:content+=' q '+' '.join(map(str,second))+' cm /Im Do Q'
    stream=Stream();stream.set_data(content.encode());page[N('/Contents')]=writer._add_object(stream)
    with pdf.open('wb') as file:writer.write(file)
    if crop_rotation:
        original=pdf.read_bytes();pdf=root/'cropped.pdf'
        with pymupdf.open(stream=original,filetype='pdf') as source,pymupdf.open() as doc:
            p=doc.new_page(width=320,height=240);p.show_pdf_page(pymupdf.Rect(40,30,280,210),source,0,rotate=17,keep_proportion=False);p.set_cropbox(pymupdf.Rect(15,10,300,230));p.set_rotation(90);doc.save(pdf)
    ex,_=run_extraction(pdf,1,None,root/'extract');parts=[p for p in ex['primitives'] if p['score_eligible']];review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':'component-sampling-fixture','name':'source image sampling','component_type':'Other','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]};before=deepcopy((ex,review));out=root/'export';entry=None
    if export:
        out.mkdir();entry=export_components(ex,review,root/'extract',out,pdf,stroke_device_matrix=[4,0,0,4,0,0])['components'][0];assert (ex,review)==before
    return pdf,ex,review,entry,out

class SamplingSourceTests(unittest.TestCase):
    def setUp(self):self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def record(self,**kwargs):
        pdf,ex,r,e,out=sampling_fixture(self.root/'case',**kwargs);return pdf,ex,e,out,next(iter(e['image_sampling']['primitives'].values()))
    def test_pdf_default_false_is_distinct_from_explicit_true(self):
        for label,flag in [('absent',None),('false',False),('true',True)]:
            pdf,ex,r,e,out=sampling_fixture(self.root/label,flag=flag);row=next(iter(e['image_sampling']['primitives'].values()));self.assertEqual(row['source_interpolate'],flag is True);self.assertEqual(bool(sampling_attributes(row)),flag is not True)
    def test_explicit_false_boolean_is_not_truthiness_of_pdf_object(self):self.assertEqual(self.record(flag=False)[4]['policy'],'crisp_edges_verified_magnification')
    def test_minification_is_explicitly_limited_and_keeps_existing_auto(self):
        pdf,ex,e,out,row=self.record(ctm=(1,0,0,1,90,70));self.assertEqual(row['policy'],'legacy_auto_minification');self.assertIn('MINIFICATION',row['limitation']);self.assertFalse(sampling_attributes(row));self.assertTrue(e['limitations'])
    def test_shear_scale_is_singular_value_not_bounding_box(self):
        self.assertLess(minimum_sample_scale([.05,0,100,30,0,0],8,6),1);self.assertGreater(minimum_sample_scale([-640,0,0,480,0,0],8,6),1)
    def test_repeated_asset_instances_keep_each_actual_transform(self):
        pdf,ex,r,e,out=sampling_fixture(self.root/'repeat',second=(1,0,0,1,200,20));rows=list(e['image_sampling']['primitives'].values());self.assertEqual(len(rows),2);self.assertEqual(len({v['source_image_xref'] for v in rows}),1);self.assertEqual({v['policy'] for v in rows},{'crisp_edges_verified_magnification','legacy_auto_minification'});self.assertNotEqual(rows[0]['page_image_matrix'],rows[1]['page_image_matrix'])
    def test_public_manifest_status_is_per_component_not_other_instances(self):
        pdf,ex,r,e,out=sampling_fixture(self.root/'repeat',second=(1,0,0,1,200,20));idx=e['image_sampling'];key=next(k for k,v in idx['primitives'].items() if v['policy']=='crisp_edges_verified_magnification');self.assertEqual(sampling_manifest(idx,{key})['status'],'verified_source_sampling_hints')
    def test_mismatched_pdf_hash_is_rejected(self):
        pdf,ex,r,e,out=sampling_fixture(self.root/'hash',export=False);ex['source']['sha256']='0'*64
        with self.assertRaisesRegex(ImageSamplingError,'HASH_MISMATCH'):sampling_index(ex,pdf.parent/'extract',pdf)
    def test_placed_transform_tampering_is_rejected(self):
        pdf,ex,r,e,out=sampling_fixture(self.root/'transform',export=False);next(p for p in ex['primitives'] if p['element_type']=='image')['transform'][4]+=1
        with self.assertRaisesRegex(ImageSamplingError,'PLACEMENT_UNVERIFIED'):sampling_index(ex,pdf.parent/'extract',pdf)
    def test_nonboolean_interpolate_is_not_silently_reinterpreted(self):self.assertEqual(self.record(flag=0)[4]['policy'],'legacy_auto_invalid_interpolate')
    def test_different_color_and_soft_mask_sampling_explicit_limit(self):self.assertEqual(self.record(flag=False,mask_flag=True)[4]['policy'],'legacy_auto_mixed_soft_mask_sampling')
    def test_different_mask_resolution_explicit_limit(self):self.assertEqual(self.record(flag=False,mask_flag=False,mask_size=(4,3))[4]['policy'],'legacy_auto_mixed_soft_mask_sampling')
    def test_actual_svg_sampling_attr_tamper_is_detected(self):
        pdf,ex,e,out,row=self.record();path=out/e['svg'];node=ET.fromstring(path.read_bytes());node.find('.//'+SVG+'image').set('image-rendering','auto');geometry=json.loads((out/e['geometry']).read_bytes());self.assertTrue(audit_sampling(e,ex,geometry,node,pdf.parent/'extract'))
    def test_metadata_and_context_tamper_is_detected(self):
        pdf,ex,e,out,row=self.record();geometry=json.loads((out/e['geometry']).read_bytes());node=ET.fromstring((out/e['svg']).read_bytes());bad=deepcopy(e);bad['image_sampling']['primitives'].clear();self.assertTrue(audit_sampling(bad,ex,geometry,node,pdf.parent/'extract'))
    def test_nonzero_crop_rotation_uses_original_pdf_image_basis(self):
        pdf,ex,e,out,row=self.record(crop_rotation=True);self.assertEqual(row['source_pdf_to_image_page_matrix'],[1,0,0,-1,-15,230]);self.assertEqual(row['policy'],'crisp_edges_verified_magnification');self.assertEqual(ex['coordinate_space']['pdf_to_unrotated_matrix'],[1,0,0,-1,0,220])
    def test_original_crop_and_user_unit_matrix(self):
        writer=PdfWriter();page=writer.add_blank_page(320,240);page.cropbox.lower_left=(15,10);page.cropbox.upper_right=(300,230);page[N('/UserUnit')]=Num(2);page[N('/Rotate')]=Num(90);buffer=BytesIO();writer.write(buffer);self.assertEqual(image_native_to_page(PdfReader(BytesIO(buffer.getvalue())),1),[2,0,0,-2,-30,460])
    def test_original_asset_bytes_are_not_resampled_or_rewritten(self):
        pdf,ex,e,out,row=self.record();p=next(p for p in ex['primitives'] if p['element_type']=='image');self.assertEqual((pdf.parent/'extract'/p['image_file']).read_bytes(),(out/e['svg']).parent.joinpath('assets',p['image_file']).read_bytes())

@unittest.skipUnless(shutil.which('pdftoppm'),'Independent Poppler reference required')
class SamplingBrowserTests(unittest.TestCase):
    setUpClass=classmethod(viewport.VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(viewport.VectorViewportPdfTests.tearDownClass.__func__)
    setUp=viewport.VectorViewportPdfTests.setUp
    def reference(self,pdf):
        prefix=pdf.parent/'reference-cropbox';subprocess.run([shutil.which('pdftoppm'),'-singlefile','-cropbox','-r','288','-png',str(pdf),str(prefix)],check=True,capture_output=True)
        return np.asarray(Image.open(prefix.with_suffix('.png')).convert('RGB'))
    def render(self,entry,folder,image=False):
        blob=(folder/entry['svg']).read_bytes();p=entry['placement'];vb=p['svg_viewBox'];canvas=p['canvas']['viewBox'];self.assertEqual(canvas[:2],[0,0]);width,height=canvas[2:];matrix=' '.join(map(str,p['component_to_figure_matrix']))
        if image:body=f'<image x="{vb[0]}" y="{vb[1]}" width="{vb[2]}" height="{vb[3]}" preserveAspectRatio="none" href="data:image/svg+xml;base64,{b64encode(blob).decode()}"/>'
        else:
            node=ET.fromstring(blob)
            for key,value in zip(['x','y','width','height'],vb):node.set(key,str(value))
            node.set('preserveAspectRatio','none');node.set('overflow','visible');body=ET.tostring(node,encoding='unicode')
        path=folder/('image.html' if image else 'inline.html');path.write_text(f'<style>body{{margin:0;background:white}}</style><svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><g transform="matrix({matrix})">{body}</g></svg>',encoding='utf-8')
        with self.browser.new_context(viewport={'width':400,'height':400},device_scale_factor=4) as ctx:
            page=ctx.new_page();page.goto(path.as_uri());self.assertEqual(wait_for_assets(page,30000,4000000)['status'],'ready');page.screenshot(path=folder/'actual.png',clip={'x':0,'y':0,'width':width,'height':height})
        return np.asarray(Image.open(folder/'actual.png').convert('RGB'))
    def check(self,**kwargs):
        pdf,ex,r,e,out=sampling_fixture(self.root/'case',**kwargs);ref=self.reference(pdf)
        with pymupdf.open(pdf) as d:
            pix=d[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False);mu=np.asarray(Image.frombytes('RGB',(pix.width,pix.height),pix.samples));native={x['seqno']:serial(x) for x in d[0].get_drawings(extended=True) if 'seqno' in x}
        flat=lambda a:(maximum_filter(a,size=(5,5,1)).astype(int)-minimum_filter(a,size=(5,5,1)).astype(int)).max(2)<8
        stable=flat(ref)&flat(mu)&(np.abs(ref.astype(int)-mu.astype(int)).max(2)<8);self.assertGreater(int((stable&(ref.min(2)<235)).sum()),1000)
        for image in [False,True]:
            actual=self.render(e,out,image);self.assertEqual(int((stable&(np.abs(actual.astype(int)-ref.astype(int)).max(2)>10)).sum()),0,('original independent PDF stable interiors',kwargs,image))
        result=audit_component(e,pdf.parent/'extract',ex,{p['primitive_id']:p for p in ex['primitives']},{},native,out/e['svg'],out/e['geometry'],{},{});self.assertFalse({k:v for k,v in result.items() if k.endswith('_errors') and v},result)
    def test_crop_plus_page_rotation_keeps_existing_correct_geometry(self):self.check(crop_rotation=True)
    def test_integer_magnification(self):self.check()
    def test_fractional_magnification(self):self.check(ctm=(151.3,0,0,101.7,30.27,25.31))
    def test_affine_shear_and_rotation(self):self.check(ctm=(130,65,-35,70,65.27,20.31))
    def test_mirrored_image(self):self.check(ctm=(-153,0,0,103,190.27,25.31))
    def test_original_image_smask_same_sampling_keeps_alpha(self):self.check(mask_flag=False)
