"""Bind extracted characters to scoped PDF Tf references and text-show operators.

A private diagnostic copy marks text shows with unique RGB tokens. It retains
fonts, encodings, text bytes and matrices. Every diagnostic Unicode/GID/origin
must equal the original renderer trace before any token is accepted. This bridges
renderer characters to actual operators without treating a face name as identity.
"""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    raise SystemExit(_checked_main(['link-fonts',*sys.argv[1:]]))

import argparse
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pymupdf

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    __package__='scripts.component_extraction'

from .pdf_operations import inventory

EPS=0.001
NONPAINTING_WHITESPACE_POLICY=1


def needs_text_linkage(extraction):
    return (extraction.get('font_linkage',{}).get('nonpainting_whitespace_policy')!=NONPAINTING_WHITESPACE_POLICY
        or extraction.get('paint_identity',{}).get('policy')!=1)


def raw_characters(page,flags):
    records=[]
    for bi,block in enumerate(page.get_text('rawdict',flags=flags,clip=pymupdf.INFINITE_RECT())['blocks']):
        for li,line in enumerate(block.get('lines',[])):
            for si,span in enumerate(line['spans']):
                for ci,char in enumerate(span['chars']):
                    records.append({**char,'rawdict_location':{'block':block.get('number',bi),
                        'line':li,'span':si,'character':ci},'span_color':span.get('color')})
    return records


def layout_space_evidence(char,raw,inhibited,traced,source):
    """Require original extractor evidence, not merely an absent font/trace."""
    if char['text_content'] not in (' ', '\xa0'):return None
    whitespace=char['text_content']
    origin=char['origin_point'];location={k:char['source'][k] for k in ('block','line','span','character') if k in char['source']}
    def same_origin(record,key):return max(abs(record[key][i]-origin[i]) for i in (0,1))<=EPS
    hits=[c for c in raw if c['c']==whitespace and same_origin(c,'origin') and
          (len(location)!=4 or c['rawdict_location']==location)]
    if len(hits)!=1 or hits[0].get('synthetic') is False:return None
    if any(c['c']==whitespace and same_origin(c,'origin') for c in inhibited):return None
    if any(same_origin(t,'page_origin_pt') for t in traced):return None
    return {'pdf_sha256':source['sha256'],'page':source['page'],'method':'original rawdict versus TEXT_INHIBIT_SPACES plus original text trace',
        'rawdict_location':hits[0]['rawdict_location'],'rawdict_synthetic':hits[0].get('synthetic'),
        'original_page_origin_pt':list(hits[0]['origin']),'original_page_bbox_pt':list(hits[0]['bbox']),
        'absent_with_TEXT_INHIBIT_SPACES':True,'no_original_drawn_character_at_origin':True,
        'font_or_glyph_assigned':False,'origin_tolerance_pt':EPS}


def diagnostic_raw_pairs(raw,marked_raw):
    """Pair original layout records locally; clipping-only text can differ.

    Actual painted characters are independently validated by the renderer trace
    bridge. Do not require diagnostic layout heuristics to preserve synthetic
    gaps or clip-only rawdict records that have no renderer paint occurrence.
    """
    available=[c for c in marked_raw if c.get('synthetic') is not True];used=set();pairs=[]
    for char in raw:
        if char.get('synthetic') is True:continue
        hits=[(i,c) for i,c in enumerate(available) if i not in used and c['c']==char['c']
            and max(abs(x-y) for x,y in zip(char['origin'],c['origin']))<=EPS
            and max(abs(x-y) for x,y in zip(char['bbox'],c['bbox']))<=EPS]
        if hits:
            i,matched=hits[0];used.add(i);pairs.append((char,matched))
    return pairs


