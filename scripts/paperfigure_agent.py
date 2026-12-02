"""Use the current Agent session to inspect/edit a selected live Shuku component."""
import argparse
import json
from pathlib import Path
import urllib.request
import urllib.error


def call(base,route,value=None):
    request=urllib.request.Request(base.rstrip('/')+'/__paperfigure_agent'+route,
        data=json.dumps(value,ensure_ascii=False).encode() if value is not None else None,
        headers={'Content-Type':'application/json'})
    # Loopback bridge: never send figure data through an environment HTTP proxy.
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with client.open(request,timeout=30) as response:return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(error.read().decode('utf-8')) from None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',default='http://127.0.0.1:5176')
    parser.add_argument('--session',help='Explicit instance from sessions; omitted uses the most recently clicked figure')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('sessions');sub.add_parser('selection')
    run=sub.add_parser('run');run.add_argument('action');run.add_argument('--params',type=Path);run.add_argument('--output',type=Path)
    run.add_argument('--revision',type=int,help='Reject stale selection; default reads the current selection immediately before the operation')
    args=parser.parse_args()
    if args.command=='sessions':answer=call(args.url,'/sessions')
    else:
        selection=call(args.url,'/selection'+('?instance='+args.session if args.session else ''))
        if args.command=='selection':answer=selection
        else:
            parameters=json.loads(args.params.read_text('utf-8-sig')) if args.params else {}
            request={'action':args.action,'parameters':parameters,'expected_revision':args.revision if args.revision is not None else selection['revision']}
            if args.output and args.output.exists():raise RuntimeError('Output already exists; choose a new path to preserve history')
            answer=call(args.url,'/run',{'instance':selection['instance'],'request':request})
            if args.output:
                args.output.parent.mkdir(parents=True,exist_ok=True)
                args.output.write_text(json.dumps(answer,ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps({'output':str(args.output.resolve()),'status':'success'},ensure_ascii=False));return
    print(json.dumps(answer,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError) as error:
        print(json.dumps({'status':'error','error':str(error)},ensure_ascii=False));raise SystemExit(2)
