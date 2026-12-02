"""Controlled PDF evidence, nonalphabetic GIDs, refusal cases and healthy-font checks."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import re

import pymupdf
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

from scripts.component_extraction.pdf_font_mapping import prepare_browser_fonts,add_unicode_cmap,compare_sfnt_geometry
from scripts.component_extraction.run_extraction import run_extraction


def control_font():
    builder=FontBuilder(1000,isTTF=True)
    order=['.notdef','letterB','letterA','space']  # Deliberately not Unicode/alphabet order.
    builder.setupGlyphOrder(order);glyphs={}
    for i,name in enumerate(order):
        pen=TTGlyphPen(None)
        if name!='space':
            pen.moveTo((20,0));pen.lineTo((420+40*i,0));pen.lineTo((100+50*i,700));pen.closePath()
        glyphs[name]=pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({n:(550+10*i,20 if n!='space' else 0) for i,n in enumerate(order)})
    builder.setupHorizontalHeader(ascent=800,descent=-200)
    builder.setupCharacterMap({66:'letterB',65:'letterA',32:'space'})
    builder.setupNameTable({'familyName':'ControlSubset','styleName':'','uniqueFontIdentifier':'ControlSubset','fullName':'ControlSubset','psName':'ControlSubset'})
    builder.setupOS2(sTypoAscender=800,sTypoDescender=-200,usWinAscent=800,usWinDescent=200)
    builder.setupPost();builder.setupMaxp()
    stream=BytesIO();builder.save(stream);return stream.getvalue()


class PdfFontMappingTests(unittest.TestCase):
    def fixture(self,root,missing=False,missing_metadata=False):
        pdf=root/'source.pdf'
        with pymupdf.open() as doc:
            page=doc.new_page(width=160,height=100)
            page.insert_font(fontname='ControlFace',fontbuffer=control_font())
            page.insert_text((15,40),'ABA B',fontname='ControlFace',fontsize=14)
            if missing:
                xref=page.get_fonts()[0][0]
                raw=doc.extract_font(xref)[3];font=TTFont(BytesIO(raw))
                legacy=CmapSubtable.newSubtable(6);legacy.platformID=1;legacy.platEncID=0;legacy.language=0
                order=font.getGlyphOrder();legacy.cmap={i:n for i,n in enumerate(order) if i}
                font['cmap'].tables=[legacy]
                if missing_metadata:
                    for tag in ('OS/2','post'):
                        if tag in font:del font[tag]
                stream=BytesIO();font.save(stream)
                desc=int(re.findall(r'\d+',doc.xref_get_key(xref,'DescendantFonts')[1])[0])
                descriptor=int(doc.xref_get_key(desc,'FontDescriptor')[1].split()[0])
                file_xref=int(doc.xref_get_key(descriptor,'FontFile2')[1].split()[0])
                doc.update_stream(file_xref,stream.getvalue())
            doc.save(pdf)
        ex,_=run_extraction(pdf,1,None,root/'extract')
        spans=[p for p in ex['primitives'] if p['element_type']=='span']
        return ex,spans

    def test_healthy_unicode_font_bytes_are_not_rewritten(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex,spans=self.fixture(root)
            prepared,report=prepare_browser_fonts(ex,root/'extract',spans)
            self.assertEqual(len(prepared),1)
            ident=next(iter(prepared));font=ex['fonts'][str(ident)]
            self.assertIsNone(prepared[ident]['derived_asset'])
            self.assertEqual(prepared[ident]['data'],(root/'extract'/font['asset']).read_bytes())
            self.assertEqual(report[str(ident)]['status'],'original_unicode_font')

    def test_pdf_mapping_keeps_non_alphabetic_actual_gids(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex,spans=self.fixture(root,missing=True)
            prepared,report=prepare_browser_fonts(ex,root/'extract',spans)
            row=next(iter(report.values()));mapping={r['unicode']:r['glyph_id'] for r in row['verified_mapping']['mapping']}
            self.assertEqual(mapping[ord('A')],2);self.assertEqual(mapping[ord('B')],1)
            self.assertTrue(all(row['glyph_and_metric_checks'].values()))
            self.assertEqual(row['status'],'unicode_mapping_recovered')
            self.assertTrue(next(iter(prepared.values()))['derived_asset'])

    def test_missing_original_pdf_is_a_failure_not_substitution(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex,spans=self.fixture(root,missing=True)
            (root/'source.pdf').unlink()
            with self.assertRaisesRegex(ValueError,'no system substitution'):
                prepare_browser_fonts(ex,root/'extract',spans)

    def test_missing_browser_tables_are_added_without_changing_glyph_metrics(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex,spans=self.fixture(root,missing=True,missing_metadata=True)
            _,report=prepare_browser_fonts(ex,root/'extract',spans)
            row=next(iter(report.values()))
            self.assertEqual(set(row['added_browser_tables']),{'OS/2','post'})
            self.assertTrue(all(row['glyph_and_metric_checks'].values()))

    def test_untraceable_visible_character_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);ex,spans=self.fixture(root,missing=True)
            ex=deepcopy(ex)
            char=next(c for c in ex['primitives'] if c['element_type']=='character' and c['text_content']=='A')
            char['origin_point'][0]+=12
            with self.assertRaisesRegex(ValueError,'glyph trace'):
                prepare_browser_fonts(ex,root/'extract',spans)

    def test_conflicting_and_out_of_range_mapping_is_rejected(self):
        original=control_font()
        for mapping in ({65:1},{65:99},{65:0},{0xfffd:2}):
            with self.subTest(mapping=mapping),self.assertRaises(ValueError):
                add_unicode_cmap(original,mapping)

    def test_audit_detects_changed_advance_width(self):
        original=control_font();font=TTFont(BytesIO(original))
        name=font.getGlyphOrder()[2];advance,left=font['hmtx'][name];font['hmtx'][name]=(advance+10,left)
        stream=BytesIO();font.save(stream)
        self.assertFalse(compare_sfnt_geometry(original,stream.getvalue())['hmtx_by_gid'])


if __name__=='__main__':unittest.main()
