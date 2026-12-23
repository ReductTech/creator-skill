"""Preview media or produce a separate course source copy with migrated references."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.image_policy import IMAGE_SUFFIXES
from media.prepare_audio import EXTENSIONS as AUDIO
from media.prepare_videos import EXTENSIONS as VIDEO
from module.local_validation import node_references
from module.source_checks import inspect_collection
from module.source_media import prepare_media


def compress(args):
    source = args.directory.resolve()
    files, inspection = inspect_collection([source])
    if inspection['status'] != 'passed':
        return inspection
    if not args.apply:
        types = Counter(p.suffix.lower() for p in files.values()
                        if p.suffix.lower() in IMAGE_SUFFIXES | AUDIO | VIDEO
                        and not p.name.lower().endswith('.d.mts')
                        and (p.suffix.lower() != '.ts' or 'assets' in p.parts))
        return {'status': 'dry-run', 'mediaByExtension': dict(types), 'modules': inspection['moduleCount']}
    if not args.output:
        raise ValueError('请用 --output 指定新的输出目录')
    output = args.output.resolve()
    if output.is_relative_to(source) or output.exists():
        raise ValueError('请指定原课程之外尚不存在的输出目录')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.creator-media-') as tmp:
        work = Path(tmp)
        node = shutil.which('node')
        runner = (lambda f,c,d: node_references(f,c,d,{'node':node})) if node else None
        result, report, _ = prepare_media(files, work, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe,
                                          reference_runner=runner, in_place=False)
        if report['status'] != 'passed':
            return report
        staged = work / 'result'
        for name, file in result.items():
            dest = (staged / name).resolve()
            if not dest.is_relative_to(staged):
                raise ValueError('无效的课程文件路径')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
        if inspection.get('styleRegistry'):
            (staged/'course-styles.json').write_text(json.dumps(inspection['styleRegistry']), encoding='utf8')
        staged.rename(output)
        report['output'] = str(output)
        report['warnings'] = inspection['warnings']
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--dry-run', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--ffprobe', default='ffprobe')
    try:
        result = compress(parser.parse_args())
    except (ValueError, RuntimeError, OSError) as error:
        result = {'status':'error', 'error':str(error)}
    print(json.dumps(result, default=str))
    return {'passed':0, 'dry-run':0, 'failed':1}.get(result['status'], 2)


if __name__ == '__main__':
    raise SystemExit(main())
