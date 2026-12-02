"""Real PDF controls for inferred layout gaps, actual spaces and glyph origins."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from xml.etree import ElementTree as ET

import pymupdf
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,NumberObject,ArrayObject,DecodedStreamObject

from scripts.component_extraction.tests.test_pdf_font_mapping import control_font
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.pdf_font_linkage import link_fonts,resolved_runs
from scripts.component_extraction.pdf_font_mapping import prepare_browser_fonts
from scripts.component_extraction.component_exporter import export_components
from scripts.visual_evaluation.coordinate_normalizer import affine

SVG='{http://www.w3.org/2000/svg}'


def ordinary_pdf(path,real_space=False):
    with pymupdf.open() as doc:
        page=doc.new_page(width=180,height=100)
        page.insert_font(fontname='Control',fontbuffer=control_font())
        page.insert_text((15,40),'A B' if real_space else 'A',fontname='Control',fontsize=14)
        if not real_space:page.insert_text((28,40),'B',fontname='Control',fontsize=14)
        doc.save(path)


def code_transport_pdf(path,multiple=False):
    font=TTFont(BytesIO(control_font()));order=font.getGlyphOrder()
    legacy=CmapSubtable.newSubtable(6);legacy.platformID=1;legacy.platEncID=0;legacy.language=0
    legacy.cmap={33:order[2],34:order[1]};font['cmap'].tables=[legacy]
    # A valid embedded subset may omit glyph names and Unicode metadata.
    # Retain only encoded cmap evidence, as required by this rendering control.
    del font['post']
    buffer=BytesIO();font.save(buffer)
    writer=PdfWriter();page=writer.add_blank_page(160,90)
    stream=DecodedStreamObject();stream.set_data(buffer.getvalue());file_ref=writer._add_object(stream)
    N=NameObject;I=NumberObject
    descriptor=writer._add_object(DictionaryObject({N('/Type'):N('/FontDescriptor'),N('/FontName'):N('/ControlSubset'),
        N('/Flags'):I(4),N('/FontBBox'):ArrayObject([I(0),I(-200),I(700),I(800)]),
        N('/ItalicAngle'):I(0),N('/Ascent'):I(800),N('/Descent'):I(-200),N('/CapHeight'):I(700),N('/StemV'):I(80),N('/FontFile2'):file_ref}))
    cmap=DecodedStreamObject();cmap.set_data(b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n'
        b'/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
        b'/CMapName /EmptyUnicode def /CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange\n'
        b'endcmap CMapName currentdict /CMap defineresource pop end end')
    font_ref=writer._add_object(DictionaryObject({N('/Type'):N('/Font'),N('/Subtype'):N('/TrueType'),N('/BaseFont'):N('/ControlSubset'),
        N('/FirstChar'):I(33),N('/LastChar'):I(34),N('/Widths'):ArrayObject([I(570),I(560)]),
        N('/FontDescriptor'):descriptor,N('/ToUnicode'):writer._add_object(cmap)}))
    page[N('/Resources')]=DictionaryObject({N('/Font'):DictionaryObject({N('/F1'):font_ref})})
    content=DecodedStreamObject();content.set_data(b'BT /F1 14 Tf 1 0 0 1 15 45 Tm ('+(b'!"' if multiple else b'!')+b') Tj ET')
    page[N('/Contents')]=writer._add_object(content)
    with path.open('wb') as f:writer.write(f)


def export_all(ex,root,folder='export'):
    spans=[p for p in ex['primitives'] if p['element_type']=='span']
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],
        'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in spans},
        'components':[{'component_id':'component-whitespace-control','component_type':'Label','name':'Control',
            'status':'confirmed','parent_id':None,'primitive_ids':[p['primitive_id'] for p in spans]}]}
    out=root/folder;out.mkdir();library=export_components(ex,review,root/'extract',out)
    entry=library['components'][0]
    return ET.parse(out/entry['svg']).getroot(),json.loads((out/entry['geometry']).read_text('utf-8'))


class PdfLayoutWhitespaceTests(unittest.TestCase):
    def fixture(self,root,real_space=False):
        ordinary_pdf(root/'source.pdf',real_space)
        ex,_=run_extraction(root/'source.pdf',1,None,root/'extract')
        return ex

    def test_real_pdf_inferred_space_is_nonpainting_without_font_or_glyph(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex=self.fixture(root)
            records=ex['font_linkage']['nonpainting_layout_characters'];self.assertEqual(len(records),1)
            lookup={p['primitive_id']:p for p in ex['primitives']};char=lookup[records[0]['character_primitive_id']]
            span=lookup[char['parent_id']]
            self.assertEqual(span['text_content'],' ');self.assertEqual(resolved_runs(span),[])
            self.assertEqual(char['source']['font_xrefs'],[]);self.assertNotIn('font_linkage',char['source'])
            self.assertTrue(char['source']['nonpainting_evidence']['absent_with_TEXT_INHIBIT_SPACES'])
            svg,_=export_all(ex,root)
            marker=next(n for n in svg.iter() if n.get('data-primitive-id')==span['primitive_id'])
            self.assertEqual(marker.tag,SVG+'g');self.assertEqual(marker.get('data-original-text'),' ')
            self.assertFalse(list(marker.iter(SVG+'text')))
            _,report=prepare_browser_fonts(ex,root/'extract',[p for p in ex['primitives'] if p['element_type']=='span'])
            self.assertNotIn(32,next(iter(report.values()))['required_codepoints'])

    def test_real_pdf_actual_space_keeps_its_font_and_glyph(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex=self.fixture(root,True)
            self.assertEqual(ex['font_linkage']['nonpainting_layout_characters'],[])
            char=next(p for p in ex['primitives'] if p['element_type']=='character' and p['text_content']==' ')
            self.assertEqual(char['source']['text_record_kind'],'original_pdf_text_character')
            self.assertEqual(len(char['source']['font_xrefs']),1)
            self.assertEqual(char['source']['font_linkage']['unicode'],32)
            svg,_=export_all(ex,root)
            self.assertIn('A B',[n.text for n in svg.iter(SVG+'text')])
            _,report=prepare_browser_fonts(ex,root/'extract',[p for p in ex['primitives'] if p['element_type']=='span'])
            self.assertIn(32,next(iter(report.values()))['required_codepoints'])

    def test_real_pdf_visible_character_without_origin_trace_still_fails(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex=self.fixture(root)
            char=next(p for p in ex['primitives'] if p['element_type']=='character' and p['text_content']=='B')
            char['origin_point'][0]+=9
            linked,_,_=link_fonts(ex)
            self.assertTrue(linked['font_linkage']['unresolved_spans'])
            with self.assertRaisesRegex(ValueError,'Unresolved PDF font linkage'):export_all(linked,root)

    def test_real_pdf_visible_character_cannot_be_relabelled_as_layout_space(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex=self.fixture(root);lookup={p['primitive_id']:p for p in ex['primitives']}
            char=next(p for p in ex['primitives'] if p['element_type']=='character' and p['text_content']=='B')
            char['text_content']=' ';char['source']['synthetic']=True
            lookup[char['parent_id']]['text_content']=' '
            linked,_,_=link_fonts(ex)
            self.assertTrue(linked['font_linkage']['unresolved_spans'])
            self.assertEqual(len(linked['font_linkage']['nonpainting_layout_characters']),1)
            with self.assertRaisesRegex(ValueError,'Unresolved PDF font linkage'):export_all(linked,root)

    def test_real_pdf_coalesced_legacy_span_preserves_later_character_origin(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex=self.fixture(root)
            spans=[p for p in ex['primitives'] if p['element_type']=='span'];first=spans[0]
            chars=[p for p in ex['primitives'] if p['element_type']=='character']
            original_b=list(chars[-1]['origin_point'])
            first['text_content']=''.join(c['text_content'] for c in chars)
            first['bbox']=[min(c['bbox'][i] for c in chars) for i in (0,1)]+[max(c['bbox'][i] for c in chars) for i in (2,3)]
            first['figure_coordinates']['bbox']=first['bbox']
            for c in chars:c['parent_id']=first['primitive_id']
            ex['primitives']=[p for p in ex['primitives'] if p not in spans[1:]]
            linked,_,_=link_fonts(ex);self.assertFalse(linked['font_linkage']['unresolved_spans'])
            svg,geometry=export_all(linked,root)
            texts=list(svg.iter(SVG+'text'));self.assertEqual([n.text for n in texts],['A','B'])
            node=texts[1];matrix=[float(n) for n in node.get('transform')[7:-1].split()]
            actual=affine([float(node.get('x')),float(node.get('y'))],matrix)
            expected=affine(original_b,geometry['page_to_component_matrix'])
            for a,b in zip(actual,expected):self.assertAlmostEqual(a,b,places=7)
            parent=next(n for n in svg.iter() if n.get('data-primitive-id')==first['primitive_id'])
            self.assertEqual(parent.get('data-original-text'),'A B')

    def test_real_pdf_empty_unicode_map_uses_proven_character_code_transport(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);code_transport_pdf(root/'source.pdf')
            ex,_=run_extraction(root/'source.pdf',1,None,root/'extract')
            spans=[p for p in ex['primitives'] if p['element_type']=='span']
            _,report=prepare_browser_fonts(ex,root/'extract',spans)
            row=next(iter(report.values()))
            self.assertEqual(row['status'],'pdf_character_code_rendering_map')
            self.assertFalse(row['semantic_unicode_recovered'])
            self.assertTrue(all(row['glyph_and_metric_checks'].values()))
            proof=row['verified_mapping']['evidence'][0]['character_code_transport']
            self.assertEqual(proof['pdf_character_code'],33)
            self.assertEqual(proof['original_encoded_cmap'][0]['glyph_id'],2)
            export_all(ex,root)

    def test_real_pdf_unsupported_character_code_transport_still_fails(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);code_transport_pdf(root/'source.pdf',multiple=True)
            ex,_=run_extraction(root/'source.pdf',1,None,root/'extract')
            spans=[p for p in ex['primitives'] if p['element_type']=='span']
            with self.assertRaisesRegex(ValueError,'lack agreement'):prepare_browser_fonts(ex,root/'extract',spans)


if __name__=='__main__':unittest.main()
