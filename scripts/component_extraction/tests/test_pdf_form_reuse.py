from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,NumberObject,DecodedStreamObject,ArrayObject

from scripts.component_extraction.run_extraction import run_extraction
from scripts.component_extraction.component_catalogue import build_catalogue,compare_vectors,EPS


class PdfFormReuseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)

    def catalogue(self,second=b'1 0 0 1 60 10 cm /F Do',path=None):
        writer=PdfWriter();page=writer.add_blank_page(160,100)
        form=DecodedStreamObject();form.set_data(b'0 0 m 0 10 10 10 10 0 c h 2 2 4 4 re f')
        form.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Form'),
            NameObject('/BBox'):ArrayObject([NumberObject(v) for v in [-5,-5,20,20]])})
        ref=writer._add_object(form)
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/XObject'):DictionaryObject({NameObject('/F'):ref})})
        content=DecodedStreamObject();content.set_data(b'q 1 0 0 1 10 10 cm /F Do Q q '+second+b' Q')
        page[NameObject('/Contents')]=writer._add_object(content)
        path=path or self.root/'source.pdf';writer.write(path)
        ex,_=run_extraction(path,1,None,self.root/(path.stem+'-extract'))
        parts=[p for p in ex['primitives'] if p['score_eligible'] and p.get('raw_drawing') and p['element_type'] not in ('clip','group')]
        self.assertEqual(len(parts),2)
        root='component-form-reuse-root'
        components=[{'component_id':root,'component_type':'Diagram Group','name':'root','status':'confirmed','parent_id':None,'primitive_ids':[]}]
        for i,p in enumerate(parts):components.append({'component_id':'component-form-reuse-'+str(i),'component_type':'Icon','name':'form',
            'status':'confirmed','parent_id':root,'primitive_ids':[p['primitive_id']],'component_bbox':p['bbox']})
        review={'schema_version':1,'figure_id':ex['source']['figure_id'],'components':components,
            'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in ex['primitives']}}
        library={'components':[{'component_id':c['component_id'],'svg':c['component_id']+'.svg','geometry':c['component_id']+'.json'} for c in components]}
        return build_catalogue(ex,review,library,root)

    def test_same_form_nonzero_cubic_reuses_definition_without_rewriting_geometry(self):
        cat=self.catalogue()
        self.assertEqual(cat['counts']['original_leaf_instances'],2)
        self.assertEqual(cat['counts']['retained_definition_count'],1)
        self.assertEqual(len({tuple(i['figure_bbox']) for i in cat['instances']}),2)
        proof=cat['pairwise_comparisons'][0]
        self.assertTrue(proof['equivalent']);self.assertEqual(proof['tolerance_pt'],EPS)
        self.assertTrue(all(i['descriptor']['form_identity']['verified'] for i in cat['instances']))

    def test_same_xref_inherited_fill_change_does_not_merge(self):
        cat=self.catalogue(b'1 0 0 rg 1 0 0 1 60 10 cm /F Do')
        self.assertEqual(cat['counts']['retained_definition_count'],2)

    def test_same_xref_scaled_call_retains_definition_variant(self):
        cat=self.catalogue(b'1.1 0 0 1 60 10 cm /F Do')
        self.assertEqual(cat['counts']['retained_definition_count'],2)

    def test_cutting_clip_prevents_identity_merge(self):
        cat=self.catalogue(b'60 10 3 3 re W n 1 0 0 1 60 10 cm /F Do')
        self.assertEqual(cat['counts']['retained_definition_count'],2)

    def test_original_pdf_identity_cannot_cross_documents(self):
        a=self.catalogue(path=self.root/'a.pdf')['instances'][0]['descriptor']
        b=self.catalogue(b'1 0 0 1 70 10 cm /F Do',path=self.root/'b.pdf')['instances'][0]['descriptor']
        self.assertFalse(compare_vectors(a,b)['equivalent'])

    def test_object_generation_and_resource_dependency_are_required(self):
        cat=self.catalogue();a=cat['instances'][0]['descriptor'];b=deepcopy(a)
        b['form_identity']['identities'][0]['form_reference'][1]+=1
        self.assertFalse(compare_vectors(a,b)['equivalent'])
        b=deepcopy(a);b['form_identity']['identities'][0]['resource_dependencies_sha256']='different'
        self.assertFalse(compare_vectors(a,b)['equivalent'])