def original_empty_glyphs(document, raw, marked_raw, tokens, traced, source):
    """Prove real zero-outline whitespace; never relabel an unlinked visible glyph."""
    from io import BytesIO
    from fontTools.ttLib import TTFont
    from fontTools.pens.boundsPen import BoundsPen
    evidence={};fonts={}
    for ordinal,(a,b) in enumerate(diagnostic_raw_pairs(raw,marked_raw)):
        if a['c'] not in (' ','\xa0') or a.get('synthetic') is not False:continue
        operation=tokens.get(b['span_color'])
        if not operation or not operation.get('font_binding'):continue
        at_origin=[t for t in traced if t['operation_id']==operation['operation_id'] and
            max(abs(x-y) for x,y in zip(t['page_origin_pt'],a['origin']))<=EPS]
        if any(t['unicode']==ord(a['c']) for t in at_origin):continue
        xref=operation['font_binding']['font_xref']
        if xref not in fonts:
            _,extension,_,data=document.extract_font(xref)
            fonts[xref]=(TTFont(BytesIO(data)),sha256(data).hexdigest()) if data and extension in ('ttf','otf') else None
        if fonts[xref] is None:continue
        font,digest=fonts[xref];name=(font.getBestCmap() or {}).get(ord(a['c']))
        if not name:continue
        glyphs=font.getGlyphSet();pen=BoundsPen(glyphs);glyphs[name].draw(pen)
        if pen.bounds is not None:continue
        if at_origin:
            for t in at_origin:
                if t['font_xref']==xref and t['glyph_id']==font.getGlyphID(name) and t['unicode'] in (32,160):
                    t.setdefault('unicode_aliases',[]).append(ord(a['c']))
                    t['unicode_alias_evidence']={'method':'original font cmap maps raw and renderer whitespace to the same empty glyph',
                        'font_sha256':digest,'raw_unicode':ord(a['c']),'renderer_unicode':t['unicode'],'glyph_id':t['glyph_id']}
            continue
        key=tuple(a['rawdict_location'].values())
        evidence[key]={'pdf_sha256':source['sha256'],'page':source['page'],
            'method':'original raw character, per-invocation diagnostic token and original empty font glyph',
            'rawdict_location':a['rawdict_location'],'original_page_origin_pt':list(a['origin']),
            'operation_id':operation['operation_id'],'font_xref':xref,'font_sha256':digest,
            'glyph_name':name,'glyph_id':font.getGlyphID(name),'outline_bounds':None,
            'raw_character_ordinal':ordinal,'no_original_drawn_character_at_origin':True}
    return evidence


def resolved_runs(span):
    runs=span.get('font_runs')
    if runs is not None:
        if span['source'].get('font_linkage_status')!='resolved':
            raise ValueError(f"Unresolved PDF font linkage: {span['primitive_id']}")
        end=0;painting=[]
        for run in runs:
            if run['start']!=end or run['text']!=span['text_content'][run['start']:run['end']] or run['end']<=end:
                raise ValueError('Invalid text-fragment coverage: '+span['primitive_id'])
            end=run['end']
            if run.get('painting',True):
                if not isinstance(run.get('font_xref'),int):raise ValueError('Painted text lacks a proven font object')
                painting.append(run)
            elif (run.get('text_role') not in ('inferred_layout_whitespace','original_empty_glyph') or run['text'].strip(' \xa0') or
                    run.get('font_xref') is not None or len(run.get('evidence',[]))!=len(run['text'])):
                raise ValueError('Invalid nonpainting layout whitespace: '+span['primitive_id'])
        if end!=len(span['text_content']):raise ValueError('Incomplete text-fragment coverage: '+span['primitive_id'])
        return painting
    refs=span['source'].get('font_xrefs',[])
    if len(refs)!=1:
        raise ValueError(f"No proven single font or font runs: {span['primitive_id']}")
    return [{'start':0,'end':len(span['text_content']),'font_xref':refs[0],
             'text':span['text_content']}]


