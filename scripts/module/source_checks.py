#!/usr/bin/env python3
"""Inspect course source metadata, UTF-8 and literal local imports using Python.

No compilation, source execution, dependency installation or security certification.
Independently callable; returns valid modules, rejected inputs and warnings.
"""
import argparse
import json
from pathlib import Path
import posixpath
import re
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'common')]
from course_metadata import module_errors
from module.source_inputs import discover_modules, source_paths
from module.course_manifest import read_course
from common.submission_policy import outside_assets_violation, issue, OUTSIDE_ASSETS_LIMIT, high_risk_reason
from module.source_styles import custom_style, DEFAULT_STYLE
from skzip import MAX_FILE_BYTES, MAX_BYTES, MAX_FILES

CODE = {'.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.css'}
IMPORT = re.compile(r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)['"](\.[^'"\r\n]+)['"]''')


def local_reference(source_name: str, reference: str) -> str | None:
    """Normalize a literal against inventory names without filesystem access.

    Quoted source text may be arbitrary code, not a valid OS path. Never pass
    it to Path.resolve/stat; inventory matching also handles ?raw and fragments.
    """
    value = reference.split('?', 1)[0].split('#', 1)[0].replace('\\', '/')
    if not value or value.startswith('/') or re.match(r'^[a-zA-Z][\w+.-]*:', value):
        return None
    target = posixpath.normpath(posixpath.join(posixpath.dirname(source_name), value))
    return None if target == '..' or target.startswith('../') else target


def inspect_module(module, files):
    """Use the existing Python metadata contract; missing runtime code is not built."""
    doc = read_course(module)
    if 'scenes' in doc and any(name.startswith('pages/') for name in files):
        raise ValueError('Live module contains a pages/ folder; move scene components to scenes/ or remove unreferenced leftovers')
    def exists(entry):
        return isinstance(entry, str) and entry in files
    errors = module_errors(doc, module.name, complete=True, exists=exists)
    if errors:
        raise ValueError('; '.join(errors))
    if 'live.json' in files:
        required = [s.get('entry') for s in doc['scenes']]
        if any(not isinstance(entry, str) or not entry.endswith('.tsx') for entry in required):
            raise ValueError('live.json requires a TSX entry for every scene')
        if 'captions' in doc and 'subtitles' in doc and doc['captions'] != doc['subtitles']:
            raise ValueError('live.json has conflicting subtitle paths')
        required.extend(doc[key] for key in ('overlay', 'subtitles') if key in doc)
        required.extend(s['thumbnail'] for s in doc['scenes'] if 'thumbnail' in s)
        if doc.get('audio') is not None:
            audio = doc['audio']
            track = audio.get('file') if isinstance(audio, dict) else None
            if not isinstance(track, str) or not track.startswith(('assets/', 'audio/')):
                raise ValueError('live.json audio.file must be in assets/ or audio/')
            required.append(track)
        for key in ('captions', 'subtitles'):
            if key in doc:
                ref = doc[key]
                if not isinstance(ref, str) or not ref.startswith(('assets/', 'subtitles/')) or not ref.endswith(('.json', '.vtt')):
                    raise ValueError('live.json subtitles must be JSON or WebVTT in assets/ or subtitles/')
        if doc.get('captions') is not None:
            required.append(doc['captions'])
        for reference in required:
            if not exists(reference):
                raise ValueError(f'live.json references missing file: {reference}')
    warnings = []
    if 'live.json' not in files and not doc.get('entry') and not (doc.get('ppt') or {}).get('entry'):
        warnings.append({'kind': 'outline-only', 'module': module.name,
                         'message': 'Source draft; server determines import eligibility'})
    units = doc.get('scenes', doc.get('pages', []))
    missing = 0 if 'scenes' in doc else sum('assets/shuku-thumbnails/' + page['id'] + '.webp' not in files for page in units)
    for name, path in files.items():
        if path.suffix.lower() not in CODE or path.stat().st_size > MAX_FILE_BYTES:
            continue
        try:
            text = path.read_text(encoding='utf-8-sig')
        except UnicodeError as error:
            invalid = ValueError('源码必须使用 UTF-8 编码，请转换该文件编码后重新打包。')
            invalid.path = str(path)
            invalid.code = 'SOURCE_ENCODING_INVALID'
            raise invalid from error
        if '\x00' in text:
            invalid = ValueError('源码包含 NUL 字节，请检查该文件是否为错误编码或伪装二进制。')
            invalid.path = str(path)
            invalid.code = 'SOURCE_NUL_BYTE'
            raise invalid
        for reference in IMPORT.findall(text):
            if any(p.casefold() == 'shared' for p in reference.replace('\\', '/').split('/')):
                continue
            target = local_reference(name, reference)
            candidates = ([] if target is None else
                          [target, *(target + ext for ext in CODE | {'.json'}),
                           *(target + '/index' + ext for ext in CODE)])
            if not any(candidate in files for candidate in candidates):
                warnings.append({'kind': 'unverified-import', 'module': module.name,
                                 'path': name, 'reference': reference})
    return {'id': doc['id'], 'title': doc.get('title') or '未命名标题',
            'units': len(units), 'pages': len(units) if 'scenes' not in doc else 0, 'scenes': len(units) if 'scenes' in doc else 0, 'files': len(files), 'missingThumbnails': missing}, warnings


def inspect_collection(directories):
    """Discover and check once; return the collected inventory for the next stage."""
    modules, shared = discover_modules(directories)
    files, accepted, rejected, warnings, identities = {}, [], [], [], set()
    serious, exclusions, passed = [], [], 0
    styles, default_styles = {}, set()
    for module in modules:
        try:
            excluded = []
            local = source_paths(module, [module], shared, excluded)
            for row in excluded:
                exclusions.append({'module': module.name, **row})
                warnings.append(issue('FILE_EXCLUDED', 'modules/'+module.name+'/'+row['path'],
                    '黑名单文件已从交付清单排除，原文件未删除。',
                    '此类型不允许入包；继续打包，如课件依赖它，后续构建或运行可能失败。',
                    '检查课件是否依赖此文件；需要其数据时改为允许的静态资源。', reason=row['reason']))
            for shared_name in [name for name in local if any(part.casefold() == 'shared' for part in name.split('/'))]:
                local.pop(shared_name)
            for name, path in local.items():
                if path.stat().st_size > MAX_FILE_BYTES:
                    serious.append(issue('FILE_TOO_LARGE', 'modules/'+module.name+'/'+name,
                        '文件超过 128 MiB 单文件上限。', '本地和服务器均不能接收此文件。',
                        '压缩或拆分资源后重新打包。', size=path.stat().st_size, limitBytes=MAX_FILE_BYTES))
                if outside_assets_violation(name, path.stat().st_size):
                    serious.append(issue('FILE_OUTSIDE_ASSETS', 'modules/'+module.name+'/'+name,
                        '非白名单文件超过 100 KiB，位于课件 assets/ 外。',
                        '服务器会拒绝导入。', '移至本课件 assets/，同步更新引用；不要改扩展名规避规则。',
                        size=path.stat().st_size, limitBytes=OUTSIDE_ASSETS_LIMIT, module=module.name))
                else:
                    passed += 1
            # Excluded dependencies warn; packaging never executes these files.
            excluded_names = {row['path'] for row in excluded}
            for name, path in local.items():
                if not excluded_names:
                    break
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
                if path.suffix.lower() not in CODE | {'.json', '.html', '.svg'}:
                    continue
                text = path.read_text(encoding='utf-8-sig')
                asset_starts = {m.end() for m in re.finditer(
                    r'''\b(?:moduleAssetUrl|moduleJson)\s*\(\s*(?=['"])''', text)}
                for match in re.finditer(r'''[\"']([^\"'\r\n]+)[\"']''', text):
                    value = match.group(1)
                    clean = value.split('?', 1)[0].split('#', 1)[0]
                    relative = local_reference(name, value)
                    asset = local_reference('assets/_', value) if match.start() in asset_starts else None
                    if clean in excluded_names or relative in excluded_names or asset in excluded_names:
                        warnings.append(issue('EXCLUDED_FILE_REFERENCED', 'modules/'+module.name+'/'+name,
                            '源码引用了禁止打包的文件。', '文件已排除，继续交付会造成缺失资源或构建失败。',
                            '移除该依赖，或提取为允许的静态数据后更新引用。',
                            reference=value, line=text.count('\n', 0, match.start())+1, module=module.name))
            record, notes = inspect_module(module, local)
            dependencies, style, selected = custom_style(module, warnings=warnings, exclusions=exclusions)
            if style:
                styles[style['id']] = style
                for logical, physical in dependencies.items():
                    if logical in files and files[logical].read_bytes() != physical.read_bytes():
                        raise ValueError('同一风格 UUID 对应不同源码：'+style['id'])
                    files[logical] = physical
            outline = read_course(module)
            if not outline.get('style_id'):
                default_styles.add(selected)
            if record['id'] in identities:
                raise ValueError('Duplicate module identity from multiple directories')
            identities.add(record['id'])
            accepted.append(record)
            passed += 1
            warnings.extend(notes)
            files.update({'modules/' + module.name + '/' + name: path for name, path in local.items()})
        except (ValueError, OSError, UnicodeError, TypeError, KeyError) as error:
            rejected.append({'directory': str(module), 'module':module.name,
                'path':getattr(error, 'path', None) or getattr(error, 'filename', None) or str(module/('live.json' if (module/'live.json').is_file() else 'outlines.json')),
                'code':getattr(error, 'code', 'MODULE_SOURCE_INVALID'),
                'line':getattr(error, 'lineno', None), 'column':getattr(error, 'colno', None),
                'reason': str(error)})
    if len(default_styles) > 1:
        serious.append(issue('STYLE_DEFAULT_CONFLICT', 'course-styles.json',
            '所选课件依赖不同的默认风格。', '合并后无法确定每门课使用哪个风格。',
            '在每门课 outlines.json 中显式填写 style_id 后重新打包。'))
    if len(files) >= MAX_FILES or sum(path.stat().st_size for path in files.values()) > MAX_BYTES:
        serious.append(issue('SOURCE_LIMIT_EXCEEDED', '', '文件数量或源码总量超过提交上限。',
            '不能进入图片加工和归档。', '减少所选课件范围，排除非交付文件，确保少于 10000 个文件、总量不超过 1 GiB。'))
    registry = {'schema':1, 'default_style':next(iter(default_styles), next(iter(styles), DEFAULT_STYLE)), 'styles':list(styles.values())}
    high_risk = []
    for name in sorted(files):
        reason = high_risk_reason(name)
        if reason:
            high_risk.append({'path': name, 'riskLevel': 'high', 'reason': reason})
            warnings.append(issue('HIGH_RISK_FILE', name,
                '允许交付的高危文件：Python 源码或二进制数据。',
                '文件保留在包中；本地不执行，服务器必须独立进行安全审核。',
                '确认该依赖确有必要；超过 100 KiB 必须放在所属课件或风格的 assets/。',
                riskLevel='high', reason=reason))
    return files, {'status': 'passed' if accepted and not rejected and not serious else 'failed', 'modules': accepted,
                   'highRiskFiles': high_risk, 'riskLevel': 'high' if high_risk else 'unassessed',
                   'moduleCount': len(accepted), 'rejectedModuleCount': len(rejected),
                   'rejectedModules': rejected, 'excludedShared': sorted(set(shared)),
                   'serious': serious, 'excludedFiles': exclusions, 'passedCheckCount': passed,
                   'styleRegistry': registry if styles else None,
                   'warningCount': len(warnings), 'warnings': warnings,
                   'coverage': 'Metadata, declared local entries, UTF-8 and literal import hints; no JS parsing, build or security review'}


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directories', nargs='+', type=Path, help='Module, collection, project root, or several directories')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        _, report = inspect_collection(args.directories)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report['status'] == 'passed' else 1
    except (ValueError, OSError) as error:
        print(json.dumps({'status': 'error', 'error': str(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
