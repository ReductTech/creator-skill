"""Scoped font identity, repeated Forms and mixed-font span compatibility."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pymupdf
from fontTools.ttLib import TTFont
from scripts.component_extraction.tests.test_pdf_font_mapping import control_font
from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.pdf_font_mapping import prepare_browser_fonts
from scripts.component_extraction.component_exporter import export_components
from scripts.component_extraction.pdf_font_linkage import link_fonts


def other_same_name_font():
    font=TTFont(BytesIO(control_font()))
    # Same family/PostScript name, different actual glyph mapping and font object.
    for cmap in font['cmap'].tables:
        if cmap.isUnicode():cmap.cmap[65],cmap.cmap[66]=cmap.cmap[66],cmap.cmap[65]
    buf=BytesIO();font.save(buf);return buf.getvalue()


class FontLinkageTests(unittest.TestCase):
    def test_graphics_state_font_restore_and_extgstate_selection(self):
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject,NameObject,ArrayObject,NumberObject,DecodedStreamObject
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'state.pdf';writer=PdfWriter();page=writer.add_blank_page(220,90)
            def font(name):return writer._add_object(DictionaryObject({NameObject('/Type'):NameObject('/Font'),
                NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject(name)}))
            a,b=font('/Helvetica'),font('/Courier')
            page[NameObject('/Resources')]=DictionaryObject({
                NameObject('/Font'):DictionaryObject({NameObject('/F1'):a,NameObject('/F2'):b}),
                NameObject('/ExtGState'):DictionaryObject({NameObject('/GS1'):DictionaryObject({NameObject('/Font'):ArrayObject([b,NumberObject(12)])})})})
            stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 1 0 0 1 15 45 Tm (A) Tj q /F2 12 Tf (B) Tj Q (A) Tj /GS1 gs (B) Tj ET')
            page[NameObject('/Contents')]=writer._add_object(stream)
            with pdf.open('wb') as handle:writer.write(handle)
            ex,_=run_extraction(pdf,1,None,root/'extract')
            chars=[p for p in ex['primitives'] if p['element_type']=='character' and p['text_content'].strip()]
            self.assertEqual([c['source']['font_xrefs'] for c in chars],[[a.idnum],[b.idnum],[a.idnum],[b.idnum]])
            self.assertEqual(chars[-1]['source']['font_linkage']['selection_operator'],'gs')

    def test_empty_page_has_no_font_associations(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'blank.pdf'
            with pymupdf.open() as doc:doc.new_page(width=100,height=100);doc.save(pdf)
            ex,_=run_extraction(pdf,1,None,root/'extract')
            self.assertEqual(ex['font_linkage']['resolved_spans'],0)
            self.assertFalse(ex['font_linkage']['unresolved_spans'])

    def test_same_face_multiple_objects_and_mixed_span(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'mixed.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=180,height=100)
                a=page.insert_font(fontname='First',fontbuffer=control_font())
                second=TTFont(BytesIO(other_same_name_font()))
                for record in second['name'].names:
                    if record.nameID in (1,4,6):
                        record.string='SecondInternal'.encode(record.getEncoding())
                buf=BytesIO();second.save(buf)
                b=page.insert_font(fontname='Second',fontbuffer=buf.getvalue())
                self.assertNotEqual(a,b)
                doc.xref_set_key(b,'BaseFont',doc.xref_get_key(a,'BaseFont')[1])
                page.insert_text((15,40),'A',fontname='First',fontsize=14)
                page.insert_text((23,40),'B',fontname='Second',fontsize=14)
                doc.save(pdf)
            ex,_=run_extraction(pdf,1,None,root/'extract')
            self.assertFalse(ex['font_linkage']['unresolved_spans'])
            chars=[p for p in ex['primitives'] if p['element_type']=='character']
            self.assertEqual([c['source']['font_xrefs'] for c in chars],[[a],[b]])
            spans=[p for p in ex['primitives'] if p['element_type']=='span']
            # Simulate a frozen legacy span which coalesced same-family text.
            if len(spans)==2:
                first,second=spans
                first['text_content']+=second['text_content']
                for char in chars:
                    if char['parent_id']==second['primitive_id']:char['parent_id']=first['primitive_id']
                ex['primitives'].remove(second)
                ex,_,_=link_fonts(ex)
                spans=[p for p in ex['primitives'] if p['element_type']=='span']
            self.assertEqual(len(spans),1)
            self.assertEqual([r['font_xref'] for r in spans[0]['font_runs']],[a,b])
            prepared,_=prepare_browser_fonts(ex,root/'extract',spans)
            self.assertEqual(set(prepared),{a,b})
            review={'schema_version':1,'figure_id':ex['source']['figure_id'],
                'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives'] if p['score_eligible']},
                'components':[{'component_id':'component-linkage-mixed','component_type':'Label',
                    'name':'Mixed','primitive_ids':[p['primitive_id'] for p in spans],
                    'parent_id':None,'status':'confirmed'}]}
            out=root/'export';out.mkdir()
            library=export_components(ex,review,root/'extract',out)
            self.assertEqual(len(library['components'][0]['font_bindings']),2)
            from xml.etree import ElementTree as ET
            svg=ET.parse(out/library['components'][0]['svg']).getroot()
            texts=svg.findall('.//{http://www.w3.org/2000/svg}text')
            self.assertEqual([x.text for x in texts],['A','B'])

    def test_same_resource_name_in_distinct_and_repeated_forms(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            sources=[]
            for i,buffer in enumerate([control_font(),other_same_name_font()]):
                doc=pymupdf.open();page=doc.new_page(width=80,height=60)
                page.insert_font(fontname='SameResource',fontbuffer=buffer)
                page.insert_text((10,30),'AB',fontname='SameResource',fontsize=12)
                sources.append(doc)
            pdf=root/'forms.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=240,height=60)
                for i,source in enumerate([sources[0],sources[1],sources[0]]):
                    page.show_pdf_page(pymupdf.Rect(i*80,0,(i+1)*80,60),source,0)
                doc.save(pdf)
            ex,_=run_extraction(pdf,1,None,root/'extract')
            spans=[p for p in ex['primitives'] if p['element_type']=='span']
            runs=[r for p in spans for r in p['font_runs']]
            self.assertFalse(ex['font_linkage']['unresolved_spans'])
            self.assertEqual([r['resource_name'] for r in runs],['/SameResource']*3)
            self.assertNotEqual(runs[0]['font_xref'],runs[1]['font_xref'])
            self.assertEqual(runs[0]['font_xref'],runs[2]['font_xref'])
            self.assertEqual(len({r['resource_scope']['owner']['instance_id'] for r in runs}),3)
            self.assertEqual(len({r['operation_ids'][0] for r in runs}),3)
            for source in sources:source.close()

    def test_unresolved_linkage_refuses_to_prepare_instead_of_first_candidate(self):
        with self.assertRaisesRegex(ValueError,'proven single font'):
            prepare_browser_fonts({},'.',[{'primitive_id':'span-test','source':{'font_xrefs':[101,102]},'text_content':'A'}])


if __name__=='__main__':unittest.main()
