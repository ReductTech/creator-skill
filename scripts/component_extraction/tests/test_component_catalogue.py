"""Geometry proof boundaries, deterministic view IDs and protected refinement."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pymupdf

from scripts.component_extraction.component_catalogue import (
    analyse_vectors,compare_vectors,build_catalogue,separation_plan,EPS,family_key)
from scripts.component_extraction.component_workbench import make_review
from scripts.component_extraction.run_extraction import run_extraction


def primitive(key='p',x=0,y=0,width=10,height=2,items=None,stroke=None):
    return {'primitive_id':key,'element_type':'path','score_eligible':True,'fingerprint':'fingerprint-'+key,
        'bbox':[x,y,x+width,y+height],'figure_coordinates':{'bbox':[x,y,x+width,y+height]},
        'source':{},'parent_id':None,'fill':[.1,.3,.5],'stroke':stroke,'stroke_width':None if stroke is None else .2,
        'opacity':1.0,'fill_opacity':1.0,'stroke_opacity':None if stroke is None else 1.0,'paint_order':0,
        'raw_drawing':{'type':'f' if stroke is None else 'fs','even_odd':False,'items':items or [['re',[x,y,x+width,y+height],1]],
            'closePath':False,'layer':'','lineCap':None,'lineJoin':None,'dashes':None}}


def extraction(parts):
    return {'source':{'figure_id':'controlled-figure','sha256':'controlled-pdf'},
        'figure':{'normalization':{'raw_to_figure_matrix':[1,0,0,1,0,0]}},'primitives':parts}


def descriptor(p):
    ex=extraction([p]);return analyse_vectors([p],ex,{p['primitive_id']:p})


def catalogue_fixture(widths):
    parts=[primitive('p'+str(i),width=w) for i,w in enumerate(widths)]
    ex=extraction(parts);root='component-controlled-root'
    components=[{'component_id':root,'component_type':'Diagram Group','name':'Root','status':'confirmed','parent_id':None,'primitive_ids':[]}]
    for i,p in enumerate(parts):
        components.append({'component_id':'component-controlled-shape-'+str(i),'component_type':'Other','name':'Shape',
            'status':'confirmed','parent_id':root,'primitive_ids':[p['primitive_id']],'component_bbox':p['bbox']})
    review={'schema_version':1,'figure_id':ex['source']['figure_id'],'components':components,
        'primitive_fingerprints':{p['primitive_id']:p['fingerprint'] for p in parts}}
    lib={'components':[{'component_id':c['component_id'],'svg':'components/'+c['component_id']+'/component.svg',
        'geometry':'components/'+c['component_id']+'/geometry.json'} for c in components]}
    return ex,review,lib,root


class ComponentCatalogueTests(unittest.TestCase):
    def test_translation_and_different_rectangle_syntax_are_equivalent(self):
        a=primitive()
        b=primitive(x=100,y=200,items=[['l',[100,200],[105,200]],['l',[105,200],[110,200]],
            ['l',[110,200],[110,202]],['l',[110,202],[100,202]],['l',[100,202],[100,200]]])
        result=compare_vectors(descriptor(a),descriptor(b))
        self.assertTrue(result['equivalent'],result)

    def test_closed_start_and_global_winding_reversal_are_equivalent(self):
        a=primitive()
        b=primitive(items=[['l',[10,2],[10,0]],['l',[10,0],[0,0]],['l',[0,0],[0,2]],['l',[0,2],[10,2]]])
        self.assertTrue(compare_vectors(descriptor(a),descriptor(b))['equivalent'])

    def test_straight_monotonic_cubic_is_a_line(self):
        a=primitive()
        b=primitive(items=[['c',[0,0],[2,0],[8,0],[10,0]],['l',[10,0],[10,2]],['l',[10,2],[0,2]],['l',[0,2],[0,0]]])
        self.assertTrue(compare_vectors(descriptor(a),descriptor(b))['equivalent'])

    def test_lengths_colors_dashes_direction_and_tip_changes_are_not_equivalent(self):
        base=primitive(stroke=[0,0,0]);changes=[]
        changes.append(primitive(width=12,stroke=[0,0,0]))
        color=deepcopy(base);color['fill']=[.8,.3,.5];changes.append(color)
        dash=deepcopy(base);dash['raw_drawing']['dashes']='[1 1] 0';changes.append(dash)
        changes.append(primitive(width=2,height=10,stroke=[0,0,0]))
        triangle=primitive(items=[['l',[0,0],[10,1]],['l',[10,1],[0,2]],['l',[0,2],[0,0]]],stroke=[0,0,0]);changes.append(triangle)
        for changed in changes:
            with self.subTest(changed=changed):self.assertFalse(compare_vectors(descriptor(base),descriptor(changed))['equivalent'])

    def test_relative_nonzero_winding_cannot_be_discarded(self):
        triangle=[['l',[2,0],[5,1]],['l',[5,1],[2,2]],['l',[2,2],[2,0]]]
        a=primitive(items=[['re',[0,0,3,2],1],*triangle])
        b=primitive(items=[['re',[0,0,3,2],-1],*triangle])
        result=compare_vectors(descriptor(a),descriptor(b))
        self.assertFalse(result['equivalent'])
        self.assertEqual(result['reason'],'relative_nonzero_winding_not_proven_equivalent')

    def test_same_bbox_different_arrowhead_proportions_are_not_equivalent(self):
        def arrow(head):
            return primitive(items=[['re',[1.5,.75,8.5,1.25],1],
                ['l',[head,0],[0,1]],['l',[0,1],[head,2]],['l',[head,2],[head,0]],
                ['l',[10-head,0],[10,1]],['l',[10,1],[10-head,2]],['l',[10-head,2],[10-head,0]]])
        self.assertFalse(compare_vectors(descriptor(arrow(2)),descriptor(arrow(3)))['equivalent'])

    def test_unproven_clipping_is_not_a_strict_duplicate(self):
        p=primitive();p['geometry_clipped']=True
        self.assertFalse(descriptor(p)['supported'])
        self.assertFalse(compare_vectors(descriptor(p),descriptor(p))['equivalent'])

    def test_complete_link_does_not_merge_a_tolerance_chain(self):
        ex,review,library,root=catalogue_fixture([10,10+EPS*.8,10+EPS*1.6])
        catalogue=build_catalogue(ex,review,library,root)
        self.assertEqual(len(catalogue['entries']),1)
        self.assertEqual(sorted(len(v['instance_ids']) for v in catalogue['entries'][0]['variants']),[1,2])

    def test_entry_and_definition_ids_are_stable_under_input_order(self):
        ex,review,library,root=catalogue_fixture([10,10+EPS*.3,14])
        first=build_catalogue(ex,review,library,root)
        ex['primitives'].reverse();review['components'].reverse();library['components'].reverse()
        second=build_catalogue(ex,review,library,root)
        self.assertEqual(first['entries'],second['entries'])
        self.assertEqual([(i['instance_id'],i['entry_id'],i['variant_id']) for i in first['instances']],
                         [(i['instance_id'],i['entry_id'],i['variant_id']) for i in second['instances']])

    def test_protected_separation_preserves_old_review_and_single_ownership(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'source.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=150,height=100);page.draw_rect((15,20,70,50),fill=(.7,.9,.9))
                page.insert_text((25,38),'A',fontsize=10);doc.save(pdf)
            ex,group=run_extraction(pdf,1,None,root/'extract')
            parent=next(c for c in group['components'] if c['component_type']=='Block')
            initial={'source_sha256':ex['source']['sha256'],'figure_id':ex['source']['figure_id'],
                'components':[{'key':parent['component_id'],'candidate_id':parent['component_id'],
                    'status':'confirmed','decision_method':'agent_visual','evidence':['Controlled source rectangle and label']}]}
            decisions=root/'initial.json';decisions.write_text(json.dumps(initial),encoding='utf-8')
            args=Namespace(primitives=root/'extract/primitives.json',candidates=root/'extract/candidates.json',decisions=decisions,
                existing_review=None,output=root/'initial')
            make_review(args);old_path=root/'initial/component-review.json';old_bytes=old_path.read_bytes();review=json.loads(old_bytes)
            plan,mapping=separation_plan(ex,review,[parent['component_id']])
            self.assertEqual(plan,separation_plan(ex,review,[parent['component_id']])[0])
            forbidden=deepcopy(plan);forbidden.pop('replace_component_ids')
            decisions.write_text(json.dumps(forbidden),encoding='utf-8');args.existing_review=old_path;args.output=root/'forbidden'
            with self.assertRaisesRegex(ValueError,'replace_component_ids'):make_review(args)
            decisions.write_text(json.dumps(plan),encoding='utf-8');args.output=root/'split';make_review(args)
            updated=json.loads((root/'split/component-review.json').read_text('utf-8'))
            components={c['component_id']:c for c in updated['components']}
            composite=components[parent['component_id']]
            self.assertEqual(composite['primitive_ids'],[])
            self.assertEqual(set(composite['all_primitive_ids']),set(parent['all_primitive_ids']))
            owners=[p for c in updated['components'] for p in c['primitive_ids']]
            self.assertEqual(len(owners),len(set(owners)))
            graphic=components[mapping[0]['graphic_component_id']];label=components[mapping[0]['label_component_id']]
            self.assertEqual(len(graphic['primitive_ids']),1);self.assertEqual(len(label['primitive_ids']),1)
            self.assertEqual(old_path.read_bytes(),old_bytes)


if __name__=='__main__':unittest.main()
