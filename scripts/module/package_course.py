#!/usr/bin/env python3
"""Convert images and references in staging by default, then check and deliver a sibling ZIP.

Automatically runs available Python/Node/build/browser checks in isolated snapshots.
Missing dependencies use saved one-time installation consent. Never uploads.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import tempfile
import zipfile
import os
import shutil
from contextlib import contextmanager

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'common')]
from skzip import digest
from module.source_inputs import check_evidence_directory, default_output
from module.source_checks import inspect_collection
from module.source_prepare import prepare_images
from module.source_media import prepare_media
from media.capture_slides import load_actions
from module.source_archive import write_source_archive
from module.source_report import start_report, record_stage, finish_report, preview_verified
from module.local_validation import capabilities, dependency_gate, node_references, local_checks
from _common import get_target_root, resolve_module
from media.prepare_videos import EXTENSIONS as VIDEO_EXTENSIONS
from media.prepare_audio import EXTENSIONS as AUDIO_EXTENSIONS
from common.image_policy import IMAGE_SUFFIXES
SKILL_ROOT = Path(__file__).resolve().parents[2]


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('directories', nargs='+', type=Path,
                        help='Module, modules directory, project root, or several directories; output is placed beside the modules')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--copy', action='store_true', default=True, help='Convert images in staging (default)')
    mode.add_argument('--in-place', dest='copy', action='store_false', help='Rewrite source references and delete replaced originals, even if later checks fail')
    parser.add_argument('--ffmpeg', default='ffmpeg', help='FFmpeg executable name or path; only needed for audio/video')
    parser.add_argument('--ffprobe', default='ffprobe', help='ffprobe executable name or path; only needed for audio/video')
    parser.add_argument('--checks', choices=['auto','basic','prepare'], default=os.environ.get('CREATOR_SKILL_CHECK_MODE','auto'), help='auto: run every available check; basic only at explicit user request; prepare requires real compiler rendering')
    parser.add_argument('--shuku-root', type=Path, help='Optional local Shuku runtime/build checkout')
    parser.add_argument('--actions', type=Path, help='Authorized course-specific browser actions JSON; otherwise check default states')
    return parser


@contextmanager
def reserve_output(directories):
    while True:
        output = default_output(directories)
        lock = output.with_suffix('.lock')
        try:
            with lock.open('x', encoding='utf-8') as stream:
                stream.write(str(os.getpid()))
            break
        except FileExistsError:
            continue
    try:
        yield output
    finally:
        lock.unlink(missing_ok=True)


def export_source(directories, *, ffmpeg='ffmpeg', ffprobe='ffprobe', checks=None, project=None, shuku=None, actions=None, copy=True):
    """Reserve unique outputs so simultaneous windows never overwrite each other's reports."""
    project = project or os.environ.get('CREATOR_SKILL_PROJECT_ROOT')
    if project:
        root = get_target_root(Path(project).resolve())
        directories = [(root / p).resolve() for p in directories]
        module = os.environ.get('CREATOR_SKILL_PACK_MODULE')
        selected = resolve_module(module, root, include_live=True)[0] if module else None
        if any(not p.is_relative_to(root) or (selected and p != selected) for p in directories):
            started=time.monotonic();report=start_report(directories,None)
            report['issues']['serious'].append({'code':'CONTEXT_SCOPE','message':'输入超出指定工程或课件范围。'})
            return finish_report(report,started,'error')
    with reserve_output(directories) as output:
        return _export_source(directories, output, ffmpeg=ffmpeg, ffprobe=ffprobe,
                              checks=checks or os.environ.get('CREATOR_SKILL_CHECK_MODE','auto'), shuku=shuku, actions=actions, copy=copy)


def group_actions(path, files):
    """Resolve each requested page to exactly one course before touching any media."""
    plan = load_actions(path)
    grouped = {}
    seen = set()
    for name, file in files.items():
        if name.count('/') != 2 or not name.endswith('/outlines.json'):
            continue
        outline = json.loads(file.read_text(encoding='utf-8-sig'))
        if not (outline.get('ppt') or {}).get('entry'):
            continue
        for page in outline['pages']:
            slide = page['id']
            if slide not in plan:
                continue
            if slide in seen:
                raise ValueError(f'--actions 页面 {slide} 匹配多门课，请指定 --module。')
            seen.add(slide)
            grouped.setdefault(name.split('/')[1], {})[slide] = plan[slide]
    if plan.keys() - seen:
        raise ValueError('--actions 找不到指定的演示页面：' + ', '.join(sorted(plan.keys() - seen)))
    return grouped


