"""Occurrence identities for the component pipeline, independent of resource dedup.

Coordinates are evidence for a match, never its identity. Repeated raw characters
are paired with repeated renderer occurrences in their original extraction order.
An unequal multiplicity is an error, not permission to select the first resource.
The optional visual evaluator is intentionally unchanged.
"""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json

from ..visual_evaluation.common import box_fields, intersection, union_bounds
from ..visual_evaluation.coordinate_normalizer import normalize_report

POLICY = 1
EPS = .001


def text_occurrences(traced, source):
    counters = defaultdict(int)
    slots = {}
    for row in traced:
        # Fill and stroke of one text show share the same character occurrence.
        key = (row['operation_id'], row['trace_type'])
        ordinal = counters[key]
        counters[key] += 1
        identity = (row['operation_id'], ordinal)
        if identity not in slots:
            token = f"{source['sha256']}:{source['page']}:{identity[0]}:glyph:{ordinal}"
            slots[identity] = {**row, 'glyph_ordinal': ordinal,
                'paint_instance_id': 'paint-glyph-' + sha256(token.encode()).hexdigest(),
                'paint_orders': []}
        slot = slots[identity]
        if any(slot[k] != row[k] for k in ('unicode', 'glyph_id', 'font_xref', 'page_origin_pt')):
            raise ValueError('TEXT_OCCURRENCE_FILL_STROKE_UNVERIFIED: ' + row['operation_id'])
        if row['original_trace_seqno'] not in slot['paint_orders']:
            slot['paint_orders'].append(row['original_trace_seqno'])
    return list(slots.values())


def bind_characters(primitives, traced, source, raw_operations):
    slots = text_occurrences(traced, source)
    chars = [p for p in primitives if p['element_type'] == 'character']
    by_code = defaultdict(list)
    for slot in slots:
        by_code[slot['unicode']].append(slot)
        for alias in set(slot.get('unicode_aliases',[]))-{slot['unicode']}:by_code[alias].append(slot)
    assignments = {}; consumed = set()
    for char in chars:
        text = char['text_content']; origin = char['origin_point']
        location=tuple(char['source'].get(k) for k in ('block','line','span','character'))
        operation=raw_operations.get(location)
        hits = [s for s in by_code.get(ord(text) if len(text) == 1 else -1, [])
            if s['operation_id']==operation and max(abs(a-b) for a, b in zip(origin, s['page_origin_pt'])) <= EPS]
        peers = [c for c in chars if c['text_content'] == text and
            max(abs(a-b) for a, b in zip(origin, c['origin_point'])) <= EPS and
            raw_operations.get(tuple(c['source'].get(k) for k in ('block','line','span','character')))==operation]
        if len(hits) != len(peers):
            # Layout spaces without any renderer event are proved separately.
            assignments[char['primitive_id']] = None
            continue
        unused = [s for s in hits if s['paint_instance_id'] not in consumed]
        if not unused:
            assignments[char['primitive_id']] = None
            continue
        slot = unused[0]
        consumed.add(slot['paint_instance_id'])
        char['paint_order'] = slot['original_trace_seqno']
        char['paint_orders'] = slot['paint_orders'][:]
        char['source']['paint_instance_id'] = slot['paint_instance_id']
        assignments[char['primitive_id']] = slot
    return assignments, slots


