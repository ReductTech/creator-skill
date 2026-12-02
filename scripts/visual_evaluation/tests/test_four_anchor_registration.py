import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from scripts.visual_evaluation.four_anchor_registration import register
from scripts.visual_evaluation.run_four_anchor_registration import run
from scripts.visual_evaluation.tests.test_automatic_registration import pair

CONFIG=json.loads(Path(__file__).parents[1].joinpath("four_anchor_config.json").read_text())


def rows():
    result=[]
    for i,p in enumerate(((10,10),(90,10),(10,90),(90,90))):
        v=pair(i,p,[(p[0]+30)/.4,(p[1]-7)/.4])
        v["source_type"]="labeled_frame"
        result.append(v)
    return result


class FourAnchorTests(unittest.TestCase):
    def test_four_equal_weight_and_repeatability(self):
        a=register({"pairs":rows()},[0,0,100,100],[75,-17.5,325,232.5],CONFIG)
        b=register({"pairs":rows()},[0,0,100,100],[75,-17.5,325,232.5],CONFIG)
        self.assertEqual(a,b)
        self.assertEqual(a["status"],"reliable")
        self.assertEqual(len(a["adopted_pair_ids"]),4)
        for v,expected in zip(a["matrix"],(.4,0,0,.4,-30,7)):self.assertAlmostEqual(v,expected)

    def test_no_three_point_fallback_and_no_uncertain_anchor(self):
        r=rows();r[0]["candidate_status"]="uncertain"
        a=register({"pairs":r},[0,0,100,100],[75,-17.5,325,232.5],CONFIG)
        self.assertEqual(a["status"],"insufficient_registration_evidence")
        self.assertIsNone(a["matrix"])

    def test_local_anchor_error_is_kept_equal_weight(self):
        r=rows();r[-1]["target_center_css_px"][0]+=20
        a=register({"pairs":r},[0,0,100,100],[75,-17.5,345,232.5],CONFIG)
        self.assertEqual(len(a["adopted_pair_ids"]),4)
        self.assertGreater(a["four_point_rms_pt"],1)
        self.assertTrue(all(v["use_status"]=="four_equal_weight_fit" for v in r))

    def test_real_public_pipeline_and_asset_failure(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);pdf=root/"paper.pdf";html=root/"test.html"
            nodes=[]
            with pymupdf.open() as doc:
                page=doc.new_page(width=300,height=200)
                for col,x in enumerate((20,150)):
                    for rank,y in enumerate((10,44,78)):
                        label=f"{chr(65+col)}{rank+1}"
                        page.draw_rect(pymupdf.Rect(x+30,y+40,x+55,y+52),color=(0,0,0),fill=(.8,.9,.9))
                        page.insert_text((x+34,y+49),label,fontsize=6)
                        nodes.extend((f'<rect x="{x}" y="{y}" width="25" height="12" stroke="black" fill="#cce5e5"/>',
                                      f'<text x="{x+4}" y="{y+9}" font-family="Arial" font-size="6">{label}</text>'))
                doc.save(pdf)
            text='<html><body style="margin:0"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" width="400" height="200">'+''.join(nodes)+'</svg></body></html>'
            html.write_text(text)
            r=run(pdf,1,(30,40,230,140),html,root/"normal")
            self.assertEqual(r["status"],"reliable")
            self.assertEqual(len(r["adopted_pair_ids"]),4)
            self.assertEqual(r["render_mode"],"svg_final_grid")
            self.assertEqual(r["pixel_evaluation"]["render_mode"],"svg_final_grid")
            for v,e in zip(r["matrix"],(.5,0,0,.5,0,0)):self.assertAlmostEqual(v,e,places=5)
            self.assertTrue((root/"normal/comparison.png").is_file())
            # External HTML overlapping the selected SVG must not be silently omitted.
            html.write_text(text.replace("</body>",'<div style="position:absolute;left:30px;top:20px">Outside SVG</div></body>'))
            unsupported=run(pdf,1,(30,40,230,140),html,root/"external")
            self.assertEqual(unsupported["status"],"invalid_render")
            self.assertIsNone(unsupported["pixel_evaluation"])
            html.write_text(text)
            legacy=run(pdf,1,(30,40,230,140),html,root/"legacy",render_mode="legacy_snapshot")
            self.assertEqual(legacy["pixel_evaluation"]["render_mode"],"legacy_snapshot")
            # Same directory path; actual decoder must reject a missing resource.
            html.write_text(text.replace("</svg>",'<image href="missing-resource.png" width="5" height="5"/></svg>'))
            bad=run(pdf,1,(30,40,230,140),html,root/"bad")
            self.assertEqual(bad["status"],"invalid_render")
            self.assertIsNone(bad["pixel_evaluation"])

