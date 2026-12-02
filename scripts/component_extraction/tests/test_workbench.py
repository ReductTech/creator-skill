import json
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pymupdf

from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_workbench import make_review,export_selected,replay


class ComponentWorkbenchTests(unittest.TestCase):
    def test_structured_review_records_no_visual_input(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'input.pdf'
            with pymupdf.open() as d:
                p=d.new_page(width=100,height=100);p.draw_rect((10,10,70,40));d.save(pdf)
            ex,group=run_extraction(pdf,1,None,root/'extract')
            p=next(p for p in ex['primitives'] if p['score_eligible'])
            plan={'source_sha256':ex['source']['sha256'],'figure_id':ex['source']['figure_id'],
                'components':[{'key':'structured','primitive_ids':[p['primitive_id']],'status':'confirmed',
                    'decision_method':'agent_structured','visual_input_used':False,'evidence':['Original PDF rectangle and coordinates; semantics pending human review']}]}
            decisions=root/'decisions.json';decisions.write_text(json.dumps(plan),encoding='utf-8')
            args=Namespace(primitives=root/'extract/primitives.json',candidates=root/'extract/candidates.json',decisions=decisions,existing_review=None,output=root/'review')
            result=make_review(args)
            saved=json.loads((root/'review/component-review.json').read_text('utf-8'))
            record=next(c for c in saved['components'] if c['component_id']==result['resolved_component_ids']['structured'])
            self.assertFalse(record['visual_input_used']);self.assertEqual(record['decision_method'],'agent_structured')
            plan['components'][0]['visual_input_used']=True;decisions.write_text(json.dumps(plan),encoding='utf-8');args.output=root/'invalid'
            with self.assertRaisesRegex(ValueError,'visual_input_used'):make_review(args)

    def test_explicit_review_ownership_and_nested_selective_export(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/"input.pdf"
            with pymupdf.open() as d:
                p=d.new_page(width=160,height=100)
                for x,label in ((15,"A"),(95,"B")):
                    p.draw_rect((x,20,x+40,45),color=(0,0,0),fill=(.8,.9,.9))
                    p.insert_text((x+12,36),label,fontsize=8)
                d.save(pdf)
            ex,group=run_extraction(pdf,1,None,root/"extract")
            blocks=[c for c in group["components"] if c["component_type"]=="Block"]
            self.assertEqual(len(blocks),2)
            entries=[{"key":"panel","component_type":"Diagram Group","name":"Panel","primitive_ids":[],"status":"confirmed",
                       "decision_method":"agent_visual","evidence":["Controlled synthetic input, two known blocks"]}]
            entries.extend({"key":"child"+str(i),"candidate_id":c["component_id"],"parent_key":"panel","status":"confirmed",
                            "decision_method":"agent_visual","evidence":["Controlled original rectangle and label"]} for i,c in enumerate(blocks))
            plan={"source_sha256":ex["source"]["sha256"],"figure_id":ex["source"]["figure_id"],"components":entries}
            decisions=root/"decisions.json";decisions.write_text(json.dumps(plan),encoding="utf-8")
            args=Namespace(primitives=root/"extract/primitives.json",candidates=root/"extract/candidates.json",decisions=decisions,existing_review=None,output=root/"review")
            result=make_review(args);review=root/"review/component-review.json"
            data=json.loads(review.read_text(encoding="utf-8"));panel=next(c for c in data["components"] if c["component_id"]==result["resolved_component_ids"]["panel"])
            self.assertEqual(len(panel["child_ids"]),2);self.assertEqual(panel["primitive_ids"],[])
            selected=Namespace(primitives=args.primitives,review=review,component_id=[panel["component_id"]],output=root/"library")
            exported=export_selected(selected);self.assertEqual(exported["exported"],3)
            replay(Namespace(primitives=args.primitives,review=review,output=root/"replay"))
            self.assertTrue(json.loads((root/"replay/replay.json").read_text())["order_unchanged"])
            old=review.read_bytes()
            plan["components"]=[{"key":"replacement","component_type":"Block","primitive_ids":blocks[0]["primitive_ids"],
                "status":"confirmed","decision_method":"agent_visual","evidence":["Explicit controlled replacement"]}]
            decisions.write_text(json.dumps(plan),encoding="utf-8")
            args.existing_review=review;args.output=root/"conflict"
            with self.assertRaisesRegex(ValueError,"confirmed"):make_review(args)
            self.assertEqual(old,review.read_bytes())
            plan["replace_component_ids"]=[blocks[0]["component_id"]]
            decisions.write_text(json.dumps(plan),encoding="utf-8")
            result=make_review(args)
            self.assertTrue((root/"conflict/component-review.json").is_file())
            changed=json.loads((root/"conflict/component-review.json").read_text(encoding="utf-8"))
            parent=next(c for c in changed["components"] if c["component_id"]==panel["component_id"])
            self.assertEqual(parent["status"],"proposed")

    def test_confirmed_requires_recorded_judgment(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/"input.pdf"
            with pymupdf.open() as d:
                p=d.new_page(width=160,height=100);p.draw_rect((10,10,70,40));p.insert_text((20,30),"Box",fontsize=8);d.save(pdf)
            ex,group=run_extraction(pdf,1,None,root/"extract")
            block=next(c for c in group["components"] if c["component_type"]=="Block")
            plan={"source_sha256":ex["source"]["sha256"],"figure_id":ex["source"]["figure_id"],
                  "components":[{"candidate_id":block["component_id"],"status":"confirmed"}]}
            dec=root/"plan.json";dec.write_text(json.dumps(plan),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"confirmed"):
                make_review(Namespace(primitives=root/"extract/primitives.json",candidates=root/"extract/candidates.json",decisions=dec,existing_review=None,output=root/"review"))

