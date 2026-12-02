"""Generate an offline-capable SVG library and reusable clipboard/canvas assets."""
import base64
from hashlib import sha256
import html
import json
from pathlib import Path
import shutil
from xml.etree import ElementTree as ET


def build_library_page(catalogue,index_root,output,library_root=None):
    index_root=Path(index_root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    exports_root=Path(library_root).resolve() if library_root else (index_root/'../component-library').resolve()
    def source(path):
        result=(exports_root/path.removeprefix('../component-library/')).resolve() if path.startswith('../component-library/') else (index_root/path).resolve()
        try:result.relative_to(index_root.resolve())
        except ValueError:
            try:result.relative_to(exports_root)
            except ValueError:raise ValueError('Library preview source leaves catalogue/export roots')
        if not result.is_file():raise ValueError('Missing actual exported SVG: '+str(result))
        return result
    registry={};copied={};links=[]
    def register(component_id,name,path,placement=None):
        if not isinstance(component_id,str) or not component_id.strip():raise ValueError('Missing source component ID')
        file=source(path);svg=file.read_bytes().decode('utf-8');root=ET.fromstring(svg)
        if root.tag!='{http://www.w3.org/2000/svg}svg':raise ValueError('Not a standalone SVG: '+str(file))
        if component_id in registry and registry[component_id]['svg']!=svg:raise ValueError('Conflicting SVGs for one source component ID')
        registry[component_id]={'sourceComponentId':component_id,'sourceInstanceId':component_id,'name':name,'svg':svg}
        if placement:registry[component_id]['placement']=placement
        asset='exports/component-'+sha256(component_id.encode()).hexdigest()[:24]+'.svg';target=output/asset;target.parent.mkdir(exist_ok=True);shutil.copy2(file,target)
        copied[asset]=sha256(file.read_bytes()).hexdigest()
        return asset,'data:image/svg+xml;base64,'+base64.b64encode(file.read_bytes()).decode()
    instances={i['instance_id']:i for i in catalogue['instances']}
    cards=''
    for entry in catalogue['entries']:
        rep=instances[entry['representative_instance_id']]
        asset,uri=register(rep['component_id'],entry['name'],entry['representative_svg'],rep.get('placement'))
        status='同类变体 · '+str(len(entry['variants']))+'种定义' if len(entry['variants'])>1 else '验证等价（固定容差内）' if entry['source_instance_count']>1 else '独立来源'
        details=''
        for variant in entry['variants']:
            for key in variant['instance_ids']:
                instance=instances[key];a,u=register(instance['component_id'],instance['name'],instance['original_svg'],instance.get('placement'))
                labels='、'.join(l['text'] for l in instance.get('associated_labels',[]))
                details+=f'<button type="button" class="instance-choice" data-clip-source="{html.escape(key)}">选择来源实例 · {html.escape(labels or instance["name"])}</button><a class="small" href="{a}" download>原SVG</a>'
        cards+=f'''<article class="card" tabindex="0" role="option" aria-selected="false" data-clip-source="{html.escape(rep['component_id'])}"><div class="preview"><img src="{uri}" alt="{html.escape(entry['name'])}的实际SVG"></div><div class="card-body"><span class="tag">{status}</span><h2>{html.escape(entry['name'])}</h2><p class="muted">来源 {entry['source_instance_count']} 处 · 点击卡片选择</p><a class="small" href="{asset}" download>下载独立SVG</a><details><summary>查看 {entry['source_instance_count']} 个原始实例</summary><div class="source-list">{details}</div></details></div></article>'''
    assemblies=''
    for assembly in catalogue.get('assemblies',[]):
        asset,uri=register(assembly['component_id'],assembly['name'],assembly['svg'],assembly.get('placement'))
        assemblies+=f'<article class="card" tabindex="0" role="option" data-clip-source="{html.escape(assembly["component_id"])}"><div class="preview"><img src="{uri}" alt="实际组合SVG"></div><div class="card-body"><span class="tag">原图组合</span><h2>{html.escape(assembly["name"])}</h2><a class="small" href="{asset}" download>下载组合SVG</a></div></article>'
    assets=Path(__file__).with_name('web')
    for name in ('component-clipboard.js','component-clipboard.css','component-groups.js','group-canvas.js','group-canvas.css','group-materials.js','group-controls.js'):shutil.copy2(assets/name,output/name)
    shutil.copy2(assets/'reuse-canvas.html',output/'复用画布.html')
    data=json.dumps(list(registry.values()),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    page=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>组件库 · 跨页面复制SVG</title><link rel="stylesheet" href="component-clipboard.css"><link rel="stylesheet" href="group-canvas.css"><style>*{{box-sizing:border-box}}body{{margin:0;background:#f3f6f9;color:#18364c;font:15px/1.65 "Microsoft YaHei",sans-serif}}main{{max-width:1280px;margin:auto;padding:30px 25px 55px}}h1{{font-size:29px;margin:4px 0 10px}}h2{{font-size:15px;line-height:1.55;margin:9px 0}}.muted,.small{{font-size:12px;color:#627c8d}}.toolbar{{display:flex;gap:20px;align-items:center;flex-wrap:wrap;margin:22px 0 13px;position:sticky;top:0;background:#f3f6f9ed;padding:10px 0;z-index:20}}.toolbar button{{background:#087b89;color:white;border:0;border-radius:6px;padding:10px 20px;font:inherit;cursor:pointer}}button:disabled{{opacity:.5;cursor:default}}a{{color:#086d7e}}.pf-status{{border:1px solid #d4e1e8;background:white;padding:10px 14px;border-radius:7px;font-size:13px;margin-bottom:22px}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}}.card{{border:1px solid #d5e2e9;border-radius:9px;background:white;overflow:hidden;outline:none;cursor:pointer;min-width:0}}.preview{{height:145px;padding:23px;display:flex;align-items:center;background-color:#fff;background-image:linear-gradient(45deg,#eff3f6 25%,transparent 25%),linear-gradient(-45deg,#eff3f6 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#eff3f6 75%),linear-gradient(-45deg,transparent 75%,#eff3f6 75%);background-size:16px 16px;background-position:0 0,0 8px,8px -8px,-8px 0}}.preview img{{width:100%;height:96px;object-fit:contain}}.card-body{{padding:16px}}.tag{{font-size:11px;color:#397185;background:#edf4f7;padding:3px 6px;border-radius:4px}}details{{margin-top:12px;font-size:12px}}summary{{cursor:pointer}}.source-list{{display:grid;gap:7px;margin-top:10px}}.instance-choice{{text-align:left;font:12px/1.5 inherit;background:#f5f9fb;color:#29566c;border:1px solid #cbdce6;border-radius:4px;padding:6px;cursor:pointer}}.assemblies{{margin-top:30px}}.assemblies>summary{{font-size:18px;font-weight:600}}.assemblies .grid{{margin-top:20px}}.footer{{font-size:12px;color:#627c8d;margin-top:28px}}@media(max-width:950px){{.grid{{grid-template-columns:repeat(3,minmax(0,1fr))}}}}@media(max-width:650px){{main{{padding:22px 15px}}.grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}h1{{font-size:24px}}.preview{{height:125px;padding:18px}}}}@media(max-width:390px){{.grid{{grid-template-columns:1fr}}}}</style></head><body><main><p class="muted">实际导出SVG · 字体、图片与样式随组件复制</p><h1>组件库</h1><p>选择组件 → 复制组件或Ctrl+C → 切换到复用画布 → Ctrl+V。</p><div class="toolbar"><button id="copy-component" disabled>复制组件</button><a href="复用画布.html" target="_blank" rel="noopener">在新标签页打开复用画布 ↗</a><span class="muted">{len(catalogue['entries'])}个素材条目 · 组合另存</span></div><div id="copy-status" class="pf-status" role="status" aria-live="polite">请先选择组件。复制的是完整独立SVG，预览卡片和棋盘格不会复制。</div><section id="library" aria-label="可选择的组件"><div class="grid" role="listbox">{cards}</div><details class="assemblies"><summary>原图组合 · {len(catalogue.get('assemblies',[]))} 件</summary><div class="grid">{assemblies}</div></details></section><p class="footer">目标网页需要接入同一份component-clipboard.js。建议通过localhost/HTTPS打开；浏览器限制复制时会明确提示，Ctrl+C/Ctrl+V仍遵循浏览器剪贴板规则。</p></main><script id="component-data" type="application/json">{data}</script><script src="component-groups.js"></script><script src="component-clipboard.js"></script><script src="group-canvas.js"></script><script src="group-materials.js"></script><script>const status=document.querySelector('#copy-status');window.libraryClipboard=PaperFigureClipboard.bindLibrary(document.querySelector('#library'),JSON.parse(document.querySelector('#component-data').textContent),{{copyButton:document.querySelector('#copy-component'),onStatus(kind,message){{status.dataset.kind=kind;status.textContent=message;}}}});</script></body></html>'''
    # Keep feedback beside the sticky copy controls even when a lower card is selected.
    page=page.replace('<div class="toolbar">','<div class="copy-tools"><div class="toolbar">',1)
    page=page.replace('</div><section id="library"','</div></div><section id="library"',1)
    page=page.replace('</style>','.copy-tools{position:sticky;top:0;z-index:25;background:#f3f6f9f5;padding:10px 0}.copy-tools .toolbar{position:static;top:auto;z-index:auto;margin:0 0 10px}.copy-tools .pf-status{margin:0}#library{margin-top:20px}</style>',1)
    (output/'组件库.html').write_text(page,encoding='utf-8')
    manifest={'schema_version':1,'library_page':'组件库.html','target_canvas':'复用画布.html','clipboard_script':'component-clipboard.js',
        'source_components':len(registry),'material_entries':len(catalogue['entries']),'actual_export_svg_sha256':copied}
    (output/'clipboard-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest
