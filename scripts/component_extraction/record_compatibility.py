"""Explicit original-PDF verification; never infer a missing producer version."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .runtime_contract import ExecutionError,require_environment,snapshot,data_digest


def physical_record(p):return {k:v for k,v in p.items() if k not in ('source','font_runs')}


def resources(extraction,root):
    names={v['asset'] for v in extraction['fonts'].values() if v.get('asset')}
    names.update(p[k] for p in extraction['primitives'] for k in ('image_file','mask_file') if p.get(k))
    result={}
    for name in sorted(names):
        path=(Path(root)/name).resolve()
        try:path.relative_to(Path(root).resolve())
        except ValueError:raise ExecutionError('RESOURCE_PATH_INVALID','资源路径越过提取目录。')
        if not path.is_file():raise ExecutionError('RESOURCE_MISSING','缺少提取资源：'+name)
        result[name]=sha256(path.read_bytes()).hexdigest()
    return result


def verify_record(primitives,pdf,output):
    require_environment()
    primitives=Path(primitives);output=Path(output);source_root=primitives.parent.resolve()
    if output.exists():raise ExecutionError('OUTPUT_EXISTS','核验必须写入新目录，不能覆盖旧结果。')
    try:output.resolve().relative_to(source_root)
    except ValueError:pass
    else:raise ExecutionError('OUTPUT_INSIDE_INPUT','核验输出不能位于输入提取目录内。')
    original=json.loads(primitives.read_text('utf-8'));pdf=Path(pdf or original['source']['file']).resolve()
    if not pdf.is_file() or sha256(pdf.read_bytes()).hexdigest()!=original['source']['sha256']:
        raise ExecutionError('ORIGINAL_PDF_MISMATCH','原PDF不存在或SHA-256不匹配，不能核验旧记录。')
    from .pdf_primitive_extractor import extract_primitives
    from .pdf_font_linkage import link_fonts
    with TemporaryDirectory(prefix='pdf-record-verification-') as temp:
        fresh=extract_primitives(pdf,original['source']['page'],original['figure']['bbox'],Path(temp))
        old_map={p['primitive_id']:p for p in original['primitives']};new_map={p['primitive_id']:p for p in fresh['primitives']}
        changed=[]
        if list(old_map)!=list(new_map):changed.append({'reason':'primitive_id_or_order_difference'})
        for key in old_map.keys()&new_map.keys():
            a,b=old_map[key],new_map[key]
            if physical_record(a)!=physical_record(b):changed.append({'primitive_id':key,'reason':'physical_record_or_fingerprint_difference'})
            locations=('block','line','span','character')
            if {k:a['source'].get(k) for k in locations}!={k:b['source'].get(k) for k in locations}:
                changed.append({'primitive_id':key,'reason':'segmentation_location_difference'})
        if original['coordinate_space']!=fresh['coordinate_space'] or original['figure']!=fresh['figure']:
            changed.append({'reason':'coordinate_frame_difference'})
        old_resources=resources(original,source_root);fresh_resources=resources(fresh,Path(temp))
        if old_resources!=fresh_resources:changed.append({'reason':'original_font_or_image_resource_difference'})
        report={'schema_version':1,'producer_environment':original.get('producer_environment'),
            'producer_version_unknown':not bool(original.get('producer_environment')),'reader_environment':snapshot(),
            'pdf_sha256':original['source']['sha256'],'page':original['source']['page'],
            'checks':['original PDF SHA-256','all primitive IDs/order/physical records/fingerprints',
                'original segmentation locations','coordinate frame','original font and image bytes'],
            'differences':changed,'not_a_missing_glyph_diagnosis':True,'original_input_preserved':True}
        if changed:
            output.mkdir(parents=True);report['status']='needs_verification'
            (output/'compatibility-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            raise ExecutionError('RECORD_COMPATIBILITY_UNPROVEN','原PDF复核发现分段定位或图元/资源差异，兼容性尚未证明；这不是缺字判定。原件保留，未生成替代分组。',3,
                {'report':str(output/'compatibility-report.json'),'differences':changed[:20],
                 'recovery':'使用原记录注明的环境与原配套引擎；版本未知时提供原锁定清单，不猜版本。'})
        result=deepcopy(original);result['producer_environment']=original.get('producer_environment')
        result['compatibility_verification']={'status':'verified_against_original_pdf','reader_environment':snapshot(),
            'producer_version_unknown':not bool(original.get('producer_environment')),'original_primitives_sha256':sha256(primitives.read_bytes()).hexdigest(),
            'resource_sha256':old_resources,'evidence_checks':report['checks'],'data_sha256':data_digest(result)}
        result,raw,table=link_fonts(result,pdf)
        if result['font_linkage']['unresolved_spans']:
            raise ExecutionError('TEXT_EVIDENCE_UNRESOLVED','原PDF文字来源仍无法核验，不能迁移。',3,{'unresolved':result['font_linkage']['unresolved_spans']})
        result['compatibility_verification']['data_sha256']=data_digest(result)
        shutil.copytree(source_root,output)
        report.update(status='verified_against_original_pdf',primitive_count=len(result['primitives']),
            regenerated_font_links_from_original_pdf=True,component_ids_or_review_not_replaced=True)
        for name,value in [('primitives.json',result),('pdf_operations.json',raw),('font-linkage-table.json',table),('compatibility-report.json',report)]:
            (output/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'output':str(output),'primitives':str(output/'primitives.json'),'report':str(output/'compatibility-report.json'),
            'producer_version_unknown':report['producer_version_unknown'],'primitive_count':len(result['primitives'])}