def split_spans(extraction, assignments):
    """Split spans across intervening paints; contiguous text keeps font runs."""
    primitives = extraction['primitives']
    children = defaultdict(list)
    for p in primitives:
        if p['element_type'] == 'character': children[p['parent_id']].append(p)
    serial = max((int(p['primitive_id'].split('-')[-1]) for p in primitives), default=0)
    additions = []
    for span in list(primitives):
        if span['element_type'] != 'span': continue
        runs = []
        for char in children[span['primitive_id']]:
            binding = assignments.get(char['primitive_id'])
            key = (min(binding['paint_orders']), max(binding['paint_orders'])) if binding else None
            if key is not None and runs and runs[-1][0] is None: runs[-1][0] = key
            if not runs or (key is not None and (key[0] > runs[-1][0][1]+1 or key[0] < runs[-1][0][0])):
                runs.append([key, []])
            elif key is not None:
                runs[-1][0] = (runs[-1][0][0], max(runs[-1][0][1], key[1]))
            runs[-1][1].append(char)
        original = deepcopy(span)
        for i, (_, chars) in enumerate(runs):
            if i:
                serial += 1
                node = deepcopy(original); node['primitive_id'] = f'primitive-{serial:06d}'
                node['source']['raw_span_primitive_id'] = original['primitive_id']
                additions.append(node)
            else: node = span
            bindings = [assignments[c['primitive_id']] for c in chars if assignments.get(c['primitive_id'])]
            orders = sorted({o for b in bindings for o in b['paint_orders']})
            node['paint_orders'] = orders
            node['paint_order'] = orders[0] if orders else None
            node['source']['paint_instance_ids'] = [b['paint_instance_id'] for b in bindings]
            for char in chars: char['parent_id'] = node['primitive_id']
            if len(runs) > 1:
                node['text_content'] = ''.join(c['text_content'] for c in chars)
                node['origin_point'] = chars[0]['origin_point'][:]
                node.update(box_fields(union_bounds(c['bbox'] for c in chars)))
                node['visible_bbox'] = intersection(node['bbox'], extraction['figure']['bbox'])
    primitives.extend(additions)
    if additions:
        normalise(extraction)


def normalise(extraction):
    report={'figure':deepcopy(extraction['figure']),'coordinate_space':extraction['coordinate_space'],
        'elements':[dict(p,element_id=p['primitive_id']) for p in extraction['primitives']]}
    normalize_report(report)
    for original,converted in zip(extraction['primitives'],report['elements']):
        original['figure_coordinates']=converted['figure_coordinates'];original['normalized']=converted['normalized']


def recover_omitted_occurrences(extraction, assignments, slots):
    """rawdict suppresses some exact overprints. Restore from renderer evidence.

    This uses original trace glyphs, origins and operation tokens; it does not
    infer a missing label from pixels or create replacement glyph geometry.
    """
    used={b['paint_instance_id'] for b in assignments.values() if b}
    missing=[s for s in slots if s['paint_instance_id'] not in used and
        intersection(s['renderer_char_bbox'],extraction['figure']['bbox']) is not None]
    if not missing:return
    primitives=extraction['primitives'];serial=max((int(p['primitive_id'].split('-')[-1]) for p in primitives),default=0)
    spans={p['primitive_id']:p for p in primitives if p['element_type']=='span'}
    existing=[p for p in primitives if p['element_type']=='character']
    groups=defaultdict(list)
    for slot in missing:groups[(slot['operation_id'],tuple(slot['paint_orders']))].append(slot)
    recovered=[]
    for (_,orders),group in groups.items():
        # A font/glyph-compatible original raw span supplies only rawdict metrics;
        # all actual positions, colors and operation identities come from traces.
        exemplar=next((c for c in existing if c.get('source',{}).get('font_linkage',{}).get('font_xref')==group[0]['font_xref']),None)
        if exemplar is None:
            exemplar=next((c for c in existing if assignments.get(c['primitive_id'],{} ) and
                assignments[c['primitive_id']]['font_xref']==group[0]['font_xref']),None)
        if exemplar is None:raise ValueError('TEXT_RENDERER_OCCURRENCE_WITHOUT_RAW_FONT_METRICS: '+group[0]['operation_id'])
        serial+=1;sid=f'primitive-{serial:06d}';span=deepcopy(spans[exemplar['parent_id']])
        span['primitive_id']=sid;span['source'].update(api='get_texttrace_original_occurrence',rawdict_overprint_omitted=True)
        chars=[]
        for slot in group:
            serial+=1;char=deepcopy(exemplar);char['primitive_id']=f'primitive-{serial:06d}';char['parent_id']=sid
            char['text_content']=chr(slot['unicode']);char['origin_point']=slot['page_origin_pt'][:]
            char.update(box_fields(slot['renderer_char_bbox']));char['visible_bbox']=intersection(char['bbox'],extraction['figure']['bbox'])
            char['paint_order']=slot['original_trace_seqno'];char['paint_orders']=slot['paint_orders'][:]
            char['source'].update(api='get_texttrace_original_occurrence',paint_instance_id=slot['paint_instance_id'],rawdict_overprint_omitted=True)
            char['font_size']=slot['renderer_font_size'];char['font_family']=slot['renderer_font_name']
            char['direction']=slot['renderer_direction'];char['opacity']=slot['renderer_opacity']
            color=slot['renderer_color'];char['fill']=color*3 if len(color)==1 else color
            if len(char['fill'])!=3:raise ValueError('TEXT_RENDERER_COLORSPACE_UNVERIFIED')
            assignments[char['primitive_id']]=slot;chars.append(char)
        span['text_content']=''.join(c['text_content'] for c in chars);span['origin_point']=chars[0]['origin_point'][:]
        span.update(box_fields(union_bounds(c['bbox'] for c in chars)));span['visible_bbox']=intersection(span['bbox'],extraction['figure']['bbox'])
        for name in ('font_size','font_family','direction','opacity','fill'):span[name]=chars[0][name]
        span['paint_order']=orders[0];span['paint_orders']=list(orders)
        primitives.extend([span,*chars]);recovered.append({'primitive_id':sid,'operation_id':group[0]['operation_id'],'paint_orders':list(orders)})
    extraction['recovered_renderer_occurrences']=recovered
    normalise(extraction)


