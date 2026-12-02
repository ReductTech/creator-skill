"""Independent PDFs exercising overpainting, shared resources and scene provenance."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

import pymupdf
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,NumberObject,FloatObject,ArrayObject,DecodedStreamObject

from scripts.component_extraction.tests.test_pdf_font_mapping import control_font
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.component_scene import assemble_scene,verify_scene_assembly,filtered_svg


def repeated_text_pdf(path):
    with pymupdf.open() as doc:
        page=doc.new_page(width=210,height=95)
        page.insert_font(fontname='Original',fontbuffer=control_font())
        for x in [25,115,115]:
            page.draw_rect((x-4,20,x+44,46),color=None,fill=(1,.95,.8))
            page.insert_text((x,40),'AB',fontname='Original',fontsize=18)
        doc.save(path)


def review_all(ex):
    parts=[p['primitive_id'] for p in ex['primitives'] if p['score_eligible']]
    return {'schema_version':1,'figure_id':ex['source']['figure_id'],
        'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives']},
        'components':[
            {'component_id':'component-occurrence-root','parent_id':None,'name':'Figure','primitive_ids':[],'component_type':'Diagram Group','status':'confirmed'},
            {'component_id':'component-occurrence-panel','parent_id':'component-occurrence-root','name':'Panel','primitive_ids':parts[:1],'component_type':'Diagram Group','status':'confirmed'},
            {'component_id':'component-occurrence-nested','parent_id':'component-occurrence-panel','name':'Nested','primitive_ids':parts[1:],'component_type':'Diagram Group','status':'confirmed'}]}


def shared_images_pdf(path):
    writer=PdfWriter();page=writer.add_blank_page(160,100);N=NameObject;I=NumberObject
    images=[]
    for alpha in [bytes([255,255,0,0]),bytes([0,0,255,255])]:
        mask=DecodedStreamObject();mask.set_data(alpha)
        mask.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):I(2),N('/Height'):I(2),N('/ColorSpace'):N('/DeviceGray'),N('/BitsPerComponent'):I(8)})
        image=DecodedStreamObject();image.set_data(bytes([255,0,0])*4)
        image.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):I(2),N('/Height'):I(2),N('/ColorSpace'):N('/DeviceRGB'),N('/BitsPerComponent'):I(8),N('/SMask'):writer._add_object(mask)})
        images.append(writer._add_object(image))
    page[N('/Resources')]=DictionaryObject({N('/XObject'):DictionaryObject({N('/A'):images[0],N('/B'):images[1]})})
    body=DecodedStreamObject();body.set_data(b'q 30 0 0 30 20 30 cm /A Do Q q 30 0 0 30 70 30 cm /B Do Q q 30 0 0 30 70 30 cm /B Do Q')
    page[N('/Contents')]=writer._add_object(body);writer.write(path)
    return [r.idnum for r in images]


def type3_pdf(path,unsupported=False):
    writer=PdfWriter();page=writer.add_blank_page(160,90);N=NameObject;I=NumberObject
    proc=DecodedStreamObject();proc.set_data(b'600 0 0 0 600 700 d1 20 0 m 100 700 400 650 550 50 c h '+(b'W n' if unsupported else b'f'))
    font=DictionaryObject({N('/Type'):N('/Font'),N('/Subtype'):N('/Type3'),
        N('/FontBBox'):ArrayObject([I(v) for v in [0,0,600,700]]),
        N('/FontMatrix'):ArrayObject([FloatObject(v) for v in [.001,0,0,.001,0,0]]),
        N('/FirstChar'):I(65),N('/LastChar'):I(65),N('/Widths'):ArrayObject([I(600)]),
        N('/Encoding'):DictionaryObject({N('/Differences'):ArrayObject([I(65),N('/Shape')])}),
        N('/CharProcs'):DictionaryObject({N('/Shape'):writer._add_object(proc)}),N('/Resources'):DictionaryObject()})
    page[N('/Resources')]=DictionaryObject({N('/Font'):DictionaryObject({N('/F1'):writer._add_object(font)})})
    content=DecodedStreamObject();content.set_data(b'BT /F1 24 Tf 1 0 0 1 30 30 Tm (A) Tj ET .9 .9 .9 rg 25 25 30 25 re f 0 0 0 rg BT /F1 24 Tf 1 0 0 1 30 30 Tm (A) Tj ET')
    page[N('/Contents')]=writer._add_object(content);writer.write(path)


class PaintOccurrenceTests(unittest.TestCase):
    def test_atomic_layers_keep_only_transitively_referenced_definitions(self):
        svg=b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50">
        <defs><clipPath id="unused"><path d="M0 0H50V50Z"/></clipPath>
        <clipPath id="outer"><g clip-path="url(#inner)"><use href="#shape"/></g></clipPath>
        <clipPath id="inner"><rect width="30" height="30"/></clipPath>
        <g id="container" fill="url(#gradient)"><path id="shape" d="M0 0H20V20Z"/></g>
        <linearGradient id="gradient"><stop stop-color="red"/></linearGradient></defs>
        <g clip-path="url(#outer)"><path data-primitive-id="first" d="M0 0H50V50Z"/></g>
        <g clip-path="url(#unused)"><g><path data-primitive-id="second" d="M0 0H40V40Z"/></g></g></svg>'''
        result=ET.fromstring(filtered_svg(svg,'first'))
        ids={n.get('id') for n in result.iter() if n.get('id')}
        self.assertEqual(ids,{'outer','inner','container','shape','gradient'})
        self.assertEqual([n.get('data-primitive-id') for n in result.iter() if n.get('data-primitive-id')],['first'])
        self.assertFalse(any(n.tag.rsplit('}',1)[-1]=='g' and not len(n) for n in result.iter()))

    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def pipeline(self,builder=repeated_text_pdf):
        pdf=self.root/'source.pdf';builder(pdf)
        ex,_=run_extraction(pdf,1,[5,5,200,85] if builder is repeated_text_pdf else None,self.root/'extract')
        review=review_all(ex);out=self.root/'export';out.mkdir()
        library=export_components(ex,review,self.root/'extract',out)
        return ex,review,library,out

    def test_same_position_text_uses_original_events_and_keeps_every_occurrence(self):
        ex,review,library,out=self.pipeline()
        with pymupdf.open(self.root/'source.pdf') as d:
            expected=[t['seqno'] for t in d[0].get_texttrace() if ''.join(chr(c[0]) for c in t['chars'])=='AB']
        spans=[p for p in ex['primitives'] if p['element_type']=='span']
        self.assertEqual([p['paint_order'] for p in spans],expected)
        self.assertEqual(len(spans),3)
        self.assertFalse(ex['font_linkage']['unresolved_spans'])
        glyphs=[p['source']['paint_instance_id'] for p in ex['primitives'] if p['element_type']=='character']
        self.assertEqual(len(glyphs),len(set(glyphs)))
        scene=assemble_scene(ex,library,out)
        self.assertEqual(len([n for n in scene['nodes'].values() if n['kind']=='component']),6)
        rows=sorted((n for n in scene['nodes'].values() if n['kind']=='component'),key=lambda n:n['paint_rank'])
        self.assertEqual([n['source_paint_order'] for n in rows],list(range(6)))
        groups={n['source_group_id']:n for n in scene['nodes'].values() if n['kind']=='group'}
        self.assertEqual(groups['component-occurrence-nested']['parent_id'],groups['component-occurrence-panel']['id'])
        self.assertTrue(any(n['matrix'][4]!=0 or n['matrix'][5]!=0 for n in rows))
        self.assertEqual(verify_scene_assembly(scene)['coverage']['status'],'verified_exact_once')

    def test_changed_svg_invalidates_placement_before_scene_creation(self):
        ex,review,lib,out=self.pipeline();p=out/lib['components'][0]['svg'];p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'actual SVG'):assemble_scene(ex,lib,out)

    def test_incomplete_figure_is_not_disguised_as_verified_selection(self):
        pdf=self.root/'source.pdf';repeated_text_pdf(pdf)
        ex,_=run_extraction(pdf,1,None,self.root/'extract');review=review_all(ex)
        review['components'][-1]['primitive_ids'].pop()
        out=self.root/'export';out.mkdir();lib=export_components(ex,review,self.root/'extract',out)
        with self.assertRaisesRegex(ValueError,'FIGURE_COVERAGE_INCOMPLETE'):assemble_scene(ex,lib,out)
        selected=assemble_scene(ex,lib,out,scope='selection')
        self.assertEqual(verify_scene_assembly(selected)['scope'],'selection')

    def test_reordered_plan_and_flattened_scene_are_rejected(self):
        ex,review,lib,out=self.pipeline();scene=assemble_scene(ex,lib,out)
        broken=deepcopy(scene)
        for n in broken['nodes'].values():
            if n['kind']=='group':n['parent_id']=None
        with self.assertRaisesRegex(ValueError,'HIERARCHY'):verify_scene_assembly(broken)
        plan=out/lib['assembly_plan'];data=json.loads(plan.read_text('utf-8'));data['paint_layers'].reverse()
        plan.write_text(json.dumps(data),'utf-8')
        with self.assertRaisesRegex(ValueError,'ASSEMBLY_PLAN_CHANGED'):assemble_scene(ex,lib,out)

    def test_identical_color_streams_keep_distinct_masks_and_repeated_instances(self):
        pdf=self.root/'source.pdf';refs=shared_images_pdf(pdf)
        ex,_=run_extraction(pdf,1,None,self.root/'extract')
        images=[p for p in ex['primitives'] if p['element_type']=='image']
        self.assertEqual([p['xref'] for p in images],[refs[0],refs[1],refs[1]])
        self.assertEqual(len({p['source']['paint_instance_id'] for p in images}),3)
        self.assertNotEqual(images[0]['mask_xref'],images[1]['mask_xref'])
        review=review_all(ex);out=self.root/'export';out.mkdir();lib=export_components(ex,review,self.root/'extract',out)
        self.assertEqual(len(verify_scene_assembly(assemble_scene(ex,lib,out))['layers']),3)

    def test_type3_transmits_original_cubic_paths_for_both_instances(self):
        ex,review,lib,out=self.pipeline(type3_pdf);scene=assemble_scene(ex,lib,out)
        proof=verify_scene_assembly(scene);glyph_count=0
        for layer in proof['layers']:
            root=ET.fromstring(scene['assets'][layer['asset_ref']]['svg'])
            for node in root.iter():
                if node.get('data-original-type3-char'):glyph_count+=1
                self.assertNotEqual(node.tag.rsplit('}',1)[-1],'circle')
        self.assertEqual(glyph_count,2)
        self.assertTrue(any('C100 700 400 650 550 50' in a['svg'] for a in scene['assets'].values()))

    def test_unsupported_type3_is_reported_without_silent_font_fallback(self):
        pdf=self.root/'source.pdf';type3_pdf(pdf,unsupported=True)
        ex,_=run_extraction(pdf,1,None,self.root/'extract');out=self.root/'export';out.mkdir()
        with self.assertRaisesRegex(ValueError,'TYPE3_CHARPROC_OPERATOR_UNSUPPORTED'):
            export_components(ex,review_all(ex),self.root/'extract',out)


if __name__=='__main__':unittest.main()
