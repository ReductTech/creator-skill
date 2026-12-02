"""D13-D15 independent source-font and text rendering regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
import re,unittest,json,shutil
from copy import deepcopy
from xml.etree import ElementTree as ET
import numpy as np
from scipy.ndimage import maximum_filter,minimum_filter
from PIL import Image
import pymupdf
from fontTools.ttLib import TTFont
from pypdf.generic import DictionaryObject as D,NameObject as N,ArrayObject as A,DecodedStreamObject as Stream
import test_pdf_font_mapping as old_fonts
import test_pdf_clipping as clipping
import test_vector_viewport_fix as viewport
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.pdf_font_mapping import prepare_browser_fonts,encoding_gid_evidence,compare_sfnt_geometry
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_quality_validation import audit_component,browser_font_probe
from scripts.visual_evaluation.pdf_extractor import serial

def missing_cmap_pdf(root):
    pdf=root/'input.pdf'
    with pymupdf.open() as doc:
        p=doc.new_page(width=240,height=180);p.insert_font(fontname='Original',fontbuffer=old_fonts.control_font());p.insert_text((30,90),'AB A',fontname='Original',fontsize=22)
        xref=p.get_fonts()[0][0];blob=doc.extract_font(xref)[3];font=TTFont(BytesIO(blob));del font['cmap'];buffer=BytesIO();font.save(buffer)
        child=int(re.findall(r'\d+',doc.xref_get_key(xref,'DescendantFonts')[1])[0]);descriptor=int(doc.xref_get_key(child,'FontDescriptor')[1].split()[0]);file_ref=int(doc.xref_get_key(descriptor,'FontFile2')[1].split()[0]);doc.update_stream(file_ref,buffer.getvalue());doc.save(pdf)
    return pdf

class MissingCmapTests(unittest.TestCase):
    def test_original_cid_subset_without_cmap_is_recovered_by_source_evidence(self):
        with TemporaryDirectory() as t:
            root=Path(t);pdf=missing_cmap_pdf(root);ex,_=run_extraction(pdf,1,None,root/'extract');spans=[p for p in ex['primitives'] if p['element_type']=='span']
            prepared,proof=prepare_browser_fonts(ex,root/'extract',spans)
            key=next(iter(prepared));original=(root/'extract'/ex['fonts'][str(key)]['asset']).read_bytes();derived=prepared[key]['data']
            self.assertNotIn('cmap',TTFont(BytesIO(original)));self.assertIn('cmap',TTFont(BytesIO(derived)))
            self.assertTrue(all(compare_sfnt_geometry(original,derived).values()))
            row=proof[str(key)];self.assertEqual(row['status'],'unicode_mapping_recovered');self.assertIn('CIDToGIDMap',row['verified_mapping']['method'])
            mapping={v['unicode']:v['glyph_id'] for v in row['verified_mapping']['mapping']};self.assertEqual(mapping[65],2);self.assertEqual(mapping[66],1)
    def test_explicit_cid_to_gid_stream_does_not_assume_cid_equals_gid(self):
        font=TTFont(BytesIO(old_fonts.control_font()));del font['cmap']
        tu=Stream();tu.set_data(b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange 2 beginbfchar <0001> <0041> <0002> <0042> endbfchar endcmap end end')
        mapping=Stream();mapping.set_data(bytes([0,0,0,2,0,1]))
        obj=D({N('/Subtype'):N('/Type0'),N('/Encoding'):N('/Identity-H'),N('/ToUnicode'):tu,N('/DescendantFonts'):A([D({N('/Subtype'):N('/CIDFontType2'),N('/CIDToGIDMap'):mapping})])})
        result,proof,_=encoding_gid_evidence(obj,font);self.assertEqual(result[65],{2});self.assertEqual(result[66],{1});self.assertEqual(proof[65][0]['cid'],1)
    def test_missing_cmap_cannot_invent_unsupported_encoding(self):
        font=TTFont(BytesIO(old_fonts.control_font()));del font['cmap']
        obj=D({N('/Subtype'):N('/TrueType'),N('/Encoding'):N('/WinAnsiEncoding')})
        with self.assertRaisesRegex(ValueError,'no supported original CID'):encoding_gid_evidence(obj,font)

def text_fixture(root,tm='1 0 0 1 30 80',ctm='1 0 0 1 0 0',scale=100,extra=None,mode=0,pen='1.4 w',gs=None):
    root.mkdir(parents=True,exist_ok=True);pdf=root/'input.pdf'
    with pymupdf.open() as doc:
        p=doc.new_page(width=240,height=180);p.insert_font(fontname='Original',fontbuffer=old_fonts.control_font())
        if gs:
            ref=int(p.parent.xref_get_key(p.xref,'Resources')[1].split()[0]);p.parent.xref_set_key(ref,'ExtGState','<< /TextGS '+gs+' >>')
        body=f'q {ctm} cm .1 .3 .8 rg .8 .1 .2 RG {pen} '+('/TextGS gs ' if gs else '')+f'BT /Original 22 Tf {scale} Tz {mode} Tr {tm} Tm <00020001> Tj '+(extra or '')+' ET Q'
        x=doc.get_new_xref();doc.update_object(x,'<<>>');doc.update_stream(x,body.encode('ascii'));p.set_contents(x);doc.save(pdf)
    ex,_=run_extraction(pdf,1,None,root/'extract');parts=[p for p in ex['primitives'] if p['score_eligible']];key='component-text-regression'
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts},'components':[{'component_id':key,'name':'literal source-font text fixture','component_type':'Other','status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in parts]}]}
    before=deepcopy((ex,review));out=root/'export';out.mkdir();e=export_components(ex,review,root/'extract',out,pdf,stroke_device_matrix=[4,0,0,4,0,0])['components'][0]
    assert (ex,review)==before
    return pdf,ex,review,e,out

@unittest.skipUnless(shutil.which('pdftoppm'),'Independent Poppler renderer required')
class AffineTextBrowserTests(unittest.TestCase):
    setUpClass=classmethod(viewport.VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(viewport.VectorViewportPdfTests.tearDownClass.__func__)
    setUp=viewport.VectorViewportPdfTests.setUp
    reference=viewport.VectorViewportPdfTests.reference
    render=clipping.ClippingBrowserTests.render
    def audit(self,pdf,ex,e,out):
        children={}
        for p in ex['primitives']:
            if p['element_type']=='character':children.setdefault(p['parent_id'],[]).append(p)
        with pymupdf.open(pdf) as d:
            fonts={int(k):d.extract_font(int(k))[3] for k in ex['fonts']};native={x['seqno']:serial(x) for x in d[0].get_drawings(extended=True) if 'seqno' in x}
        return audit_component(e,pdf.parent/'extract',ex,{p['primitive_id']:p for p in ex['primitives']},children,native,out/e['svg'],out/e['geometry'],fonts,{})
    def check(self,name='case',**options):
        pdf,ex,review,e,out=text_fixture(self.root/name,**options);ref=self.reference(pdf)
        with pymupdf.open(pdf) as d:
            p=d[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False);mu=np.asarray(Image.frombytes('RGB',(p.width,p.height),p.samples))
        flat=lambda a:(maximum_filter(a,size=(5,5,1)).astype(int)-minimum_filter(a,size=(5,5,1)).astype(int)).max(2)<8
        stable=flat(ref)&flat(mu)&(np.abs(ref.astype(int)-mu.astype(int)).max(2)<8)
        for image in [False,True]:
            actual=self.render(e,out,image);self.assertEqual(int((stable&(np.abs(actual.astype(int)-ref.astype(int)).max(2)>10)).sum()),0,(name,image))
            self.assertGreater(int((actual.min(2)<235).sum()),25,(name,image,'visible glyph paint missing'))
        report=self.audit(pdf,ex,e,out);self.assertEqual({k:v for k,v in report.items() if k.endswith('_errors') and v},{})
        return pdf,ex,review,e,out
    def test_horizontal_text_scaling(self):self.check(scale=55)
    def test_full_nonorthogonal_text_matrix(self):self.check(tm='.866 .5 -.2 1 45 55')
    def test_nonuniform_ctm_and_text_matrix_compose(self):self.check(ctm='1.5 .2 .3 .8 10 15',tm='1 .1 .2 1 30 75',scale=75)
    def test_mirrored_text_matrix(self):self.check(tm='-1 0 .2 1 150 80')
    def test_q_restore_and_multiple_text_frames_keep_one_primitive_identity(self):
        pdf,ex,review,e,out=self.check(extra='2 0 0 .5 110 80 Tm <0002> Tj')
        with self.browser.new_context() as c:
            proof=browser_font_probe(c.new_page(),out/e['svg']);self.assertEqual(proof['status'],'verified');self.assertTrue(proof['text_nodes'])
    def test_transform_tampering_is_detected_from_original_pdf(self):
        pdf,ex,review,e,out=text_fixture(self.root/'tamper',scale=60);path=out/e['svg'];root=ET.fromstring(path.read_bytes());n=next(n for n in root.iter() if n.tag.endswith('text'));n.set('transform','matrix(1 0 0 1 0 0)');path.write_bytes(ET.tostring(root,encoding='utf-8'))
        self.assertTrue(self.audit(pdf,ex,e,out)['text_errors'])
    def test_ordinary_source_font_and_identity_frame_remain_byte_deterministic(self):
        pdf,ex,review,e,out=text_fixture(self.root/'normal');second=self.root/'second';second.mkdir();b=export_components(ex,review,pdf.parent/'extract',second,pdf)['components'][0]
        self.assertNotIn('text_rendering',e);self.assertEqual((out/e['svg']).read_bytes(),(second/b['svg']).read_bytes())
    def test_stroke_only_keeps_hollow_glyphs_and_paint_color(self):self.check(mode=1)
    def test_fill_stroke_preserves_each_glyph_paint_order(self):self.check(mode=2)
    def test_stroke_nonuniform_ctm_preserves_original_user_space_pen(self):self.check(mode=1,ctm='1.5 .2 .4 .8 10 10')
    def test_nonconformal_text_stroke_uses_original_glyph_outlines(self):
        pdf,ex,review,e,out=self.check(mode=1,tm='1 .2 .4 .8 35 60');root=ET.fromstring((out/e['svg']).read_bytes())
        self.assertTrue([n for n in root.iter() if n.get('data-text-stroke-char')]);self.assertTrue([n for n in root.iter() if n.tag.endswith('text')])
    def test_horizontal_scale_fill_stroke_preserves_pen_and_font(self):self.check(mode=2,scale=60)
    def test_mirrored_text_stroke_keeps_shape_and_pen(self):self.check(mode=1,tm='-1 .1 .3 .8 150 75')
    def test_text_hairline_uses_declared_actual_pixel_grid(self):self.check(mode=1,pen='0 w')
    def test_large_miter_text_stroke_is_not_clipped_by_component_viewbox(self):self.check(mode=1,pen='9 w 0 j 10 M')
    def test_stroke_alpha_is_applied_once(self):self.check(mode=1,gs='<< /CA .5 >>')
    def test_outline_stroke_tampering_is_detected(self):
        pdf,ex,review,e,out=text_fixture(self.root/'stroke-tamper',mode=1,scale=65);path=out/e['svg'];root=ET.fromstring(path.read_bytes());n=next(n for n in root.iter() if n.get('data-text-stroke-char'));n.set('stroke-width','15');path.write_bytes(ET.tostring(root,encoding='utf-8'))
        self.assertTrue(self.audit(pdf,ex,e,out)['text_errors'])
    def test_combined_fill_stroke_alpha_is_explicitly_unverified(self):
        with self.assertRaisesRegex(ValueError,'COMBINED_FILL_STROKE_ALPHA'):text_fixture(self.root/'alpha-boundary',mode=2,gs='<< /ca .5 /CA .5 >>')
    def test_transparent_overlapping_text_knockout_is_not_silently_approximated(self):
        with self.assertRaisesRegex(ValueError,'KNOCKOUT_OVERLAP'):text_fixture(self.root/'overlap-boundary',mode=1,gs='<< /CA .5 >>',extra='1 0 0 1 32 80 Tm <0001> Tj')

if __name__=='__main__':unittest.main(verbosity=2)
