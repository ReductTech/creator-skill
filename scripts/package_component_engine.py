"""Freeze the maintained engine for distribution; contains no recognition logic."""
import argparse
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import zipfile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine-root',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    root=args.engine_root.resolve();out=args.output_dir.resolve()
    files=[]
    for name in ('scripts/component_extraction','scripts/visual_evaluation','scripts/common'):
        if not (root/name).is_dir():parser.error('Missing maintained engine directory: '+name)
        files.extend(p for p in (root/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
    files.extend(root/p for p in ('scripts/media/capture_slides.py','scripts/requirements-capture.txt'))
    if any(not p.is_file() for p in files):parser.error('Missing capture dependency')
    out.mkdir(parents=True,exist_ok=True)
    archive=out/'engine.zip'
    previous=sha256(archive.read_bytes()).hexdigest() if archive.exists() else None
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(set(files)):
            info=zipfile.ZipInfo(p.relative_to(root).as_posix(),date_time=(2020,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,p.read_bytes())
    versions={}
    for package in ('PyMuPDF','pypdf','fonttools','Pillow','playwright'):
        try:versions[package]=importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:versions[package]='not_installed'
    manifest={'schema_version':1,'archive_sha256':sha256(archive.read_bytes()).hexdigest(),
              'previous_archive_sha256':previous,
              'files':{p.relative_to(root).as_posix():sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))},
              'distribution_policy':'冻结分发快照；唯一维护源为原PaperFigure引擎，不在Skill缓存中维护第二套算法。',
              'dependencies_used':versions}
    (out/'engine-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    sidecar=out/'engine.zip.sha256'
    sidecar.write_text(manifest['archive_sha256']+'  engine.zip\n',encoding='ascii')
    assert sidecar.read_text(encoding='ascii').split()[0]==sha256(archive.read_bytes()).hexdigest()
    with zipfile.ZipFile(archive) as z:
        if z.testzip():raise ValueError('Archive CRC verification failed')
        for name,expected in manifest['files'].items():
            if sha256(z.read(name)).hexdigest()!=expected:raise ValueError('Archive hash mismatch: '+name)
    print(json.dumps({'archive':str(archive),'files':len(files),'sha256':manifest['archive_sha256']},ensure_ascii=False))


if __name__=='__main__':main()
