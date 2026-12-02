"""D03: literal PDF close operators versus real open/closed stroke paint."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,shutil,unittest
import numpy as np
import pymupdf
from scipy.ndimage import binary_erosion
from test_vector_viewport_fix import fixture,VectorViewportPdfTests
from scripts.component_extraction.pdf_path_closure import subpaths,attach_closure

class D03ClosureStateTests(unittest.TestCase):
    def test_equal_endpoints_do_not_close_a_subpath(self):
        p=subpaths({'items':[['l',[0,0],[10,0]],['l',[10,0],[0,0]]],'closePath':False})
        self.assertEqual([x['closed'] for x in p],[False])
    def test_unrelated_normalized_geometry_is_refused(self):
        drawing={'items':[['l',[0,0],[10,0]]],'closePath':False}
        source={'source':{'raw_operator_ids':['op']}}
        index={'op':{'operator':'S','basis':'test','subpaths':[{'items':[['l',[1000,0],[1010,0]]],'closed':True,'close_operator_ids':['h']}]}}
        with self.assertRaisesRegex(ValueError,'does not match'):attach_closure(drawing,source,index)

@unittest.skipUnless(shutil.which('pdftoppm'),'Independent Poppler required')
class D03PaintTests(unittest.TestCase):
    setUpClass=classmethod(VectorViewportPdfTests.setUpClass.__func__)
    tearDownClass=classmethod(VectorViewportPdfTests.tearDownClass.__func__)
    setUp=VectorViewportPdfTests.setUp
    render=VectorViewportPdfTests.render
    reference=VectorViewportPdfTests.reference
    def compare(self,content,expected_states,name='sample'):
        folder=self.root/name;folder.mkdir();pdf,ex,entry,out=fixture(folder,content);p=self.reference(pdf)
        with pymupdf.open(pdf) as doc:q=np.asarray(__import__('PIL').Image.frombytes('RGB',(960,720),doc[0].get_pixmap(matrix=pymupdf.Matrix(4,4),alpha=False).samples))
        geometry=json.loads((out/entry['geometry']).read_bytes());proof=geometry['primitives'][0]['subpath_closure'];self.assertEqual(proof['closed'],expected_states)
        black=binary_erosion((p.max(2)<16)&(q.max(2)<16),iterations=2)
        white=binary_erosion((p.min(2)>239)&(q.min(2)>239),iterations=2)
        for image in [False,True]:
            actual=self.render(entry,out,image)
            self.assertEqual(int((black&(actual.min(2)>200)).sum()),0,(name,image,'missing real stroke'))
            self.assertEqual(int((white&(actual.max(2)<32)).sum()),0,(name,image,'extra stroke/join'))
        return p,q,entry,out
    def test_open_return_start_preserves_actual_butt_endpoints(self):
        p,q,e,out=self.compare('0 0 0 RG 12 w 0 J 0 j 50 40 m 140 140 l 210 40 l 50 40 l S',[False])
        for image in [False,True]:self.assertEqual(self.render(e,out,image)[568,172].tolist(),[255,255,255])
    def test_both_closed_subpaths_keep_their_first_join(self):
        p,q,e,out=self.compare('0 0 0 RG 10 w 0 J 0 j 35 40 m 80 140 l 125 40 l h 150 40 m 200 140 l 220 40 l h S',[True,True])
        for image in [False,True]:self.assertEqual(self.render(e,out,image)[567,128].tolist(),[0,0,0])
    def test_open_return_round_and_square_caps(self):
        for cap in [1,2]:
            with self.subTest(cap=cap):self.compare(f'0 0 0 RG 12 w {cap} J 0 j 50 40 m 140 140 l 210 40 l 50 40 l S',[False],str(cap))
    def test_same_point_moveto_is_a_separate_subpath(self):
        self.compare('0 0 0 RG 10 w 0 J 0 j 35 40 m 80 140 l 125 40 l h 35 40 m 35 140 l S',[True,False])
    def test_h_then_line_retains_closed_join_and_new_open_extension(self):
        self.compare('0 0 0 RG 10 w 0 J 0 j 35 40 m 80 140 l 125 40 l h 35 140 l S',[True,False])
    def test_open_rectangle_optimization_cannot_invent_closepath(self):
        self.compare('0 0 0 RG 12 w 0 J 0 j 35 40 m 150 40 l 150 130 l 35 130 l 35 40 l S',[False])
    def test_close_paint_operators_close_only_current_subpath(self):
        for paint in ['S','s','B','b','B*','b*']:
            with self.subTest(paint=paint):
                self.compare('0 0 0 RG 0 0 0 rg 10 w 0 J 0 j 35 40 m 80 140 l 125 40 l 35 40 l 150 40 m 200 140 l 220 40 l '+paint,[False,paint in ['s','b','b*']],str(ord(paint[0]))+'-'+paint.replace('*','star'))

del VectorViewportPdfTests  # Avoid rediscovering imported D01/D02 tests twice.
if __name__=='__main__':unittest.main(verbosity=2)
