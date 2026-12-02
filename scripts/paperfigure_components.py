"""Thin, standard-library launcher for the one maintained/frozen engine."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import zipfile


def resolve_engine(explicit):
    directory=Path(__file__).resolve().parent
    if explicit:
        root=Path(explicit).resolve();kind='explicit';archive=None
    elif (directory/'component_extraction/component_cli.py').is_file():
        root=directory.parent;kind='maintained-source';archive=None
    elif (directory/'component_cli.py').is_file():
        root=directory.parent.parent;kind='maintained-source';archive=None
    else:
        skill=directory.parent;assets=skill/'assets/component-extraction'
        manifest=json.loads((assets/'engine-manifest.json').read_text('utf-8'));bundle=assets/'engine.zip'
        archive=sha256(bundle.read_bytes()).hexdigest()
        if archive!=manifest['archive_sha256']:raise ValueError('冻结引擎ZIP哈希不匹配。')
        sidecar=assets/'engine.zip.sha256'
        if not sidecar.is_file() or sidecar.read_text('ascii').split()!=[archive,'engine.zip']:
            raise ValueError('engine.zip.sha256、manifest与实际冻结引擎不一致，请使用完整新包。')
        root=(Path.cwd()/'_scratchpad/paperfigure-engine'/archive[:16]).resolve();kind='frozen-distribution'
        if not root.exists():
            root.mkdir(parents=True)
            with zipfile.ZipFile(bundle) as z:
                for entry in z.infolist():
                    try:(root/entry.filename).resolve().relative_to(root)
                    except ValueError:raise ValueError('冻结包含非法路径。')
                z.extractall(root)
        for name,want in manifest['files'].items():
            path=root/name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest()!=want:raise ValueError('冻结源码校验失败：'+name)
    if not (root/'scripts/component_extraction/component_cli.py').is_file():raise ValueError('缺少5.2.1统一执行入口；请使用完整新包，不混用旧引擎。')
    return root,{'source':kind,'archive_sha256':archive,'root':str(root)}


def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8')
    outer=argparse.ArgumentParser(add_help=False);outer.add_argument('--engine-root',type=Path)
    options,argv=outer.parse_known_args()
    try:
        root,context=resolve_engine(options.engine_root);sys.path.insert(0,str(root))
        from scripts.component_extraction.component_cli import main as execute
        return execute(argv or ['--help'],engine_context=context)
    except (OSError,ValueError,ImportError,KeyError) as error:
        if '--help' in argv or '-h' in argv:
            print('统一入口：doctor；run --job 作业.json；extract、verify-record、link-fonts、locate、review、export、replay、catalogue、quality。')
            print('引擎当前不可用：'+str(error));return 0
        print(json.dumps({'schema_version':1,'action':argv[0] if argv else None,'status':'failed','exit_code':2,
            'error':{'code':'ENGINE_UNAVAILABLE','message':str(error)}},ensure_ascii=False,indent=2));return 2


if __name__=='__main__':raise SystemExit(main())
