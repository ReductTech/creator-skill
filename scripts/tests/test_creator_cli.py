"""CLI integration tests against disposable, independent courses."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not shutil.which('node'), reason='Node required')


def cli(cwd, *args, fails=False, raw=False):
    proc = subprocess.run(['node', ROOT / 'bin/creator.mjs', *args], cwd=cwd,
                          encoding='utf8', capture_output=True, timeout=120)
    assert (proc.returncode != 0) == fails, proc.stderr or proc.stdout
    if raw:
        return proc.stdout
    return json.loads(proc.stderr if fails else proc.stdout)


def test_cs_entry_points(tmp_path):
    def cs(*args, fail=False):
        proc = subprocess.run(['node', ROOT/'bin/cs.mjs', *args], cwd=tmp_path,
                              capture_output=True, encoding='utf8', timeout=120)
        assert (proc.returncode != 0) == fail, proc.stderr or proc.stdout
        return json.loads(proc.stderr if fail else proc.stdout)

    project = 'new lesson'
    assert cs('capabilities')['entry'] == 'cs context'
    for name in ('init','context','page','preview','verify','feedback','export'):
        assert cs('help', name)['usage'].startswith('cs '+name)
    meta = cs('init',project,'--mode','draft')
    assert meta['nextCommand'].startswith('cs context ')
    task = cs('context',project)
    assert task['capture'].startswith('cs verify --page 1 ')
    assert task['id'] == cli(tmp_path/project,'inspect','1')['id']
    assert cs('page','edit','1','--project',project)['id'] == task['id']
    assert cs('feedback','list','--project',project)['feedback'] == []
    cs('export',project,'--in-place',fail=True)
    cs('context',project,'--project',project,fail=True)
    cs('verify',project,'--page','2','--all',fail=True)
    report = cs('export',project,'--checks','basic','--module',meta['module'])
    assert Path(report['output']).is_file()
    pytest.importorskip('playwright')
    slide = cli(tmp_path/project,'inspect','2')['id']
    actions = {slide:[{'action':'press','selector':'input[type=range]','value':'End'},
                      {'action':'expectValue','selector':'input[type=range]','value':'3'}]}
    (tmp_path/'actions.json').write_text(json.dumps(actions))
    result = cs('verify',project,'--actions','actions.json','--contact-sheet')
    assert result['ok'] and Path(result['contactSheet']).is_file()
    assert [p['id'] for p in result['pages']] == [task['id'],slide]
    assert Path(result['pages'][1]['afterScreenshot']).is_file()


def test_init_help_and_discussion_are_read_only(tmp_path):
    for flag in ('-h', '--help'):
        assert 'creator init' in cli(tmp_path, 'init', flag, raw=True)
    cli(tmp_path, 'init', '--blnak', fails=True)
    assert list(tmp_path.iterdir()) == []
    assert cli(ROOT, 'outline')['guide'].endswith('outline')
    cli(ROOT, 'outline', 'show', fails=True)


def test_imported_deck_can_fix_page_two_without_approving_page_one(tmp_path):
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project)
    cli(project, 'create', '2', fails=True)
    edit = cli(project, 'edit', '2')
    assert edit['stage'] == 'implement' and edit['localEdit']
    assert cli(project, 'status')['next'] == 'create 2'
    cli(project, 'create', '2', '--record', 'accepted', fails=True)
    cli(project, 'create', '2', '--record', 'checked')
    cli(project, 'create', '2', '--record', 'accepted')
    status = cli(project, 'status')
    assert not status['approved'] and status['next'] == 'outline'
    assert [p['stage'] for p in status['pages']] == ['design', 'accepted']
    cli(project, 'create', '1', fails=True)
    cli(project, 'edit', '2', '--redesign', fails=True)


def test_discovery(tmp_path):
    assert 'screenshot' in cli(tmp_path, 'capabilities')['commands']
    assert '--all' in cli(tmp_path, 'describe', 'screenshot')['usage']
    assert 'guide' in cli(tmp_path, 'outline')
    index = cli(tmp_path, 'skill', '--list')
    assert {p.relative_to(ROOT).as_posix() for d in ('references','formats','scenarios')
            for p in (ROOT/d).rglob('*.md')} <= set(index['guides'].values())
    assert Path(index['trackingExample']).is_file()
    assert (Path(index['guideDir'])/'CreatorGuide.tsx').is_file()
    hits = cli(tmp_path, 'skill', '--search', 'SubmitPresentationData')['matches']
    assert any(h['reference']=='tracking' and h['section']=='接入与提交' for h in hits)
    assert cli(tmp_path, 'skill', '--search', 'noSuchWordZZZ')['matches'] == []
    cli(tmp_path, 'skill', '--search', ' ', fails=True)
    cli(tmp_path, 'skill', '--search', 'a', '--list', fails=True)
    for key in index['guides']:
        assert cli(tmp_path, 'skill', '--reference', key, raw=True)
    part = cli(tmp_path, 'skill', '--reference', 'workflow', '--section', '先确认大纲', raw=True)
    assert '先确认大纲' in part and '## 逐页确认与实现' not in part
    cli(tmp_path, 'skill', '--reference', '../package.json', fails=True)


def test_authoring(tmp_path):
    project = tmp_path / '新课 件'
    meta = cli(tmp_path, 'init', project, '--blank', '--mode', 'advanced')
    assert not list((Path(meta['modulePath'])/'pages').iterdir())
    source = tmp_path / 'outline.json'
    source.write_text(json.dumps({'pages':[{'title':'投票' if i==0 else str(i),'snippet':'练习' if i==0 else ''} for i in range(5)]}))
    outline = cli(project, 'outline', 'save', source)
    pages = outline['pages']
    assert len({p['id'] for p in pages}) == 5
    cli(project, 'create', '1', fails=True)
    cli(project, 'outline', 'approve')
    cli(project, 'create', '2', fails=True)
    cli(project, 'create', '1', '--batch-to', '5', fails=True)
    cli(project, 'create', '1', '--record', 'accepted', fails=True)
    for action in ['create','review']:
        guides = cli(project, action, pages[0]['id'] if action=='create' else '1')['guides']
        assert {'creator skill --reference tracking','creator skill --reference quiz'} <= set(guides)
    for page in pages:
        cli(project, 'page', 'scaffold', page['id'])
    for n in ['1','2','3']:
        assert cli(project, 'create', n)['stage'] == 'design'
        for step in ['designed','approved','checked','accepted']:
            cli(project, 'create', n, '--record', step)
    cli(project, 'create', pages[3]['id'], '--batch-to', pages[4]['id'])
    assert cli(project, 'create', '4', '--record', 'designed')['stage']=='implement'
    cli(project, 'mode', 'set', 'draft')
    cli(project, 'mode', 'set', 'advanced')
    assert cli(project, 'create', '4')['stage']=='designApproval'
    cli(project, 'create', '4', '--record', 'checked', fails=True)
    cli(project, 'create', '4', '--batch-to', '5')
    assert cli(project, 'create', '4', '--record', 'checked')['stage']=='checked'
    assert cli(project, 'create', '5', '--record', 'designed')['stage']=='implement'
    assert cli(project, 'create', '5', '--record', 'checked')['stage']=='checked'
    assert cli(project, 'status')['next'] is None
    assert cli(project, 'edit', '2')['stage'] == 'implement'
    assert cli(project, 'edit', '2', '--redesign')['stage'] == 'design'
    pages[0]['title'] = '改标题'
    source.write_text(json.dumps({'pages':pages}))
    assert not cli(project, 'outline', 'save', source)['approved']
    assert cli(project, 'inspect', '1') == pages[0]
    assert cli(project, 'status')['pages'][0]['stage'] == 'design'
    source.write_text(json.dumps({'pages':pages[1:]}))
    cli(project, 'outline', 'save', source, fails=True)
    assert cli(project, 'inspect', '1') == pages[0]
    for invalid in ['0','6','1,0','-1']:
        cli(project, 'screenshot', invalid, fails=True)


def test_create_by_uuid(tmp_path):
    project = tmp_path / 'demo'
    meta = cli(tmp_path, 'init', project, '--mode', 'advanced')
    pages = cli(project, 'outline', 'show')['pages']
    first, second = (p['id'] for p in pages)
    cli(project, 'outline', 'approve')
    assert cli(project, 'create', first)['page'] == 1
    cli(project, 'create', second, fails=True)
    assert 'UUID' in cli(project, 'create', meta['module'], fails=True)['error']
    draft = tmp_path / 'reordered.json'
    draft.write_text(json.dumps({'pages': pages[::-1]}))
    cli(project, 'outline', 'save', draft)
    cli(project, 'outline', 'approve')
    cli(project, 'create', first, fails=True)
    result = cli(project, 'create', second.upper(), '--record', 'designed')
    assert result['page'] == 1 and result['id'] == second
    assert result['recordAfterAction'] == f'creator create {second} --record approved'
    assert cli(project, 'create', '1')['stage'] == 'designApproval'


@pytest.mark.parametrize('insert', [False, True])
def test_outline_keeps_component_identity(tmp_path, insert):
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project)
    pages = cli(project, 'outline', 'show')['pages']
    second = pages[1]['id']
    draft = tmp_path / 'plan.json'
    new = [pages[0], {'title':'Inserted'}, pages[1]] if insert else pages[::-1]
    draft.write_text(json.dumps({'pages':new}))
    cli(project, 'outline', 'save', draft)
    cli(project, 'edit', second)
    task = cli(project, 'agent')
    assert task['id'] == second and Path(task['source']).name == 'ScalePage'
    assert task['page'] == (3 if insert else 1)


def test_changed_sample_requires_new_check(tmp_path):
    project = tmp_path / 'lesson'
    module = Path(cli(tmp_path, 'init', project)['modulePath'])
    cli(project, 'outline', 'approve')
    cli(project, 'create', '1', '--record', 'designed')
    cli(project, 'samples', 'approve')
    cli(project, 'create', '1', '--record', 'checked')
    source = module / 'pages/CoverPage/CoverPage.tsx'
    source.write_bytes(source.read_bytes() + b'\n// revised')
    cli(project, 'samples', 'accept', fails=True)
    assert cli(project, 'agent')['stage'] == 'implement'
    cli(project, 'create', '1', '--record', 'checked')
    assert cli(project, 'samples', 'accept')['next'] == 'create 2'
    source.unlink()
    assert cli(project, 'agent')['page'] == 1
    cli(project, 'create', '1', '--record', 'checked', fails=True)


def test_advanced_accepts_reviewed_draft_without_redesign(tmp_path):
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project, '--mode', 'draft')
    for title in ('Third','Fourth'):
        cli(project, 'page', 'add', title)
    for n in ('1','2','3'):
        cli(project, 'create', n, '--record', 'checked')
    cli(project, 'mode', 'set', 'advanced')
    cli(project, 'outline', 'approve')
    cli(project, 'create', '4', '--batch-to', '4', fails=True)
    for n in ('1','2','3'):
        cli(project, 'create', n, '--record', 'accepted')
    assert cli(project, 'create', '4', '--batch-to', '4')['batch']


def test_standard_samples_and_continuation(tmp_path):
    project = tmp_path / 'lesson'
    meta = cli(tmp_path, 'init', project, '--blank')
    assert meta['mode'] == 'standard'
    assert cli(project, 'mode')['outlineConfirmation']
    doc = tmp_path / 'source.json'
    doc.write_text(json.dumps({'pages':[{'title':str(i)} for i in range(7)]}))
    pages = cli(project, 'outline', 'save', doc)['pages']
    cli(project, 'samples', 'set', '1,4,7', fails=True)
    cli(project, 'outline', 'approve')
    assert cli(project, 'create', '1')['sample']
    for invalid in ('1,2,3,4', '1,1', '0', '1,8', '1,'+pages[0]['id']):
        cli(project, 'samples', 'set', invalid, fails=True)
    ids = [pages[i-1]['id'] for i in (1,4,7)]
    result = cli(project, 'samples', 'set', '1,4,'+ids[-1])
    assert result['samplePages'] == ids
    cli(project, 'create', '2', fails=True)
    cli(project, 'create', '1', '--batch-to', '7', fails=True)
    start = cli(project, 'create', '4', '--record', 'designed')
    assert start['recordAfterAction'] is None and start['nextCommand']=='creator create 1'
    cli(project, 'samples', 'approve', fails=True)
    cli(project, 'create', '4', '--record', 'approved', fails=True)
    cli(project, 'create', '1', '--record', 'designed')
    last = cli(project, 'create', '7', '--record', 'designed')
    assert last['recordAfterAction']=='creator samples approve'
    assert last['awaitingUser']=='sampleDesigns'
    cli(project, 'mode', 'set', 'draft')
    assert cli(project, 'create', '1')['stage']=='implement'
    cli(project, 'mode', 'set', 'standard')
    assert cli(project, 'status')['next']=='samples approve'
    assert cli(project, 'samples', 'approve')['next']=='create 1'
    for page in pages:
        cli(project, 'page', 'scaffold', page['id'])
    cli(project, 'create', '4', '--record', 'checked')
    cli(project, 'samples', 'accept', fails=True)
    cli(project, 'create', '4', '--record', 'accepted', fails=True)
    cli(project, 'create', '1', '--record', 'checked')
    assert cli(project, 'create', '7', '--record', 'checked')['nextCommand']=='creator samples accept'
    cli(project, 'create', '2', fails=True)
    assert cli(project, 'status')['awaitingUser']=='samplePreviews'
    assert cli(project, 'samples', 'accept')['next']=='create 2'
    for n in ('2','3','5','6'):
        assert cli(project, 'create', n, '--record', 'checked')['stage']=='checked'
    status = cli(project, 'status')
    assert status['next'] is None
    assert [p['id'] for p in status['pages'] if p['stage']=='accepted']==ids
    pages[3],pages[1] = pages[1],pages[3]
    pages[6]['title']='changed'
    doc.write_text(json.dumps({'pages':pages}))
    cli(project, 'outline', 'save', doc)
    cli(project, 'outline', 'approve')
    samples = cli(project, 'samples')
    assert [p['page'] for p in samples['pages']]==[1,2,7]
    assert [p['stage'] for p in samples['pages']]==['accepted','accepted','design']


@pytest.mark.parametrize('args', [(), ('--mode=',), ('--mode', '  ')])
def test_standard_default_and_design_guidance(tmp_path, args):
    start = cli(tmp_path, 'agent')
    assert '适当' in start['modeGuidance']
    assert start['designGuide'] == 'creator guide design'
    project = tmp_path / 'lesson'
    meta = cli(tmp_path, 'init', project, *args)
    assert meta['mode'] == 'standard'
    progress = project / '.creator' / (meta['module'] + '.json')
    for legacy in ({}, {'mode': ''}):
        progress.write_text(json.dumps({'pages': {}, **legacy}), encoding='utf8')
        task = cli(project, 'agent')
        assert task['mode'] == 'standard' and task['stage'] == 'outlineApproval'
        assert 'visual-plan.md' in task['visualPlan']
    cli(project, 'mode', 'set', 'draft')
    assert 'creator guide design' in cli(project, 'agent')['guides']
    assert cli(project, 'mode', 'set', '')['mode'] == 'standard'


def test_modes_draft_and_targeted_refinement(tmp_path):
    modes = cli(tmp_path, 'mode', 'list')
    assert modes['defaultMode']=='standard'
    assert {m['mode'] for m in modes['modes']}=={'draft','standard','advanced'}
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project, '--mode', 'bad', fails=True)
    assert not project.exists()
    meta = cli(tmp_path, 'init', project, '--blank', '--mode', 'draft')
    assert cli(project, 'status')['next']=='outline'
    doc = tmp_path / 'draft.json'
    doc.write_text(json.dumps({'pages':[{'title':str(i)} for i in range(10)]}))
    pages = cli(project, 'outline', 'save', doc)['pages']
    assert cli(project, 'status')['next']=='create 1'
    assert 'mode' not in cli(project, 'inspect')
    cli(project, 'mode', 'set', 'invalid', fails=True)
    cli(project, 'samples', 'set', '1', fails=True)
    task = cli(tmp_path, 'create', '1', '--project', project, '--module', meta['module'])
    assert task['stage']=='implement' and 'guideDir' not in task
    assert '--module '+meta['module'] in task['nextCommand']
    assert 'creator skill --reference design' in task['guides']
    cli(project, 'create', '1', '--record', 'checked', fails=True)
    for p in pages:
        cli(project, 'page', 'scaffold', p['id'])
        assert cli(project, 'create', p['id'], '--record', 'checked')['stage']=='checked'
    cli(project, 'create', '1', '--record', 'accepted', fails=True)
    assert not cli(project, 'status')['approved']
    assert cli(project, 'status')['awaitingUser'] is None
    cli(project, 'mode', 'set', 'advanced')
    cli(project, 'edit', '8', '--redesign', fails=True)
    cli(project, 'outline', 'approve')
    for n in ('8','9','10'):
        assert cli(project, 'edit', n, '--redesign')['stage']=='design'
        for step in ('designed','approved','checked','accepted'):
            cli(project, 'create', n, '--record', step)
    status = cli(project, 'status')
    assert [p['stage'] for p in status['pages']]==['checked']*7+['accepted']*3
    assert status['next'] is None
    state = project / '.creator' / (meta['module']+'.json')
    data = json.loads(state.read_text(encoding='utf8'))
    del data['mode']
    state.write_text(json.dumps(data))
    assert cli(project, 'mode')['mode']=='standard'
    assert cli(project, 'status')['pages']==status['pages']


def test_source_screenshot(tmp_path):
    pytest.importorskip('playwright')
    from PIL import Image
    project = tmp_path / 'demo'
    cli(tmp_path, 'init', project)
    progress = next((project / '.creator').glob('*.json'))
    before = progress.read_bytes()
    result = cli(tmp_path, 'screenshot', '2,1', '--project', project, '--contact-sheet')
    assert result['ok'] and result['toolchain']['engine'] == 'esbuild-wasm'
    assert Path(result['contactSheet']).is_file()
    pages = cli(project, 'inspect')['pages']
    assert [p['id'] for p in result['pages']] == [pages[1]['id'], pages[0]['id']]
    for item in result['pages']:
        with Image.open(item['screenshot']) as image:
            assert image.size == (1600,900)
            assert image.convert('L').getextrema()[0] < 150
    assert progress.read_bytes() == before


def test_nonconsecutive_samples_render_before_other_pages_exist(tmp_path):
    pytest.importorskip('playwright')
    project = tmp_path / 'lesson'
    module = Path(cli(tmp_path, 'init', project)['modulePath'])
    source = tmp_path / 'outline.json'
    cover, interaction = cli(project, 'inspect')['pages']
    source.write_text(json.dumps({'pages':[cover, {'title':'later'}, {'title':'later'}, interaction]}))
    cli(project, 'outline', 'save', source)
    cli(project, 'outline', 'approve')
    cli(project, 'samples', 'set', '1,4')
    entry = module / 'StarterPpt.tsx'
    entry.write_text(entry.read_text(encoding='utf8').replace('outline.pages[1]', 'outline.pages[3]'), encoding='utf8')
    result = cli(project, 'screenshot', '1,4', '--contact-sheet')
    assert result['ok'] and Path(result['contactSheet']).is_file()
    assert [p['id'] for p in result['pages']] == [cover['id'], interaction['id']]


def test_cli_tool_registry(tmp_path):
    tools = cli(tmp_path, 'tools', 'list')
    catalog = json.loads((ROOT/'scripts/catalog.json').read_text(encoding='utf8'))['tools']
    assert {t['id'] for t in tools} == {t['id'] for t in catalog}
    routes = cli(tmp_path, 'capabilities')['tools']
    assert set(routes.values()) == {t['id'] for t in tools}
    for t in tools:
        assert cli(tmp_path, 'tools', 'run', t['id'], '--help', raw=True).strip(), t['id']
    assert cli(tmp_path, 'describe', 'check', 'identity')['id'] == 'module.identity'
    assert cli(tmp_path, 'tools', 'describe', 'assets.compress')['id'] == 'assets.compress'
    cli(tmp_path, 'tools', 'run', 'missing-tool', fails=True)
    cli(tmp_path, 'prepare', '--checks', 'basic', fails=True)


def test_cli_media_and_cleanup(tmp_path):
    from PIL import Image
    project = tmp_path / 'demo'
    module = Path(cli(tmp_path, 'init', project)['modulePath'])
    assets = module / 'assets'
    assets.mkdir()
    image = assets / 'banner.png'
    Image.new('RGB', (3200,1800), 'teal').save(image)
    source = module / 'banner.json'
    source.write_text('{"src":"assets/banner.png"}')
    assert cli(tmp_path, 'compress', 'images', module)['status'] == 'dry-run'
    assert cli(tmp_path, 'tools', 'run', 'assets.compress', module)['status'] == 'dry-run'
    assert cli(project, 'compress', 'all', '.')['mediaByExtension']['.png'] == 1
    out = tmp_path / 'copy'
    cli(tmp_path, 'compress', 'all', project, '--apply', '--output', out)
    assert image.exists() and 'banner.png' in source.read_text()
    assert 'banner.webp' in (out/source.relative_to(project)).read_text()
    cli(tmp_path, 'compress', 'all', project, '--apply', '--output', out, fails=True, raw=True)
    assert (out/source.relative_to(project)).is_file()
    cli(tmp_path, 'compress', 'images', module, '--apply')
    assert not image.exists() and 'banner.webp' in source.read_text()
    with Image.open(image.with_suffix('.webp')) as result:
        assert result.size == (1600,900)
    scratch = module / '_scratchpad'
    scratch.mkdir()
    cli(tmp_path, 'clean', 'demo')
    assert scratch.exists()
    cli(tmp_path, 'clean', 'demo', '--apply')
    assert not scratch.exists() and source.exists()
    basic = cli(tmp_path, 'pack', project, '--checks', 'basic')
    assert basic['uploadEligible'] and not basic['submissionReady']



@pytest.mark.parametrize('rendered', [False, True])
def test_prepare_requires_verified_rendering(tmp_path, monkeypatch, rendered):
    from module import package_course
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project)
    monkeypatch.setattr(package_course, 'capabilities', lambda **kwargs: {'available': {'typescript':False}})
    monkeypatch.setattr(package_course, 'dependency_gate', lambda _: {'blockedForSetup':False})

    def checks(files, *args, **kwargs):
        return files, {'issues':[], 'checks':[], 'coverage':{
            'standaloneRendering':rendered, 'rendering':True, 'localBuild':True}}

    monkeypatch.setattr(package_course, 'local_checks', checks)
    result = package_course.export_source([project], checks='prepare')
    assert result['submissionReady'] is rendered
    assert result['outputCreated'] is rendered
    assert result['uploadAuthorized'] is False
    if not rendered:
        assert 'SUBMISSION_PREVIEW_REQUIRED' in {i['code'] for i in result['issues']['serious']}



def test_invalid_actions_stop_before_media(tmp_path):
    from PIL import Image
    from module.package_course import export_source

    project = tmp_path / 'lesson'
    course = Path(cli(tmp_path, 'init', project)['modulePath'])
    image = course / 'assets/a.png'
    image.parent.mkdir()
    Image.new('RGB', (8, 8), 'teal').save(image)
    plan = tmp_path / 'actions.json'
    slide = cli(project, 'inspect', '2')['id']
    for data in (None, 'bad json', '{}', '{"unknown":[{"action":"wait","ms":1}]}',
                 json.dumps({slide:[{'action':'click'}]}), json.dumps({slide:[]})):
        if data is not None:
            plan.write_text(data)
        report = export_source([project], checks='prepare', actions=plan)
        assert not report['submissionReady'] and not report['outputCreated']
        assert not report['coverage']['interactions']
        assert report['stages'][-1]['name'] == 'interaction-plan'
        assert image.exists()
    plan.write_text(json.dumps({slide:[{'action':'press', 'selector':'input', 'value':'End'}]}))
    assert not export_source([project], checks='basic', actions=plan)['outputCreated']


def test_prepare_checks_real_interaction_and_rejects_wrong_answer(tmp_path):
    pytest.importorskip('playwright')
    project = tmp_path / 'lesson'
    cli(tmp_path, 'init', project)
    slide = cli(project, 'inspect', '2')['id']
    plan = tmp_path / 'actions.json'
    for correct, answer in [(True, '面积 4.00 倍'), (False, '面积 6.00 倍')]:
        plan.write_text(json.dumps({slide:[
            *[{'action':'press','selector':'input[type=range]','value':'ArrowRight'} for _ in range(4)],
            {'action':'expectValue','selector':'input[type=range]','value':'2'},
            {'action':'expectText','selector':'body','value':answer}]}))
        output = cli(tmp_path, 'prepare', project, '--actions', plan.name, fails=not correct, raw=True)
        report = json.loads(output)
        assert report['coverage']['rendering'] is True
        assert report['coverage']['interactions'] is correct, report
        assert report['submissionReady'] is report['outputCreated'] is correct
        if correct:
            assert Path(report['output']) == tmp_path / 'lesson.zip'
            assert list(Path(report['localChecks']['evidenceDirectory']).rglob('ppt-002-after.png'))
        else:
            assert any(i['code']=='INTERACTION_FAILED' and slide in i['path'] for i in report['issues'])


def test_player_guide_reads_installed_sources(tmp_path):
    entry = cli(tmp_path, 'agent')
    assert entry['player']['read'] == 'creator guide player'
    assert 'creator preview' in entry['player']['preview']
    guide = cli(tmp_path, 'guide', 'player', raw=True)
    for name in ('PptPlayer.tsx', 'PlayerPages.tsx', 'PlayerHeader.tsx', 'FullscreenControls.tsx'):
        source = (ROOT / 'player-preview' / 'src' / name).read_text(encoding='utf8')
        section = cli(tmp_path, 'guide', 'player', '--section', name, raw=True)
        assert source in section and source in guide
        assert section.count('```tsx') == 1
    cli(tmp_path, 'guide', 'player', '--section', '../package.json', fails=True)
    assert not list(tmp_path.iterdir())


def test_agent_discovery_and_read_only_start(tmp_path):
    entry = cli(tmp_path, 'agent')
    assert entry['stage'] == 'start' and entry['defaultMode'] == 'standard'
    assert entry['guidance'] == 'creator guide'
    assert cli(tmp_path, 'capabilities')['entry'] == 'creator agent'
    assert cli(tmp_path, '--version', raw=True).strip() == json.loads((ROOT/'package.json').read_text())['version']
    assert cli(tmp_path, 'help', 'page', 'duplicate') == cli(tmp_path, 'page', 'duplicate', '--help')
    assert cli(tmp_path, 'guide', raw=True) == cli(tmp_path, 'skill', raw=True)
    assert '组会' in cli(tmp_path, 'guide', 'author', '--section', '选择用途', raw=True)
    assert 'creator agent' in cli(tmp_path, 'guide', raw=True)
    assert cli(tmp_path, 'guide', '--search', 'submitPresentationData')['matches']
    cli(tmp_path, 'agent', '--scaffold', fails=True)
    assert list(tmp_path.iterdir()) == []
    selection = cli(ROOT, 'agent')
    assert selection['stage'] == 'select'
    assert all(c['id'] in c['command'] for c in selection['courses'])


def test_init_with_outline_and_resume_from_nested_page(tmp_path):
    project = tmp_path / 'draft with spaces'
    outline = tmp_path / 'input.json'
    for content in ('broken', '{"pages":[]}', '{"pages":[{"id":"bad"}]}'):
        outline.write_text(content)
        cli(tmp_path, 'init', project, '--outline', outline, fails=True)
        assert not project.exists()
    data = {'title':'测试','pages':[{'title':'动手练习','snippet':'这是一道习题'}]}
    outline.write_text(json.dumps(data), encoding='utf-8-sig')
    cli(tmp_path, 'init', project, '--blank', '--outline', outline, fails=True)
    assert not project.exists()
    meta = cli(tmp_path, 'init', project, '--outline', outline, '--mode', 'draft')
    assert meta['pages']==1 and meta['nextCommand'].startswith('creator agent')
    plan = cli(tmp_path, 'agent', '--project', project)
    assert plan['player']['read'] == 'creator guide player'
    assert plan['player']['read'] not in plan['guides']
    assert cli(project, 'create', '1')['player'] == plan['player']
    assert plan['stage']=='implement' and plan['source'] is None
    assert plan['scaffold'].startswith('creator agent --scaffold')
    assert 'creator guide quiz' in plan['guides'] and plan['snippet']==data['pages'][0]['snippet']
    task = cli(project, 'agent', '--scaffold')
    folder = Path(task['source'])
    assert task['created'] and folder.is_dir()
    file = next(folder.glob('*.tsx'))
    file.write_bytes(file.read_bytes()+b'\n// custom content\n')
    nested = cli(folder, 'agent', '--scaffold')
    assert not nested.get('created') and nested['id'] == plan['id']
    assert project.as_posix() in nested['resume']
    assert file.read_bytes().endswith(b'// custom content\n')
    assert '--record checked' in nested['recordAfterAction']
    cli(project, 'create', plan['id'], '--record', 'checked')
    review = cli(folder, 'agent')
    assert review['player'] == plan['player'] and review['preview'].startswith('creator preview')
    assert review['stage']=='review'
    assert cli(tmp_path, 'check', meta['modulePath'])['status']=='passed'
    cli(folder, 'agent', '--scaffold', fails=True)


@pytest.mark.parametrize('mode', ['standard','advanced'])
def test_agent_waits_for_user_before_scaffolding(tmp_path, mode):
    data = {'title':'A', 'pages':[{'title':'one'},{'title':'two'}]}
    result = subprocess.run(['node', ROOT/'bin/creator.mjs','init','lesson','--mode',mode,'--outline','-'],
                            cwd=tmp_path, input=json.dumps(data), encoding='utf8',capture_output=True,check=True)
    meta = json.loads(result.stdout)
    project = Path(meta['project'])
    pages = Path(meta['modulePath'])/'pages'
    pending = cli(project,'agent')
    assert pending['awaitingUser']=='outline' and pending['recordAfterConfirmation']=='creator outline approve'
    cli(project,'agent','--scaffold',fails=True)
    cli(project,'outline','approve')
    design = cli(project,'agent')
    assert design['stage']=='design' and design['recordAfterAction'].endswith('--record designed')
    if mode=='standard':
        assert 'sampleSelection' in design
        cli(project,'samples','set','2')
    n = '2' if mode=='standard' else '1'
    cli(project,'create',n,'--record','designed')
    approval = cli(project,'agent')
    assert approval['awaitingUser']==('sampleDesigns' if mode=='standard' else 'design')
    assert not approval.get('recordAfterAction') and not approval.get('nextCommand')
    cli(project,'agent','--scaffold',fails=True)
    assert not list(pages.iterdir())
    if mode=='standard':
        assert approval['recordAfterConfirmation']=='creator samples approve'
        cli(project,'samples','approve')
    else:
        assert approval['recordAfterConfirmation'].endswith('--record approved')
        cli(project,'create',n,'--record','approved')
    assert cli(project,'agent','--scaffold')['page']==int(n)
    cli(project,'create',n,'--record','checked')
    acceptance = cli(project,'agent')
    assert acceptance['awaitingUser']==('samplePreviews' if mode=='standard' else 'preview')
    assert not acceptance.get('recordAfterAction')
    assert acceptance['recordAfterConfirmation'].endswith('accept' if mode=='standard' else 'accepted')
    assert acceptance['capture'].startswith('creator screenshot '+n)
    assert pending['player'] == design['player'] == acceptance['player']
    assert acceptance['preview'].startswith('creator preview --page ')
