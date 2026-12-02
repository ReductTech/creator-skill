"""Standard-library-only runtime gate, provenance and structured compatibility errors."""
from functools import lru_cache
from hashlib import sha256
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import sys

ROOT=Path(__file__).resolve().parents[2]
CONTRACT_PATH=Path(__file__).with_name('runtime-contract.json')


class ExecutionError(RuntimeError):
    def __init__(self,code,message,exit_code=2,details=None):
        super().__init__(message);self.code=code;self.exit_code=exit_code;self.details=details or {}


def contract():return json.loads(CONTRACT_PATH.read_text('utf-8'))
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


@lru_cache(maxsize=1)
def engine_identity():
    files=[]
    for folder in ('component_extraction','visual_evaluation','common'):
        files += [p for p in (ROOT/'scripts'/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
    files += [ROOT/'scripts/media/capture_slides.py',ROOT/'scripts/requirements-capture.txt']
    hashes={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in sorted(files) if p.is_file()}
    return {'name':'paperfigure-component-extractor','version':contract()['engine_version'],'source_tree_sha256':sha256(canonical(hashes).encode()).hexdigest(),'files':len(hashes)}


def snapshot():
    rules=contract();packages={}
    for name in {**rules['core'],**rules['browser']}:
        try:packages[name]=metadata.version(name)
        except metadata.PackageNotFoundError:packages[name]=None
    return {'python':{'implementation':platform.python_implementation(),'version':platform.python_version()},
        'dependencies':packages,'platform':{'system':platform.system(),'machine':platform.machine()},'extractor':dict(engine_identity())}


def environment_report(profile='core',pip_proxy=None):
    rules=contract();actual=snapshot();required=dict(rules['core'])
    if profile=='browser':required.update(rules['browser'])
    rows={};errors=[]
    py_ok=actual['python']==rules['python']
    if not py_ok:errors.append('Python不符合要求：实际%s %s，要求%s %s。'%(
        actual['python']['implementation'],actual['python']['version'],rules['python']['implementation'],rules['python']['version']))
    for name,want in {**rules['core'],**rules['browser']}.items():
        have=actual['dependencies'][name];needed=name in required
        status='matched' if have==want else 'missing' if have is None else 'version_mismatch'
        rows[name]={'actual':have,'required':want,'required_for_this_profile':needed,'status':status}
        if needed and status!='matched':errors.append('%s%s；要求固定版本%s。'%(name,'未安装' if have is None else '实际版本为'+have,want))
    windows=sys.platform=='win32';python='.venv/Scripts/python.exe' if windows else '.venv/bin/python'
    create=['py','-3.13','-m','venv','.venv'] if windows else ['python3.13','-m','venv','.venv']
    install=[python,'-m','pip','install']
    if pip_proxy:install += ['--proxy',pip_proxy]
    install += ['-r','requirements.lock.txt']
    return {'status':'ready' if not errors else 'unsupported_environment','profile':profile,
        'python':{'actual':actual['python'],'required':rules['python'],'matched':py_ok,'executable':sys.executable},
        'dependencies':rows,'engine':actual['extractor'],'platform':actual['platform'],
        'platform_matches_locally_verified_platform':actual['platform']==rules['verified_platform'],
        'errors':errors,'repair':{'scope':'仅创建项目本地.venv；不自动执行，不修改全局环境。先确保启动器选中CPython 3.13.0，再执行以下命令并重新doctor。',
            'commands_argv':[create,install,[python,'scripts/paperfigure_components.py','doctor']],
            'python_note':'若启动器没有CPython 3.13.0，请先安装/提供该版本；-3.13不保证补丁版本，doctor会再次核对。',
            'proxy_note':'本机要求代理时，doctor可用--pip-proxy明确传入，生成相应pip修复命令。'},
        'validation_scope':'接口不依赖Agent厂商；当前完整验证记录仅代表本机声明的版本组合。'}


def require_environment(profile='core'):
    report=environment_report(profile)
    if report['status']!='ready':raise ExecutionError('ENVIRONMENT_UNSUPPORTED','；'.join(report['errors']),2,{'environment':report})
    return report


def relevant_environment(value):
    rules=contract()
    return {'python':value.get('python'),'dependencies':{k:value.get('dependencies',{}).get(k) for k in rules['core']},
        'extractor':{k:value.get('extractor',{}).get(k) for k in ('version','source_tree_sha256')}}


def data_digest(extraction):
    value={k:extraction[k] for k in ('source','figure','coordinate_space','fonts','primitives')}
    return sha256(canonical(value).encode()).hexdigest()


def require_record(extraction,resource_root=None):
    current=snapshot();producer=extraction.get('producer_environment')
    if producer and relevant_environment(producer)==relevant_environment(current):return 'producer_environment_matches'
    verified=extraction.get('compatibility_verification',{})
    if (verified.get('status')=='verified_against_original_pdf' and
            relevant_environment(verified.get('reader_environment',{}))==relevant_environment(current) and
            verified.get('data_sha256')==data_digest(extraction)):
        if resource_root:
            for name,want in verified.get('resource_sha256',{}).items():
                path=Path(resource_root)/name
                if not path.is_file() or sha256(path.read_bytes()).hexdigest()!=want:
                    raise ExecutionError('RECORD_RESOURCES_CHANGED','核验后资源发生变化或缺失，需保留原件并重新核验。',3,{'resource':name})
        return 'verified_reader_environment_matches'
    reason='旧记录没有提取环境版本信息，原生产版本未知，不能猜测。' if not producer else '记录的提取器/Python/关键依赖与当前固定环境不同，跨版本读取尚未核验。'
    raise ExecutionError('RECORD_COMPATIBILITY_UNVERIFIED',reason+' 请使用verify-record及原PDF核验到新目录；不兼容时恢复原记录注明的环境和原配套引擎，不覆盖ID或审核。',3,
        {'producer_environment':producer,'required_reader_environment':relevant_environment(current),
         'recovery':'未知生产版本不能靠猜测恢复。提供原环境清单，或用原PDF执行显式核验；分段序号变化不等于缺字。'})
