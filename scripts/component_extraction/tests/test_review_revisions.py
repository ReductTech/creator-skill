"""Controlled regression checks for review protection and final export auditing."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_workbench import make_review, export_selected
from scripts.component_extraction.component_quality_validation import audit_status, check_export_files


class ReviewRevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        pdf = self.root/'source.pdf'
        with pymupdf.open() as doc:
            page = doc.new_page(width=160, height=100)
            for x, label in ((15, 'A'), (95, 'B')):
                page.draw_rect((x,20,x+40,45), fill=(.8,.9,.9))
                page.insert_text((x+12,36), label, fontsize=8)
            doc.save(pdf)
        self.ex, self.candidates = run_extraction(pdf,1,None,self.root/'extract')
        self.blocks = [c for c in self.candidates['components'] if c['component_type']=='Block']
        self.assertEqual(len(self.blocks),2)
        self.plan = {'source_sha256':self.ex['source']['sha256'], 'figure_id':self.ex['source']['figure_id'],
                     'components':[self.decision(c['component_id']) for c in self.blocks]}
        self.plan_path = self.root/'decisions.json'
        self.args = Namespace(primitives=self.root/'extract/primitives.json',
            candidates=self.root/'extract/candidates.json', decisions=self.plan_path,
            existing_review=None, output=self.root/'initial')
        self.run_plan(self.plan)
        self.old_path = self.root/'initial/component-review.json'
        self.old_bytes = self.old_path.read_bytes()
        self.review = json.loads(self.old_bytes)
        self.args.existing_review = self.old_path
        self.args.output = self.root/'updated'

    def decision(self, key, **fields):
        return {'key':key, 'candidate_id':key, 'status':'confirmed', 'decision_method':'agent_visual',
                'evidence':['Controlled source rectangle and label'], **fields}

    def run_plan(self, plan):
        self.plan_path.write_text(json.dumps(plan),encoding='utf-8')
        return make_review(self.args)

    def shrink_plan(self, selector, replace=False):
        block = self.blocks[0]
        rect = next(pid for pid in block['primitive_ids'] if next(
            p for p in self.ex['primitives'] if p['primitive_id']==pid)['element_type']=='rect')
        item = self.decision(block['component_id'], primitive_ids=[rect])
        item.pop('candidate_id')
        item[selector] = block['component_id']
        plan = {**self.plan, 'components':[item]}
        if replace:
            plan['replace_component_ids'] = [block['component_id']]
        return plan

    def test_same_component_id_shrink_requires_explicit_replacement(self):
        with self.assertRaisesRegex(ValueError, 'replace_component_ids'):
            self.run_plan(self.shrink_plan('component_id'))
        self.assertEqual(self.old_path.read_bytes(), self.old_bytes)
        self.assertFalse(self.args.output.exists())

    def test_same_candidate_id_shrink_requires_explicit_replacement(self):
        with self.assertRaisesRegex(ValueError, 'replace_component_ids'):
            self.run_plan(self.shrink_plan('candidate_id'))
        self.assertEqual(self.old_path.read_bytes(), self.old_bytes)

    def test_both_explicit_replacement_routes_preserve_old_review(self):
        for selector in ('component_id','candidate_id'):
            with self.subTest(selector=selector):
                self.args.output = self.root/selector
                self.run_plan(self.shrink_plan(selector, replace=True))
                updated = json.loads((self.args.output/'component-review.json').read_text())
                block = next(c for c in updated['components'] if c['component_id']==self.blocks[0]['component_id'])
                self.assertEqual(block['status'],'confirmed')
                self.assertEqual(len(block['primitive_ids']),1)
                self.assertEqual(self.old_path.read_bytes(),self.old_bytes)
                export_selected(Namespace(primitives=self.args.primitives,
                    review=self.args.output/'component-review.json',component_id=[block['component_id']],
                    output=self.root/(selector+'-export')))

    def test_unchanged_members_can_update_metadata(self):
        item = self.decision(self.blocks[0]['component_id'], name='Reviewed new name')
        self.run_plan({**self.plan,'components':[item]})
        self.assertEqual(self.old_path.read_bytes(),self.old_bytes)

    def test_selector_alias_conflict_is_rejected(self):
        item = self.decision(self.blocks[0]['component_id'],component_id=self.blocks[1]['component_id'])
        with self.assertRaisesRegex(ValueError,'component_id|candidate_id'):
            self.run_plan({**self.plan,'components':[item]})

    def test_downgrading_status_cannot_bypass_original_member_protection(self):
        block=self.blocks[0]
        first=self.decision(block['component_id'],status='rejected')
        steal={'key':'new-owner','component_type':'Block','primitive_ids':block['primitive_ids'],
               'status':'confirmed','decision_method':'agent_visual','evidence':['controlled replacement']}
        with self.assertRaisesRegex(ValueError,'replace_component_ids'):
            self.run_plan({**self.plan,'components':[first,steal]})
        self.assertEqual(self.old_path.read_bytes(),self.old_bytes)

    def export(self, review=None, selected=None):
        review = review or self.review
        path = self.root/'audit-review.json'
        path.write_text(json.dumps(review),encoding='utf-8')
        target = self.root/'library'
        export_selected(Namespace(primitives=self.args.primitives,review=path,
            component_id=selected or [self.blocks[0]['component_id']], output=target))
        return (json.loads((target/'library.json').read_text()),
                json.loads((target/'selection.json').read_text()))

    def audit(self, review, library, selection=None):
        return audit_status(self.candidates,review,library,self.ex,selection)

    def test_selective_export_leaves_other_confirmed_components_unexported(self):
        library, selection = self.export()
        result = self.audit(self.review,library,selection)
        self.assertEqual(result['exported'],1)
        self.assertEqual(result['confirmed_not_exported'],1)
        with self.assertRaisesRegex(ValueError,'export'):
            self.audit(self.review,library)  # Legacy full export must still be complete.

    def nested_review(self):
        review = deepcopy(self.review)
        panel = 'component-review-panel0001'
        review['components'].append({'component_id':panel,'primitive_ids':[],
            'name':'Panel','component_type':'Diagram Group','status':'confirmed','parent_id':None})
        for c in review['components']:
            if c['component_id']!=panel:
                c['parent_id']=panel
        return review,panel

    def test_new_parent_and_child_subdivision_audit(self):
        review,panel = self.nested_review()
        library,selection = self.export(review,[panel])
        result = self.audit(review,library,selection)
        self.assertEqual(result['review_components'],3)
        self.assertEqual(result['added_review_components'],1)
        self.assertEqual(result['exported'],3)
        # An old all-confirmed export without selection remains supported too.
        self.audit(review,library)

    def test_selected_child_under_unconfirmed_parent_is_legal(self):
        review,panel = self.nested_review()
        next(c for c in review['components'] if c['component_id']==panel)['status']='proposed'
        library,selection = self.export(review,[self.blocks[0]['component_id']])
        self.assertEqual(self.audit(review,library,selection)['exported'],1)

    def test_unknown_and_conflicting_primitive_members_are_rejected(self):
        library,selection = self.export()
        for defect in ('unknown','conflict'):
            with self.subTest(defect=defect):
                review = deepcopy(self.review)
                review['components'][0]['primitive_ids'].append(
                    'primitive-does-not-exist' if defect=='unknown' else self.blocks[1]['primitive_ids'][0])
                with self.assertRaisesRegex(ValueError,'primitive'):
                    self.audit(review,library,selection)

    def test_unconfirmed_descendant_is_rejected(self):
        review,panel = self.nested_review()
        library,selection = self.export(review,[panel])
        review['components'][0]['status']='proposed'
        with self.assertRaisesRegex(ValueError,'descendant|confirmed'):
            self.audit(review,library,selection)

    def test_missing_export_and_unknown_export_are_rejected(self):
        library,selection = self.export()
        broken=deepcopy(library);broken['components']=[]
        with self.assertRaisesRegex(ValueError,'export'):
            self.audit(self.review,broken,selection)
        broken=deepcopy(library);broken['components'][0]['component_id']='component-unknown00001'
        with self.assertRaisesRegex(ValueError,'export'):
            self.audit(self.review,broken,selection)

    def test_export_hierarchy_cannot_hide_a_removed_label(self):
        library,selection = self.export()
        library['components'][0]['component_hierarchy'][0]['primitive_ids'].pop()
        with self.assertRaisesRegex(ValueError,'hierarchy|member'):
            self.audit(self.review,library,selection)

    def test_selection_cannot_hide_a_missing_descendant(self):
        review,panel = self.nested_review()
        library,selection = self.export(review,[panel])
        selection['exported'].pop()
        with self.assertRaisesRegex(ValueError,'selection|export'):
            self.audit(review,library,selection)

    def test_missing_physical_export_is_rejected(self):
        library,_=self.export()
        check_export_files(self.root/'library',library,self.review)
        (self.root/'library'/library['components'][0]['svg']).unlink()
        with self.assertRaisesRegex(ValueError,'Missing export file'):
            check_export_files(self.root/'library',library,self.review)

    def test_export_geometry_cannot_omit_original_members(self):
        library,_=self.export()
        path=self.root/'library'/library['components'][0]['geometry']
        data=json.loads(path.read_text());data['primitives'].pop()
        path.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'geometry members'):
            check_export_files(self.root/'library',library,self.review)

    def test_removed_embedded_image_asset_is_rejected(self):
        from io import BytesIO
        from PIL import Image
        buffer=BytesIO();Image.new('RGB',(8,8),'red').save(buffer,format='PNG')
        pdf=self.root/'image.pdf'
        with pymupdf.open() as doc:
            page=doc.new_page(width=60,height=60)
            page.insert_image((10,10,50,50),stream=buffer.getvalue());doc.save(pdf)
        ex,_=run_extraction(pdf,1,None,self.root/'image-extract')
        image=next(p for p in ex['primitives'] if p['element_type']=='image')
        review={'schema_version':1,'figure_id':ex['source']['figure_id'],
            'primitive_fingerprints':{image['primitive_id']:image['fingerprint']},
            'components':[{'component_id':'component-image-test0001','component_type':'Other','name':'Image',
                'primitive_ids':[image['primitive_id']],'parent_id':None,'status':'confirmed'}]}
        path=self.root/'image-review.json';path.write_text(json.dumps(review),encoding='utf-8')
        target=self.root/'image-library'
        export_selected(Namespace(primitives=self.root/'image-extract/primitives.json',review=path,
                                 component_id=['component-image-test0001'],output=target))
        library=json.loads((target/'library.json').read_text())
        check_export_files(target,library,review)
        entry=library['components'][0];self.assertTrue(entry['assets'])
        (target/entry['manifest']).parent.joinpath(entry['assets'][0]).unlink()
        with self.assertRaisesRegex(ValueError,'Missing export asset'):
            check_export_files(target,library,review)


if __name__=='__main__':
    unittest.main()
