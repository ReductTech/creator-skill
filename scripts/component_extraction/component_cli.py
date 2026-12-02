"""One standard-library CLI for every local Agent; heavy imports follow checks."""
import argparse
from contextlib import redirect_stdout,redirect_stderr
import io
import json
from pathlib import Path
import shutil
import sys

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]));__package__='scripts.component_extraction'

from .runtime_contract import ExecutionError,environment_report,require_environment,require_record


class Parser(argparse.ArgumentParser):
    def error(self,message):raise ExecutionError('INVALID_ARGUMENTS','参数错误：'+message)


def parser():
    root=Parser(description='所有Agent共用的本地入口；不依赖Skill自动加载。退出码0成功、2失败、3待核验。')
    sub=root.add_subparsers(dest='action',required=True)
    common=argparse.ArgumentParser(add_help=False);common.add_argument('--result',type=Path,help='可选结构化JSON报告路径')
    def action(name,description):return sub.add_parser(name,parents=[common],description=description,help=description)
    p=action('doctor','只读检查实际/要求版本和引擎哈希；缺依赖仍可运行，不自动安装。')
    p.add_argument('--profile',choices=('core','browser'),default='core');p.add_argument('--pip-proxy')
    p=action('run','从JSON作业文件执行，数据路径相对于作业文件。');p.add_argument('--job',type=Path,required=True)
    for name in ('extract','extract-primitives'):
        p=action(name,'从PDF提取到新目录；记录实际生产环境。');p.add_argument('--pdf',type=Path,required=True)
        p.add_argument('--page',type=int,required=True);p.add_argument('--bbox',type=lambda s:list(map(float,s.split(','))));p.add_argument('--output',type=Path,required=True)
    for name in ('verify-record','link-fonts'):
        p=action(name,'核验原PDF到新副本，不猜未知生产版本。' if name=='verify-record' else '按原PDF核对文字及非绘制空格。')
        p.add_argument('--primitives',type=Path,required=True);p.add_argument('--pdf',type=Path);p.add_argument('--output',type=Path,required=True)
    p=action('locate','只定位原记录；四角用region，其余范围用Figure局部bbox。')
    p.add_argument('--primitives',type=Path,required=True);p.add_argument('--candidates',type=Path,required=True)
    p.add_argument('--region',choices=('upper-right','upper-left','lower-right','lower-left'))
    p.add_argument('--bbox',type=lambda s:list(map(float,s.split(','))));p.add_argument('--text');p.add_argument('--output',type=Path,required=True)
    p=action('review','显式决策写入新审核，保留既有保护机制。')
    for name in ('primitives','candidates','decisions','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--existing-review',type=Path)
    for name in ('export','export-all','replay'):
        p=action(name,'按现有审核导出/原序回放，不自动确认候选。')
        p.add_argument('--primitives',type=Path,required=True);p.add_argument('--review',type=Path,required=True)
        p.add_argument('--output',type=Path,required=True);p.add_argument('--pdf',type=Path)
        p.add_argument('--stroke-device-matrix',type=float,nargs=6,help='Figure pt to physical device pixels [a b c d e f]; PDF hairline only. Default 96dpi DPR1.')
        if name=='export':p.add_argument('--component-id',action='append',required=True)
    p=action('separate','显式细化已确认图形/标签组合。')
    for name in ('primitives','review','candidates','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--component-id',action='append',required=True);p.add_argument('--graphic-name',default='独立图形');p.add_argument('--graphic-type',default='Other')
    p=action('catalogue','生成库条目/原实例索引。')
    for name in ('primitives','review','library','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--root-component-id',required=True)
    p=action('quality','复制完整提取样本后审计；visual-ids是JSON文件路径。')
    p.add_argument('--library-root',type=Path,required=True);p.add_argument('--visual-ids',type=Path);p.add_argument('--output',type=Path,required=True)
    p=action('library-page','从现有SVG库索引生成可复制组件库与复用画布，不重新提取/分组。')
    p.add_argument('--index',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=action('placement-example','读取已导出的原位放置清单，生成逐图元参考示例；不识别或重分组。')
    p.add_argument('--library',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=action('assemble-scene','唯一 PDF 场景入口；校验原实例 Placement、paint_layers、层级和源图元覆盖。')
    p.add_argument('--primitives',type=Path,required=True);p.add_argument('--library',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--scope',choices=('figure','selection'),default='figure')
    p=action('group-op','执行通用组合 JSON 操作；Python/浏览器调用同一 JavaScript 核心。')
    p.add_argument('--request',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=action('dom','使用同一现有浏览器对象清单工具。')
    p.add_argument('--html',required=True);p.add_argument('--selector');p.add_argument('--viewport',default='1600,900')
    p.add_argument('--device-scale-factor',type=float,default=1);p.add_argument('--wait-for');p.add_argument('--timeout-ms',type=int,default=30000)
    p.add_argument('--output',type=Path,required=True)
    return root


PATHS={'primitives','pdf','output','candidates','decisions','existing_review','review','library','library_root','visual_ids','result','index','request'}


def job_arguments(path):
    path=Path(path).resolve()
    try:job=json.loads(path.read_text('utf-8-sig'))
    except (json.JSONDecodeError,UnicodeError) as error:
        raise ExecutionError('INVALID_JOB','作业文件不是有效的UTF-8 JSON。') from error
    if not isinstance(job,dict):raise ExecutionError('INVALID_JOB','作业外层必须是JSON对象。')
    parameters=job.get('parameters')
    if not isinstance(parameters,dict):raise ExecutionError('INVALID_JOB','作业parameters必须是JSON对象；无参数时请使用{}。')
    if job.get('schema_version')!=1 or job.get('action') in (None,'run'):raise ExecutionError('INVALID_JOB','作业必须使用schema_version=1和具体action。')
    argv=[job['action']]
    for key,value in parameters.items():
        key=key.replace('-','_');flag='--'+key.replace('_','-')
        if value is None or value is False:continue
        if value is True:argv.append(flag);continue
        if key in PATHS:value=str((path.parent/value).resolve())
        if key=='stroke_device_matrix' and isinstance(value,list):
            argv.extend([flag,*map(str,value)]);continue
        if key in ('bbox','viewport') and isinstance(value,list):value=','.join(map(str,value))
        if isinstance(value,list):
            for item in value:argv.append(flag+'='+str(item))
        else:argv.append(flag+'='+str(value))
    result=job.get('result_file')
    return argv,(path.parent/result).resolve() if result else path.with_suffix('.result.json')


def read(path):return json.loads(Path(path).read_text('utf-8-sig'))


def preflight(args):
    if args.action not in ('doctor','run','verify-record','extract','extract-primitives','dom'):
        if getattr(args,'primitives',None):require_record(read(args.primitives),args.primitives.parent)
        elif args.action=='quality':
            for p in args.library_root.glob('*/primitives.json'):require_record(read(p),p.parent)


def dispatch(args):
    action=args.action
    if action=='assemble-scene':
        from .component_scene import write_scene
        return write_scene(args.primitives,args.library,args.output,scope=args.scope)
    if action=='group-op':
        from .group_api import run_request
        from ..visual_evaluation.common import new_output,write_json
        answer=run_request(read(args.request))
        if answer['status']!='success':raise ExecutionError(answer['error']['code'],answer['error']['message'])
        with new_output(args.output) as folder:
            write_json(folder/'operation-result.json',answer);write_json(folder/'scene.json',answer['state'])
            write_json(folder/'group-catalogue.json',answer['state']['catalogue'])
            if answer['result'].get('payload'):write_json(folder/'clipboard.json',answer['result']['payload'])
        return {'output':str(args.output),'operation':answer['action'],'verification':answer['verification'],'clipboard_mode':'data_only_no_OS_clipboard_access'}
    if action=='placement-example':
        from .examples.assemble_placement import write_example
        library=read(args.library)
        if not library.get('assembly_plan'):raise ExecutionError('PLACEMENT_MISSING','旧导出没有placement，请使用已核验记录重新导出到新目录。')
        return write_example(read(args.library.parent/library['assembly_plan']),args.library.parent,args.output)
    if action=='library-page':
        from .component_library_page import build_library_page
        from ..visual_evaluation.common import new_output
        with new_output(args.output) as folder:manifest=build_library_page(read(args.index),args.index.parent,folder)
        return {'output':str(args.output),'library_page':str(args.output/'组件库.html'),'reuse_canvas':str(args.output/'复用画布.html'),
            'material_entries':manifest['material_entries'],'source_components':manifest['source_components']}
    if action=='verify-record':
        from .record_compatibility import verify_record
        return verify_record(args.primitives,args.pdf,args.output)
    if action in ('extract','extract-primitives'):
        if action=='extract':
            from .run_extraction import run_extraction
            ex,groups=run_extraction(args.pdf,args.page,args.bbox,args.output)
            return {'output':str(args.output),'primitives':str(args.output/'primitives.json'),'candidates':str(args.output/'candidates.json'),
                'primitive_count':len(ex['primitives']),'candidate_count':len(groups['components'])}
        from .pdf_primitive_extractor import extract_primitives
        from ..visual_evaluation.common import new_output
        with new_output(args.output) as output:ex=extract_primitives(args.pdf,args.page,args.bbox,output)
        return {'output':str(args.output),'primitive_count':len(ex['primitives'])}
    if action=='link-fonts':
        from .pdf_font_linkage import link_fonts
        from ..visual_evaluation.common import write_json
        if args.output.exists():raise ExecutionError('OUTPUT_EXISTS','输出目录已经存在，请使用新目录。')
        try:args.output.resolve().relative_to(args.primitives.parent.resolve())
        except ValueError:pass
        else:raise ExecutionError('OUTPUT_INSIDE_INPUT','输出不能放在输入提取目录内。')
        result,raw,table=link_fonts(read(args.primitives),args.pdf)
        shutil.copytree(args.primitives.parent,args.output)
        if result.get('compatibility_verification'):
            from .runtime_contract import data_digest
            result['compatibility_verification']['data_sha256']=data_digest(result)
        for name,value in [('primitives.json',result),('pdf_operations.json',raw),('font-linkage-table.json',table)]:write_json(args.output/name,value)
        if result['font_linkage']['unresolved_spans']:raise ExecutionError('TEXT_LINKAGE_UNRESOLVED','仍有文字来源未核验，结果已保存。',3,{'output':str(args.output),'unresolved':result['font_linkage']['unresolved_spans']})
        return {'output':str(args.output),'primitives':str(args.output/'primitives.json'),'font_linkage':result['font_linkage']}
    if action in ('locate','review','export','replay'):
        from . import component_workbench as workbench
        return {'locate':workbench.locate,'review':workbench.make_review,'export':workbench.export_selected,'replay':workbench.replay}[action](args)
    if action=='export-all':
        from .component_exporter import export_components
        from ..visual_evaluation.common import new_output
        with new_output(args.output) as folder:lib=export_components(read(args.primitives),read(args.review),args.primitives.parent,folder,args.pdf,stroke_device_matrix=getattr(args,"stroke_device_matrix",None))
        return {'output':str(args.output),'exported':len(lib['components'])}
    if action=='catalogue':
        from .component_catalogue import write_catalogue
        from ..visual_evaluation.common import new_output
        with new_output(args.output) as folder:catalogue=write_catalogue(read(args.primitives),read(args.review),read(args.library),args.root_component_id,args.library.parent,folder)
        return {'output':str(args.output),'counts':catalogue['counts']}
    if action=='separate':
        from .component_catalogue import separation_plan
        from .component_workbench import make_review
        from ..visual_evaluation.common import write_json
        from tempfile import TemporaryDirectory
        plan,mapping=separation_plan(read(args.primitives),read(args.review),args.component_id,args.graphic_name,args.graphic_type)
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'decisions.json';write_json(file,plan)
            params=argparse.Namespace(primitives=args.primitives,candidates=args.candidates,decisions=file,existing_review=args.review,output=args.output)
            result=make_review(params)
        write_json(args.output/'separation-plan.json',plan);write_json(args.output/'split-map.json',mapping);return result
    if action=='quality':
        from .component_quality_validation import audit_library
        from ..visual_evaluation.common import new_output,write_json
        with new_output(args.output) as folder:
            result=audit_library(args.library_root.resolve(),folder,set(read(args.visual_ids)) if args.visual_ids else set())
            write_json(folder/'quality-data.json',result)
        return {'output':str(args.output),'audited_components':len(result['components'])}
    if action=='dom':
        from ..visual_evaluation.html_extractor import extract_html
        from ..visual_evaluation.common import new_output
        with new_output(args.output) as folder:
            result=extract_html(args.html,folder,selector=args.selector,viewport=tuple(map(int,args.viewport.split(','))),
                device_scale_factor=args.device_scale_factor,wait_for=args.wait_for,timeout_ms=args.timeout_ms)
        return {'output':str(args.output),'element_count':len(result['elements'])}
    raise ExecutionError('UNKNOWN_ACTION','未知操作：'+str(action))


def main(argv=None,engine_context=None):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8')
    receipt=None;action=None;environment=None;logs=io.StringIO()
    try:
        args=parser().parse_args(sys.argv[1:] if argv is None else argv);action=args.action;receipt=args.result
        if args.action=='run':
            native,default_receipt=job_arguments(args.job);receipt=receipt or default_receipt
            args=parser().parse_args(native);action=args.action
        if action=='doctor':
            environment=environment_report(args.profile,args.pip_proxy)
            if engine_context:environment['engine'].update(engine_context)
            code=0 if environment['status']=='ready' else 2
            result={'schema_version':1,'action':'doctor','status':'success' if code==0 else 'failed','exit_code':code,'environment':environment}
            if code:result['error']={'code':'ENVIRONMENT_UNSUPPORTED','message':'；'.join(environment['errors'])}
        else:
            environment=require_environment('browser' if action in ('quality','dom') else 'core')
            if engine_context:environment['engine'].update(engine_context)
            preflight(args)
            with redirect_stdout(logs),redirect_stderr(logs):outputs=dispatch(args)
            code=0;result={'schema_version':1,'action':action,'status':'success','exit_code':0,'outputs':outputs,'environment':environment}
    except ExecutionError as error:
        code=error.exit_code;result={'schema_version':1,'action':action,'status':'needs_verification' if code==3 else 'failed','exit_code':code,
            'error':{'code':error.code,'message':str(error),'details':error.details}}
    except (OSError,ValueError,RuntimeError,KeyError,ImportError,TypeError) as error:
        code=2;result={'schema_version':1,'action':action,'status':'failed','exit_code':2,'error':{'code':'PROCESSING_FAILED','message':str(error)}}
    if logs.getvalue():result['processing_log']=logs.getvalue()
    if receipt:
        receipt=Path(receipt);receipt.parent.mkdir(parents=True,exist_ok=True);receipt.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        result['result_file']=str(receipt)
    print(json.dumps(result,ensure_ascii=False,indent=2));return code


if __name__=='__main__':raise SystemExit(main())