def link_fonts(extraction, source_pdf=None):
    from .runtime_contract import require_environment,require_record
    require_environment();require_record(extraction)
    result=deepcopy(extraction)
    path=Path(source_pdf or result['source']['file'])
    if not path.is_file() or sha256(path.read_bytes()).hexdigest()!=result['source']['sha256']:
        raise ValueError('Font linkage requires the original PDF with matching SHA-256')
    raw, diagnostic, tokens=inventory(path,result['source']['page'],
        result['coordinate_space']['pdf_to_unrotated_matrix'],
        result['figure']['normalization']['raw_to_figure_matrix'],diagnostic=True)
    with pymupdf.open(path) as original, pymupdf.open(stream=diagnostic,filetype='pdf') as marked:
        page=result['source']['page']-1
        original_chars=[(t,c) for t in original[page].get_texttrace() for c in t['chars']]
        raw_flags=pymupdf.TEXTFLAGS_RAWDICT
        raw_chars=raw_characters(original[page],raw_flags)
        inhibited_chars=raw_characters(original[page],raw_flags|pymupdf.TEXT_INHIBIT_SPACES)
        marked_chars=[(t,c) for t in marked[page].get_texttrace() for c in t['chars']]
        if len(original_chars)!=len(marked_chars):
            raise ValueError('Diagnostic trace changed character count; linkage refused')
        traced=[]
        for (before,c),(after,d) in zip(original_chars,marked_chars):
            if c[:2]!=d[:2] or max(abs(c[2][i]-d[2][i]) for i in (0,1))>EPS or max(abs(c[3][i]-d[3][i]) for i in range(4))>EPS:
                raise ValueError('Diagnostic trace changed Unicode/GID/origin/bbox; linkage refused')
            color=after['color']
            if len(color)!=3: raise ValueError('Diagnostic text token is not RGB')
            token=sum(round(v*255) << shift for v,shift in zip(color,(16,8,0)))
            operation=tokens.get(token)
            if operation is None or not operation.get('font_binding') or not operation['font_binding']['font_xref']:
                raise ValueError('Text show lacks a reliable active scoped font reference')
            traced.append({'unicode':c[0],'glyph_id':c[1],'page_origin_pt':list(c[2]),
                'original_trace_seqno':before['seqno'],'trace_type':before['type'],
                'renderer_char_bbox':list(c[3]),'renderer_font_name':before['font'],
                'renderer_font_size':before['size'],'renderer_direction':list(before['dir']),
                'renderer_color':list(before['color']),'renderer_opacity':before['opacity'],
                'operation_id':operation['operation_id'],
                **operation['font_binding']})
        raw['font_linkage_trace_validation']={'original_characters':len(original_chars),
            'diagnostic_characters':len(marked_chars),'all_unicode_gid_origin_bbox_equal':True,
            'diagnostic_sha256':sha256(diagnostic).hexdigest(),
            'method':'per-invocation text-show color tokens; original font streams/bytes/matrices unchanged'}
        evidence_objects={}
        for row in raw['operations']:
            binding=row.get('font_binding')
            if not binding: continue
            for xref in [binding['font_xref'],binding['resource_scope']['owner'].get('xref'),
                    (binding['resource_scope'].get('resources_reference') or {}).get('xref'),
                    (binding.get('font_dictionary_reference') or {}).get('xref')]:
                if xref and str(xref) not in evidence_objects:
                    data=original.xref_object(xref)
                    evidence_objects[str(xref)]={'pdf_object':data,'sha256':sha256(data.encode()).hexdigest()}
        raw['font_source_objects']=evidence_objects
        marked_raw=raw_characters(marked[page],raw_flags)
        empty_glyphs=original_empty_glyphs(original,raw_chars,marked_raw,tokens,traced,result['source'])
        raw_operations={tuple(a['rawdict_location'].values()):tokens[b['span_color']]['operation_id']
            for a,b in diagnostic_raw_pairs(raw_chars,marked_raw) if b['span_color'] in tokens}

    from .pdf_paint_identity import bind_characters, recover_omitted_occurrences, split_spans, stamp_primitives
    occurrence_bindings, occurrence_slots=bind_characters(result['primitives'],traced,result['source'],raw_operations)
    recover_omitted_occurrences(result,occurrence_bindings,occurrence_slots)
    split_spans(result,occurrence_bindings)
    children=defaultdict(list)
    for p in result['primitives']:
        if p['element_type']=='character': children[p['parent_id']].append(p)
    failures=[];table=[];nonpainting=[]
    for span in result['primitives']:
        if span['element_type']!='span': continue
        chars=children[span['primitive_id']]
        assigned=[];errors=[]
        if ''.join(c['text_content'] for c in chars)!=span['text_content']:
            errors.append('Extracted span and character sequence differ')
        for char in chars:
            text=char['text_content'];origin=char['origin_point']
            binding=occurrence_bindings.get(char['primitive_id'])
            hits=[binding] if binding else []
            identities={(t['font_xref'],t['glyph_id'],t['operation_id']) for t in hits}
            if len(identities)==1:
                assigned.append({**hits[0],'association':'original_character_unicode_origin_and_trace'})
            elif not hits and text in (' ', '\xa0'):
                evidence=layout_space_evidence(char,raw_chars,inhibited_chars,traced,result['source'])
                if evidence is None:
                    location=tuple(char['source'].get(k) for k in ('block','line','span','character'))
                    evidence=empty_glyphs.get(location)
                if evidence:
                    assigned.append({'nonpainting':True,'evidence':evidence,
                        'text_role':'original_empty_glyph' if 'glyph_id' in evidence else 'inferred_layout_whitespace'})
                else:
                    errors.append(f"{char['primitive_id']}: whitespace has no original painted trace or verified extractor-layout evidence")
                    assigned.append(None)
            else:
                errors.append(f"{char['primitive_id']}: missing or ambiguous original text-show trace")
                assigned.append(None)
        if errors:
            span['source'].update(font_xrefs=[],font_linkage_status='unresolved',font_linkage_errors=errors)
            span['font_runs']=[]
            for char,binding in zip(chars,assigned):
                if binding and not binding.get('nonpainting'):
                    char['source'].update(font_xrefs=[binding['font_xref']],font_linkage_status='resolved',
                        font_linkage=binding,raw_operator_ids=[binding['operation_id']])
                else:
                    char['source'].update(font_xrefs=[],font_linkage_status='unresolved',
                        font_linkage_errors=['No unique painted character or supported nonpainted whitespace evidence'])
            failures.append({'primitive_id':span['primitive_id'],'reasons':errors})
            continue
        runs=[]
        for i,(char,binding) in enumerate(zip(chars,assigned)):
            char['source'].pop('font_linkage_errors',None)
            if binding.get('nonpainting'):
                char['source'].pop('font_linkage',None)
                proof=binding['evidence'];role=binding.get('text_role','inferred_layout_whitespace')
                char['source'].update(font_xrefs=[proof['font_xref']] if 'font_xref' in proof else [],font_linkage_status='not_applicable_nonpainting',
                    text_record_kind=role,nonpainting_evidence=proof,
                    raw_operator_ids=[proof['operation_id']] if 'operation_id' in proof else None)
                if not runs or runs[-1].get('painting',True) or runs[-1]['text_role']!=role:
                    runs.append({'start':i,'end':i,'text':'','font_xref':None,'painting':False,
                        'text_role':role,'character_primitive_ids':[],'evidence':[]})
                run=runs[-1];run['end']=i+1;run['text']+=char['text_content']
                run['character_primitive_ids'].append(char['primitive_id']);run['evidence'].append(binding['evidence'])
                nonpainting.append({'character_primitive_id':char['primitive_id'],'span_primitive_id':span['primitive_id'],
                    'text':char['text_content'],'page_origin_pt':char['origin_point'],'evidence':binding['evidence']})
                continue
            char['source'].update(font_xrefs=[binding['font_xref']],font_linkage_status='resolved',
                font_linkage=binding,raw_operator_ids=[binding['operation_id']])
            char['source'].pop('nonpainting_evidence',None)
            if char['text_content']==' ':char['source']['text_record_kind']='original_pdf_text_character'
            identity=(binding['font_xref'],json.dumps(binding['resource_scope'],sort_keys=True),binding['resource_name'])
            if not runs or runs[-1].get('identity')!=identity:
                runs.append({'identity':identity,'start':i,'end':i,'text':'','font_xref':binding['font_xref'],
                    'resource_name':binding['resource_name'],'resource_scope':binding['resource_scope'],
                    'operation_ids':[],'character_primitive_ids':[]})
            run=runs[-1];run['end']=i+1;run['text']+=char['text_content']
            run['character_primitive_ids'].append(char['primitive_id'])
            if binding['operation_id'] not in run['operation_ids']:run['operation_ids'].append(binding['operation_id'])
        for run in runs:run.pop('identity',None)
        refs=sorted({r['font_xref'] for r in runs if r.get('painting',True)})
        span['font_runs']=runs
        span['source'].pop('font_linkage_errors',None)
        span['source'].update(font_xrefs=refs,font_linkage_status='resolved',
            raw_operator_ids=list(dict.fromkeys(x for r in runs for x in r.get('operation_ids',[]))),
            font_association='text_show_to_active_Tf_to_scoped_resources_to_indirect_font' if refs else 'not_applicable_nonpainting_whitespace')
        inferred_ids=[cid for r in runs if not r.get('painting',True) for cid in r['character_primitive_ids']]
        if inferred_ids:span['source'].update(nonpainting_character_ids=inferred_ids,
            text_record_kind='mixed_drawn_text_and_layout_whitespace' if refs else 'nonpainting_layout_whitespace')
        font_ids={int(x) for x in result['fonts']}
        for item in [span,*chars]:
            src=item['source']
            src['object_xrefs']=sorted((set(src.get('object_xrefs',[]))-font_ids)|set(src['font_xrefs']))
        for run in runs:table.append({'primitive_id':span['primitive_id'],**run})
    # Nonpainted text-block containers have no single font identity. Their union
    # is descriptive provenance from children, never a candidate-name lookup.
    by_parent=defaultdict(list)
    for p in result['primitives']:by_parent[p.get('parent_id')].append(p)
    for p in result['primitives']:
        if p['element_type']=='text':
            spans=[c for c in by_parent[p['primitive_id']] if c['element_type']=='span']
            p['source'].update(font_xrefs=sorted({x for c in spans for x in c['source'].get('font_xrefs',[])}),
                font_association='nonpainted_container_descendant_font_union')
    result['font_linkage']={'schema_version':1,'source_pdf_sha256':result['source']['sha256'],
        'nonpainting_whitespace_policy':NONPAINTING_WHITESPACE_POLICY,
        'nonpainting_layout_characters':nonpainting,
        'resolved_spans':sum(p['element_type']=='span' for p in result['primitives'])-len(failures),
        'unresolved_spans':failures,'trace_validation':raw['font_linkage_trace_validation']}
    raw['nonpainting_layout_characters']=nonpainting
    from ..visual_evaluation.common import intersection
    expected={s['paint_instance_id'] for s in occurrence_slots
        if intersection(s['renderer_char_bbox'],result['figure']['bbox']) is not None}
    actual=[b['paint_instance_id'] for b in occurrence_bindings.values() if b and b['paint_instance_id'] in expected]
    missing=sorted(expected-set(actual));duplicates=sorted(k for k in set(actual) if actual.count(k)>1)
    result['_glyph_coverage']={'status':'verified_exact_once' if not missing and not duplicates else 'failed',
        'expected_count':len(expected),'actual_count':len(actual),'missing_instance_ids':missing,'duplicate_instance_ids':duplicates}
    stamp_primitives(result)
    return result,raw,table


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--primitives',type=Path,required=True)
    parser.add_argument('--pdf',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve()==args.primitives.parent.resolve():parser.error('Use a new directory; preserve input extraction')
    import shutil
    shutil.copytree(args.primitives.parent,args.output)
    result,raw,table=link_fonts(json.loads(args.primitives.read_text('utf-8')),args.pdf)
    for name,value in [('primitives.json',result),('pdf_operations.json',raw),('font-linkage-table.json',table)]:
        (args.output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['font_linkage'],ensure_ascii=False))
    if result['font_linkage']['unresolved_spans']:raise SystemExit(2)


if __name__=='__main__':main()
