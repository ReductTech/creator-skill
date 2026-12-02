"""Real PDF -> existing extraction -> vector comparator, with render controls."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from scripts.component_extraction.component_catalogue import analyse_vectors,compare_vectors
from scripts.component_extraction.component_grouper import VECTOR_TYPES
from scripts.component_extraction.run_extraction import run_extraction


FIXTURES=Path(__file__).with_name('fixtures')/'catalogue_pdf_semantics'


class PdfCatalogueSemanticsTests(unittest.TestCase):
    def extract(self,pdf,output):
        ex,_=run_extraction(pdf,1,None,output)
        lookup={p['primitive_id']:p for p in ex['primitives']}
        parts=[p for p in ex['primitives'] if p['element_type'] in VECTOR_TYPES]
        self.assertTrue(parts)
        return analyse_vectors(parts,ex,lookup)

    def pixels(self,pdf):
        with pymupdf.open(pdf) as doc:
            pix=doc[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False)
            return (pix.width,pix.height,pix.n),pix.samples

    def changed_pixels(self,a,b):
        size,a=self.pixels(a);other,b=self.pixels(b)
        self.assertEqual(size,other);self.assertEqual(size[2],3)
        return sum(a[i:i+3]!=b[i:i+3] for i in range(0,len(a),3))

    def test_real_pdf_open_stroke_is_not_closed_by_implicit_fill(self):
        a=FIXTURES/'open-stroke-A.pdf';b=FIXTURES/'open-stroke-B.pdf'
        self.assertGreater(self.changed_pixels(a,b),0)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);da=self.extract(a,root/'a');db=self.extract(b,root/'b')
            self.assertTrue(da['supported']);self.assertTrue(db['supported'])
            self.assertTrue(da['layers'][0]['contours'][0]['stroke_closed'])
            self.assertFalse(db['layers'][0]['contours'][0]['stroke_closed'])
            comparison=compare_vectors(da,db)
            self.assertFalse(comparison['equivalent'])
            self.assertEqual(comparison['reason'],'stroke_closure_differs')

    def test_real_pdf_mixed_nonzero_local_reversal_remains_unproven(self):
        a=FIXTURES/'curved-winding-A.pdf';b=FIXTURES/'curved-winding-B.pdf'
        self.assertGreater(self.changed_pixels(a,b),0)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);da=self.extract(a,root/'a');db=self.extract(b,root/'b')
            self.assertFalse(da['supported']);self.assertFalse(db['supported'])
            self.assertIn('Relative nonzero winding',da['reason'])
            self.assertFalse(compare_vectors(da,db)['equivalent'])

    def test_real_pdf_same_closed_stroke_after_translation_is_equivalent(self):
        original=FIXTURES/'open-stroke-A.pdf'
        with TemporaryDirectory() as tmp:
            root=Path(tmp);translated=root/'translated.pdf'
            with pymupdf.open(original) as doc:
                streams=doc[0].get_contents();self.assertEqual(len(streams),1)
                data=doc.xref_stream(streams[0])
                doc.update_stream(streams[0],b'q\n1 0 0 1 5 7 cm\n'+data+b'\nQ')
                doc.save(translated)
            a=self.extract(original,root/'a');b=self.extract(translated,root/'b')
            self.assertTrue(compare_vectors(a,b)['equivalent'])

    def test_real_pdf_evenodd_controls_keep_winding_independence(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);controls=[]
            for side in ('A','B'):
                target=root/(side+'.pdf')
                with pymupdf.open(FIXTURES/('curved-winding-'+side+'.pdf')) as doc:
                    streams=doc[0].get_contents();self.assertEqual(len(streams),1)
                    data=doc.xref_stream(streams[0]);self.assertTrue(data.rstrip().endswith(b' f'))
                    doc.update_stream(streams[0],data.rstrip()[:-1]+b'f*')
                    doc.save(target)
                controls.append(target)
            self.assertEqual(self.changed_pixels(*controls),0)
            a=self.extract(controls[0],root/'a-extract');b=self.extract(controls[1],root/'b-extract')
            self.assertTrue(compare_vectors(a,b)['equivalent'])


if __name__=='__main__':unittest.main()
