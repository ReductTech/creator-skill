"""Python bridge to the same JavaScript group core used in the browser."""
import json
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree as ET
from .runtime_contract import ExecutionError


def _svg_inputs(request):
    """Read actual SVG viewBoxes; geometry/group transforms stay in shared JS."""
    p=request.get('parameters',{})
    if request.get('action')=='component_add':
        if not isinstance(p,dict):return
        svg=p.get('svg')
        if isinstance(svg,str):
            root=ET.fromstring(svg)
            if root.tag!='{http://www.w3.org/2000/svg}svg':raise ValueError('Expected standalone SVG')
            actual=[float(v) for v in root.get('viewBox','').replace(',',' ').split()]
            if p.get('viewBox') is not None and p['viewBox']!=actual:raise ValueError('Declared viewBox differs from actual SVG')
            p['viewBox']=actual


def operate(state,action,parameters=None,node_binary=None):
    request={'schema_version':1,'state':state,'action':action,'parameters':parameters or {}}
    return run_request(request,node_binary=node_binary)


def run_request(request,node_binary=None):
    if not isinstance(request,dict) or request.get('schema_version')!=1:
        raise ExecutionError('INVALID_GROUP_REQUEST','组合请求必须是 schema_version=1 的 JSON 对象。')
    request=json.loads(json.dumps(request));_svg_inputs(request)
    executable=node_binary or shutil.which('node')
    if not executable:raise ExecutionError('NODE_REQUIRED','组合接口需要 Node.js 22 或更高版本，以运行与浏览器相同的核心；不另写 Python 算法。')
    result=subprocess.run([str(executable),str(Path(__file__).with_name('web')/'group-cli.cjs')],
        input=json.dumps(request,ensure_ascii=False),capture_output=True,text=True,encoding='utf-8',timeout=60)
    try:answer=json.loads(result.stdout)
    except json.JSONDecodeError as error:raise ExecutionError('GROUP_RUNTIME_FAILED',result.stderr[-2000:] or 'JavaScript 核心未返回 JSON。') from error
    if result.returncode not in (0,2):raise ExecutionError('GROUP_RUNTIME_FAILED',result.stderr[-2000:])
    return answer