def stamp_primitives(extraction):
    """Bind immutable source occurrences and fingerprints after font linkage."""
    seen = set(); rows = []
    for p in extraction['primitives']:
        if not p.get('score_eligible'): continue
        orders = p.get('paint_orders') or ([p['paint_order']] if p.get('paint_order') is not None else [])
        if p.get('raw_drawing', {}).get('type') == 'fs': orders = [p['paint_order'], p['paint_order']+1]
        key = {'pdf':extraction['source']['sha256'], 'page':extraction['source']['page'],
            'orders':orders, 'operators':p['source'].get('raw_operator_ids'),
            'glyphs':p['source'].get('paint_instance_ids')}
        if not orders:key['nonpainting_primitive']=p['primitive_id']
        token = 'paint-instance-' + sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()
        if token in seen: raise ValueError('DUPLICATE_PAINT_INSTANCE: ' + p['primitive_id'])
        seen.add(token); p['source']['paint_instance_id'] = token
        p['paint_orders'] = orders
        identity = {k:p.get(k) for k in ('element_type','bbox','raw_drawing','text_content','origin_point',
            'paint_order','paint_orders','xref','transform','fill','stroke','font_family','font_size')}
        identity['paint_instance_id'] = token
        p['fingerprint'] = sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
        rows.append({'primitive_id':p['primitive_id'],'paint_instance_id':token,
            'paint_orders':orders,'operation_ids':p['source'].get('raw_operator_ids')})
    extraction['paint_identity'] = {'policy':POLICY,'status':'verified_occurrences',
        'source_pdf_sha256':extraction['source']['sha256'],'instances':rows,
        'glyph_coverage':extraction.pop('_glyph_coverage',{})}
    extraction['counts']['primitives'] = len(extraction['primitives'])
    extraction['counts']['groupable_primitives'] = len(rows)


def verify_identity(extraction):
    ledger=extraction.get('paint_identity',{})
    if ledger.get('policy')!=POLICY or ledger.get('source_pdf_sha256')!=extraction['source']['sha256']:
        raise ValueError('PAINT_IDENTITY_REQUIRED')
    actual={p['primitive_id']:(p['source'].get('paint_instance_id'),p.get('paint_orders',[]),p['source'].get('raw_operator_ids'))
        for p in extraction['primitives'] if p.get('score_eligible')}
    expected={p['primitive_id']:(p['paint_instance_id'],p['paint_orders'],p['operation_ids']) for p in ledger['instances']}
    if actual!=expected:raise ValueError('PAINT_IDENTITY_RECORD_CHANGED')
    coverage=ledger.get('glyph_coverage',{})
    if coverage.get('status')!='verified_exact_once':raise ValueError('GLYPH_OCCURRENCE_COVERAGE_UNVERIFIED')