def _export_source(directories, output, *, ffmpeg, ffprobe, checks, shuku, actions, copy=True):
    """Pass one inventory through the pipeline; severe errors block the whole request."""
    started = time.monotonic()
    report = start_report(directories, output)
    stage, stage_started = 'source-checks', time.monotonic()
    try:
        files, inspection = inspect_collection(directories)
        report.update({key: value for key, value in inspection.items() if key != 'coverage'})
        report['sourceCheckCoverage'] = inspection['coverage']
        report['issues']['warnings'].extend(inspection['warnings'])
        report['issues']['serious'].extend(inspection['serious'])
        report['issues']['serious'].extend({'stage': stage, **item} for item in inspection['rejectedModules'])
        if not files and not report['issues']['serious']:
            report['issues']['serious'].append({'stage': stage, 'reason': 'No valid module source'})
        blocked = bool(report['issues']['serious'])
        record_stage(report, stage, stage_started, 'failed' if blocked else 'passed',
                     moduleCount=inspection['moduleCount'], rejectedModuleCount=inspection['rejectedModuleCount'])
        if blocked:
            return finish_report(report, started, 'failed')
        report['coverage']['sourceChecks'] = True
        live = [name for name in files if name.count('/') == 2 and name.endswith('/live.json')]
        if live and (actions is not None or (checks == 'prepare' and inspection['moduleCount'] != 1)):
            raise ValueError('演播提交请单独选择一个工程，不支持演示的 --actions。')
        if live and checks != 'prepare':
            report['issues']['warnings'].append({'code':'LIVE_PREVIEW_UNVERIFIED',
                'path':live[0], 'message':'尚未执行演播逐场景渲染检查。',
                'repair':'请在 Live 播放器核对时间轴、配音与字幕。'})
        if actions is not None:
            stage, stage_started = 'interaction-plan', time.monotonic()
            report['coverage']['interactions'] = False
            if checks == 'basic':
                raise ValueError('--actions 需要浏览器，请改用 creator prepare 或 pack --checks auto。')
            actions = group_actions(actions, files)
            record_stage(report, stage, stage_started, 'passed', pageCount=sum(map(len, actions.values())))
        original_outline = next((path for name,path in files.items() if name.endswith(('/outlines.json','/live.json')) and name.count('/')==2),None)
        source_shared = next((p for p in [original_outline.parent.parent/'shared' if original_outline else SKILL_ROOT/'shared', SKILL_ROOT/'shared']
                              if (p/'style.json').is_file()),None)
        capability = None
        if checks in ('auto','prepare') and len(live) != inspection['moduleCount']:
            has_media = any(path.suffix.lower() in VIDEO_EXTENSIONS|AUDIO_EXTENSIONS and
                            (path.suffix.lower()!='.ts' or '/assets/' in name) for name,path in files.items())
            buildable = any(json.loads(path.read_text(encoding='utf-8-sig')).get('entry') or json.loads(path.read_text(encoding='utf-8-sig')).get('ppt',{}).get('entry')
                            for name,path in files.items() if name.endswith('/outlines.json') and name.count('/')==2)
            capability = capabilities(shuku=shuku, media=has_media, buildable=buildable,
                                      images=any(path.suffix.lower() in IMAGE_SUFFIXES for path in files.values()))
            if has_media and shutil.which(ffmpeg) and shutil.which(ffprobe):
                capability['missing'] = [m for m in capability['missing'] if m!='ffmpeg']
            report['capabilities'] = capability
            report['dependencySetup'] = dependency_gate(capability)
            if report['dependencySetup']['blockedForSetup']:
                return finish_report(report, started, 'needs-input' if report['dependencySetup']['policy']['installation']=='pending' else 'needs-setup')
        stage, stage_started = 'media-and-references', time.monotonic()
        with tempfile.TemporaryDirectory(prefix='creator-images-') as temporary:
            if inspection.get('styleRegistry'):
                registry = Path(temporary)/'course-styles.json'
                registry.write_text(json.dumps(inspection['styleRegistry'], ensure_ascii=False), encoding='utf-8')
                files['course-styles.json'] = registry
            reference_runner = (lambda f,c,d:node_references(f,c,d,capability)) if capability and capability['available']['typescript'] else None
            files, report['media'], report['images'] = prepare_media(files, Path(temporary), ffmpeg=ffmpeg, ffprobe=ffprobe, reference_runner=reference_runner, in_place=not copy)
            for item in report['media']['issues']:
                report['issues']['serious' if item.get('blocking') else 'warnings'].append(item)
            blocked = bool(report['issues']['serious'])
            record_stage(report, stage, stage_started, 'failed' if blocked else 'passed',
                         counts=report['media']['counts'], replacements=report['media']['references']['replacements'])
            if blocked:
                return finish_report(report, started, 'failed')
            files, _ = prepare_images(files, Path(temporary))
            if live and checks == 'prepare':
                from module.live_validation import check_live
                stage, stage_started = 'live-rendering', time.monotonic()
                try:
                    files = check_live(files, live[0], Path(temporary)/'live-preview')
                except ImportError as exc:
                    raise RuntimeError('演播验收需要 Playwright 和 Chromium') from exc
                report['coverage'].update(localBuild=True, rendering=True, liveScenes=True)
                report['localChecks'] = {'coverage': {'localBuild':True, 'rendering':True, 'standaloneRendering':True},
                                         'checks':[{'check':'live-scenes','status':'passed'}]}
                record_stage(report, stage, stage_started, 'passed')
            if capability:
                stage, stage_started = 'local-checks', time.monotonic()
                evidence = check_evidence_directory(directories[0], output)
                files, report['localChecks'] = local_checks(files, Path(temporary), capability, evidence, shared=source_shared, actions=actions)
                if live:
                    report['localChecks']['coverage'].update(localBuild=False, rendering=False, standaloneRendering=False)
                for item in report['localChecks']['issues']:
                    report['issues']['serious' if item.get('blocking') else 'warnings'].append(item)
                report['coverage'].update(localBuild=report['localChecks']['coverage']['localBuild'], rendering=report['localChecks']['coverage']['rendering'])
                if actions:
                    report['coverage']['interactions'] = report['localChecks']['coverage'].get('interactions') is True
                    if not report['coverage']['interactions'] and not report['issues']['serious']:
                        report['issues']['serious'].append({
                            'code':'INTERACTIONS_REQUIRED', 'stage':stage,
                            'message':'指定的交互未全部通过，不能生成 ZIP。请核对动作、预览环境和页面结果。',
                            'repair':'查看 localChecks 的交互记录，修复后用原 --actions 文件重试。',
                        })
                if checks == 'prepare' and not preview_verified(report):
                    report['issues']['serious'].append({
                        'code':'SUBMISSION_PREVIEW_REQUIRED', 'stage':stage,
                        'message':'官网编译器预览未全部通过，请检查播放器依赖和逐页渲染报告。',
                        'repair':'creator doctor --group preview',
                    })
                blocked = bool(report['issues']['serious'])
                record_stage(report,stage,stage_started,'failed' if blocked else 'passed')
                if blocked: return finish_report(report,started,'failed')
            stage, stage_started = 'archive-and-integrity', time.monotonic()
            producer = {'name': 'creator-skill/course.pack', 'revision': digest(Path(__file__).read_bytes())}
            # Never embed local absolute paths in the uploaded report.
            result = write_source_archive(files, {'modules': inspection['modules'], 'images': report['images']}, output, producer)
        report.update(result)
        report['outputCreated'] = True
        report['coverage']['zipIntegrity'] = True
        record_stage(report, stage, stage_started, 'passed', files=result['files'], zipBytes=result['zipBytes'])
        return finish_report(report, started, 'passed')
    except (ValueError, OSError, RuntimeError, UnicodeError, zipfile.BadZipFile) as error:
        record_stage(report, stage, stage_started, 'failed', message=str(error))
        if stage == 'interaction-plan':
            report['issues']['serious'].append({'code':'INVALID_ACTIONS', 'stage':stage, 'path':str(actions),
                'message':str(error), 'repair':'核对 --actions JSON 文件路径、页面 UUID 和动作字段。'})
        else:
            report['issues']['serious'].append({'stage': stage, 'reason': str(error)})
        return finish_report(report, started, 'error')


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = export_source(args.directories, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe,
                               checks=args.checks, shuku=args.shuku_root, actions=args.actions, copy=args.copy)
    except (ValueError, OSError) as error:
        started = time.monotonic()
        result = start_report(args.directories, None)
        result['issues']['serious'].append({'stage': 'output-location', 'reason': str(error)})
        record_stage(result, 'output-location', started, 'failed', message=str(error))
        result = finish_report(result, started, 'error')
    # One compact agent-facing document; full conversions and diagnostics are on disk.
    from module.source_report import agent_summary
    print(json.dumps(agent_summary(result), ensure_ascii=False, allow_nan=False))
    return 0 if result['status'] == 'passed' else 3 if result['status'] in {'needs-input','needs-setup'} else 1 if result['status'] == 'failed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
