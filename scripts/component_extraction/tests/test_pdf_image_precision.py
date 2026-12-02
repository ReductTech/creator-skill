"""Generic D16 precision cases: cancellation, nested CTMs and forbidden tampering."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from io import BytesIO
import unittest,json,math
import numpy as np
from pypdf import PdfReader,PdfWriter
from pypdf.generic import NameObject as N,NumberObject as Num,FloatObject,ArrayObject,DictionaryObject as D,DecodedStreamObject as Stream
from scripts.component_extraction.pdf_image_precision import loaded,add,mul,matrix,concatenate,binary32,PrecisionUnverified
from scripts.component_extraction.pdf_image_sampling import sampling_index,ImageSamplingError
from scripts.component_extraction.run_extraction import run_extraction
import test_pdf_image_sampling as previous
import test_pdf_compositing as compositing

def fixture(root,ctm=(151.257,0,0,123.683,31.371,55.481),second=None,nested=False,crop=False,unit=1):
    pdf,*_=previous.sampling_fixture(root/'base',ctm=ctm,second=second,export=False)
    writer=PdfWriter(clone_from=pdf);page=writer.pages[0]
    if nested:
        form=Stream();form.set_data(page.get_contents().get_data());form.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Form'),N('/BBox'):ArrayObject([Num(0),Num(0),Num(240),Num(180)]),N('/Matrix'):ArrayObject([FloatObject(x) for x in [.93,.07,-.02,1.03,7.37,3.19]]),N('/Resources'):page.raw_get('/Resources')});ref=writer._add_object(form);page[N('/Resources')]=D({N('/XObject'):D({N('/F'):ref})});content=Stream();content.set_data(b'q 1 .1 -.03 .95 4.22 1.33 cm /F Do Q');page[N('/Contents')]=writer._add_object(content)
    if crop:
        page.mediabox.lower_left=(10000,20000);page.mediabox.upper_right=(10240,20180);page.cropbox=page.mediabox
        # Source coordinates move with MediaBox, while the displayed geometry stays local.
        raw=page.get_contents().get_data();content=Stream();content.set_data(b'q 1 0 0 1 10000 20000 cm '+raw+b' Q');page[N('/Contents')]=writer._add_object(content)
    page[N('/UserUnit')]=FloatObject(unit);output=root/'input.pdf'
    with output.open('wb') as f:writer.write(f)
    ex,_=run_extraction(output,1,None,root/'extract');return output,ex

class ImagePrecisionTests(unittest.TestCase):
    def setUp(self):self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
    def source(self,**kwargs):return fixture(self.root/'case',**kwargs)
    def verify(self,pdf,ex):return sampling_index(ex,pdf.parent/'extract',pdf,figure_to_device=[4,0,0,4,0,0])
    def one(self,r):return next(iter(r['primitives'].values()))
    def image(self,ex):return next(p for p in ex['primitives'] if p['element_type']=='image' and p['score_eligible'])
    def rejected(self,pdf,ex):
        with self.assertRaisesRegex(ImageSamplingError,'SOURCE_(PLACEMENT|OBJECT|HASH).*'):self.verify(pdf,ex)
    def test_cancellation_passes_without_changing_original_coordinate(self):
        pdf,ex=self.source();before=deepcopy(ex);r=self.one(self.verify(pdf,ex));proof=next(iter(r['source_transform_verification'].values()));self.assertGreater(proof['maximum_page_displacement_pt'],0);self.assertEqual(ex,before);self.assertTrue(proof['record_equals_independent_original_instance'])
    def test_large_media_origin_is_not_global_tolerance(self):
        pdf,ex=self.source(ctm=(151.257,0,0,103.683,31.371,25.481),crop=True);self.verify(pdf,ex);self.image(ex)['transform'][4]+=.001;self.rejected(pdf,ex)
    def test_actual_decimal_y_can_be_near_zero(self):
        for i,y in enumerate([.00071,.01737,.836,1.137]):
            pdf,ex=fixture(self.root/str(i),ctm=(100.137,0,0,100.371,40.119,180-100.371-y));self.verify(pdf,ex)
    def test_nested_form_and_two_instances(self):
        pdf,ex=self.source(ctm=(85.371,10.487,-7.521,61.393,30.371,25.481),second=(35.679,-5.12,3.5,50.31,140,25),nested=True);r=self.verify(pdf,ex);self.assertEqual(len(r['primitives']),2);self.assertEqual(len({x['source_image_xref'] for x in r['primitives'].values()}),1)
    def test_noninteger_user_unit(self):
        pdf,ex=self.source(ctm=(100.137,0,0,100.371,40.119,25.481),unit=1.75);self.verify(pdf,ex)
    def test_rotated_sheared_transform(self):
        pdf,ex=self.source(ctm=(130.371,40.287,-15.191,65.173,45.131,20.417));self.verify(pdf,ex)
    def test_mirrored_transform(self):
        pdf,ex=self.source(ctm=(-150.137,0,0,100.371,190.119,25.481));self.verify(pdf,ex)
    def test_json_roundtrip_is_lossless_for_original_native_matrix(self):
        pdf,ex=self.source();copy=json.loads(json.dumps(ex));self.assertEqual(self.image(ex)['transform'],self.image(copy)['transform']);self.assertEqual(self.verify(pdf,ex),self.verify(pdf,copy))
    def test_rounded_historical_matrix_is_not_silently_corrected(self):
        pdf,ex=self.source();self.image(ex)['transform']=[round(x,6) for x in self.image(ex)['transform']];self.rejected(pdf,ex)
    def test_one_binary64_ulp_tamper_inside_envelope_is_rejected(self):
        pdf,ex=self.source();p=self.image(ex);p['transform'][5]=math.nextafter(p['transform'][5],math.inf);self.rejected(pdf,ex)
    def test_each_of_six_coefficients_rejects_real_coordinate_error(self):
        pdf,ex=self.source()
        for k in range(6):
            bad=deepcopy(ex);self.image(bad)['transform'][k]+=.01;self.rejected(pdf,bad)
    def test_translation_one_point_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['transform'][4]+=1;self.rejected(pdf,ex)
    def test_wrong_scale_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['transform'][0]*=1.001;self.rejected(pdf,ex)
    def test_false_mirror_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['transform'][0]*=-1;self.rejected(pdf,ex)
    def test_wrong_source_ordinal_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['source']['placement']=100;self.rejected(pdf,ex)
    def test_wrong_do_operation_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['source']['raw_operator_ids']=['op-999999'];self.rejected(pdf,ex)
    def test_mismatched_PDF_hash_is_rejected(self):
        pdf,ex=self.source();ex['source']['sha256']='0'*64;self.rejected(pdf,ex)
    def test_nonfinite_record_transform_is_rejected(self):
        pdf,ex=self.source();self.image(ex)['transform'][0]=math.nan;self.rejected(pdf,ex)
    def test_corner_geometry_bounds_every_dense_interior_sample(self):
        pdf,ex=self.source(ctm=(130.371,40.287,-15.191,65.173,45.131,20.417));p=self.one(self.verify(pdf,ex));proof=next(iter(p['source_transform_verification'].values()));expected=proof['corner_geometry'][0]['PDF_operation_page_pt'];actual=self.image(ex)['transform'];corners=proof['corner_geometry'];a=np.array([c['actual_page_pt'] for c in corners]);e=np.array([c['PDF_operation_page_pt'] for c in corners]);d=a-e;maximum=max(np.linalg.norm(d,axis=1))
        for x in np.linspace(0,1,17):
            for y in np.linspace(0,1,17):self.assertLessEqual(np.linalg.norm(d[0]+x*(d[1]-d[0])+y*(d[2]-d[0])),maximum+1e-15)
        self.assertAlmostEqual(proof['maximum_device_displacement_px'],maximum*4,places=12)
    def test_proof_has_JSON_stable_structure(self):
        pdf,ex=self.source();r=self.verify(pdf,ex);self.assertEqual(r,json.loads(json.dumps(r)))
    def test_overflow_and_nonfinite_source_arithmetic_fail_closed(self):
        for x in [math.inf,math.nan,1e100]:
            with self.assertRaises(PrecisionUnverified):loaded(x)
    def test_subnormal_rounding_is_enclosed(self):
        for x in [1e-45,-1e-45,1e-46,-1e-46]:
            lo,hi=loaded(x);self.assertLessEqual(lo,x);self.assertGreaterEqual(hi,x);self.assertLessEqual(lo,binary32(x));self.assertGreaterEqual(hi,binary32(x))
    def test_existing_D12_missing_info_stencil_keeps_exact_raw_source_path(self):
        pdf,ex,review,e,out=compositing.fixture(self.root/'stencil','stencil',alpha=.4,matrix='150 40 -30 100 55 20');r=self.one(self.verify(pdf,ex));proof=next(iter(r['source_transform_verification'].values()));self.assertEqual(r['policy'],'existing_stencil_renderer');self.assertTrue(proof['record_equals_original_PDF_operation'])
    def test_recovered_stencil_coordinate_tamper_is_rejected(self):
        pdf,ex,review,e,out=compositing.fixture(self.root/'stencil','stencil',alpha=.4,matrix='150 40 -30 100 55 20');self.image(ex)['transform'][4]=math.nextafter(self.image(ex)['transform'][4],math.inf);self.rejected(pdf,ex)
    def test_ordinary_image_cannot_claim_raw_stencil_recovery(self):
        pdf,ex=self.source();p=self.image(ex);p['source']['api']='original_ImageMask_Do';p['source']['placement']=999;self.rejected(pdf,ex)
