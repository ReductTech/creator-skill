import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from scripts.visual_evaluation.automatic_registration import build_candidates, estimate_registration
from scripts.visual_evaluation.coordinate_normalizer import normalize_report
from scripts.visual_evaluation.tests.test_matching import element
from scripts.visual_evaluation.run_auto_registration import run_auto_registration

CONFIG=json.loads(Path(__file__).parents[1].joinpath("registration_config.json").read_text())


def pair(key, p, q):
    return {"pair_id":str(key),"source_object_id":"p"+str(key),"target_object_id":"h"+str(key),
            "source_figure_center_pt":list(p),"target_center_css_px":list(q),
            "candidate_status":"reliable","confidence":1}


def candidates(rows):
    return {"pairs":rows}


class AutomaticRegistrationTests(unittest.TestCase):
    def test_public_pipeline_with_nonzero_pdf_crop_and_unfamiliar_labels(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            pdf=root/"paper.pdf"
            svg=root/"figure.svg"
            nodes=[]
            with pymupdf.open() as document:
                page=document.new_page(width=300,height=200)
                for column,x in enumerate((20,150)):
                    for index,y in enumerate((10,44,78)):
                        text=f"{chr(65+column)}{index+1}"
                        page.draw_rect(pymupdf.Rect(x+30,y+40,x+55,y+52),color=(0,0,0),fill=(.8,.9,.9))
                        page.insert_text((x+34,y+49),text,fontsize=6)
                        nodes.extend((f'<rect x="{x}" y="{y}" width="25" height="12" stroke="black" fill="#cce5e5"/>',
                                      f'<text x="{x+4}" y="{y+9}" font-family="Arial" font-size="6">{text}</text>'))
                document.save(pdf)
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" width="400" height="200">'+
                           ''.join(nodes)+'</svg>',encoding="utf-8")
            result=run_auto_registration(pdf,1,(30,40,230,140),svg,root/"run")
            self.assertEqual(result["status"],"reliable")
            self.assertEqual(len(result["adopted_pair_ids"]),6)
            for actual,expected in zip(result["matrix"],(.5,0,0,.5,0,0)):
                self.assertAlmostEqual(actual,expected,places=5)
            self.assertIsNotNone(result["pixel_evaluation"]["score"])
            self.assertTrue((root/"run/registration-report.md").is_file())
            self.assertTrue((root/"run/heatmap.png").is_file())

    def test_known_isotropic_transform_outlier_and_repeat(self):
        points=[(10,10),(50,10),(90,10),(10,50),(50,50),(90,50),(10,90),(50,90),(90,90)]
        rows=[pair(i,p,[(p[0]+30)/.4,(p[1]-7)/.4]) for i,p in enumerate(points)]
        rows[4]["target_center_css_px"][0]+=40
        left=estimate_registration(candidates(rows),100,100,CONFIG)
        right=estimate_registration(candidates(json.loads(json.dumps(rows))),100,100,CONFIG)
        self.assertEqual(left,right)
        self.assertEqual(left["status"],"reliable")
        for actual,expected in zip(left["matrix"],(.4,0,0,.4,-30,7)):
            self.assertAlmostEqual(actual,expected,places=10)
        self.assertEqual(rows[4]["use_status"],"ransac_outlier")
        self.assertAlmostEqual(rows[4]["offset_pt"][0],16)
        self.assertEqual(len(left["adopted_pair_ids"]),8)

    def test_insufficient_support_needs_confirmation(self):
        result=estimate_registration(candidates([pair("only",[10,10],[20,20])]),100,100,CONFIG)
        self.assertEqual(result["status"],"registration_pending_verification")
        self.assertIsNone(result["matrix"])

    def test_two_similarly_supported_transforms_are_rejected(self):
        positions=[(10,10),(50,10),(90,10),(10,90),(50,90),(90,90)]
        rows=[pair("a"+str(i),p,p) for i,p in enumerate(positions)]
        rows.extend(pair("b"+str(i),p,[p[0]+18,p[1]+14]) for i,p in enumerate(positions))
        result=estimate_registration(candidates(rows),100,100,CONFIG)
        self.assertEqual(result["status"],"registration_pending_verification")
        self.assertIn("multiple_plausible_transforms",result["reasons"])

    def test_manual_pair_confirmation_and_duplicate_objects(self):
        rows=[pair("a",[10,10],[40,20]),pair("b",[90,90],[200,180])]
        result=estimate_registration(candidates(rows),100,100,CONFIG,confirmed_ids=["a","b"])
        self.assertEqual(result["status"],"manually_confirmed")
        self.assertEqual(result["matrix"],[.5,0.,0.,.5,-10.,0.])
        rows[1]["target_object_id"]=rows[0]["target_object_id"]
        with self.assertRaisesRegex(ValueError,"one-to-one"):
            estimate_registration(candidates(rows),100,100,CONFIG,confirmed_ids=["a","b"])

    def test_unequal_repeated_labels_preserve_candidates(self):
        def doc(count,prefix):
            items=[]
            for i in range(count):
                y=10+i*18
                items.append(element(prefix+"f"+str(i),"rect",[15,y,45,y+10],stroke=[0,0,0],fill=[.8,.9,.9]))
                items.append(element(prefix+"t"+str(i),"span",[20,y+2,40,y+8],text_content="Repeat"))
            return normalize_report({"figure":{"bbox":[0,0,100,100]},"coordinate_space":{},"elements":items})
        left=doc(3,"p");right=doc(4,"h")
        result=build_candidates(left,right,{"matches":[]},CONFIG)
        self.assertEqual(len(result["pairs"]),12)
        self.assertTrue(all(p["candidate_status"]=="uncertain" for p in result["pairs"]))
