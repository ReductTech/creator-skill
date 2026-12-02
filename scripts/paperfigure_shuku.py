"""Install the generic native React adapter in an existing Shuku module.

Source scene/SVG bytes and the frozen Groups/clipboard engines are copied intact.
This adapter neither extracts PDFs nor infers groups nor redraws figures.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))


def install(module, scene_path, update=False):
    module = Path(module).resolve()
    if not (module / 'outlines.json').is_file():
        raise ValueError('Target must be an existing Shuku module with outlines.json')
    raw = Path(scene_path).read_bytes()
    scene = json.loads(raw.decode('utf-8-sig'))
    from scripts.component_extraction.component_scene import verify_scene_assembly
    verify_scene_assembly(scene)
    if scene.get('protocol') != 'paperfigure-scene-v1':
        raise ValueError('Expected paperfigure-scene-v1')
    for key, asset in scene['assets'].items():
        if key != 'svg-' + hashlib.sha256(asset['svg'].encode('utf-8')).hexdigest():
            raise ValueError('ASSET_HASH_MISMATCH: ' + key)
    target = module / 'components' / 'paperfigure'
    scene_target = module / 'assets' / 'paperfigure.scene.json'
    if (target.exists() or scene_target.exists()) and not update:
        raise ValueError('Adapter/scene already exists; snapshot it first, then use --update')
    if target.exists() or scene_target.exists():
        history = module / '_scratchpad/paperfigure-history' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        history.mkdir(parents=True)
        if target.exists(): shutil.copytree(target, history / 'paperfigure')
        if scene_target.exists(): shutil.copy2(scene_target, history / scene_target.name)
    target.mkdir(parents=True, exist_ok=True)
    for source in (ROOT / 'assets/shuku-react').glob('*'):
        if source.is_file():
            shutil.copy2(source, target / source.name)
    engine = target / 'engine'
    engine.mkdir(exist_ok=True)
    for name in ('component-groups.js', 'component-clipboard.js'):
        shutil.copy2(ROOT / 'scripts/component_extraction/web' / name, engine / name)
    scene_target.parent.mkdir(exist_ok=True)
    scene_target.write_bytes(raw)
    manifest = {'adapter': 'paperfigure-shuku-react-v1', 'protocol': scene['protocol'],
                'scene_sha256': hashlib.sha256(raw).hexdigest(),
                'source_assets': {k: hashlib.sha256(a['svg'].encode()).hexdigest() for k, a in scene['assets'].items()},
                'engines': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in engine.glob('*.js')}}
    (target / 'source-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return {'module': str(module), 'adapter': str(target), 'scene': str(scene_target),
            'components': sum(n['kind'] == 'component' for n in scene['nodes'].values()),
            'scene_bytes_preserved': scene_target.read_bytes() == raw}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module', required=True, type=Path)
    parser.add_argument('--scene', required=True, type=Path)
    parser.add_argument('--update', action='store_true')
    args = parser.parse_args()
    print(json.dumps(install(args.module, args.scene, args.update), ensure_ascii=False))


if __name__ == '__main__':
    main()
