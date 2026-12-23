import fs from 'node:fs';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {history,inside,check,text} from './page-history.mjs';

const require=createRequire(new URL('../player-preview/package.json',import.meta.url));
const parse=source=>require('@babel/parser').parse(source,{sourceType:'module',plugins:['typescript','jsx']}).program.body;
const json=value=>JSON.stringify(value,null,2)+'\n';
export const emptyDeck=`import type {DeckDefinition} from '@shuku/course-style/react/presentation';
import outline from './outlines.json';

export const deck: DeckDefinition = {
  id: outline.id,
  title: outline.title,
  scenes: [],
};
`;
function skeleton(name,cover) {
  const body=cover?`<section style={{height:'100%',display:'grid',placeContent:'center'}}>
    <Typography as="h1" variant="h1" tone="accent">{title}</Typography>
  </section>`:`<ContentBlock title={title}>
    <div />
  </ContentBlock>`;
  return `import {${cover?'Typography':'ContentBlock'}} from '@shuku/course-style/react';

export function ${name}({title}: {title:string}) {
  return ${body};
}
`;
}
const prop=(node,key)=>node?.properties?.find(p=>p.key?.name===key)?.value;
const unsupported='无法安全修改该入口。支持静态 deck.scenes 数组，动态注册请由 Agent 手动同步。';

// Keep source outside the scene list intact. Handle literal UUIDs and the
// starter's "const cover = outline.pages[0]" bindings without executing TSX.
export function registry(source,pages) {
  const nodes=parse(source);
  const slice=node=>source.slice(node.start,node.end);
  const bindings=new Map(),imports=new Map(),edits=[];
  let scenes,outline;
  for (const node of nodes) {
    if (node.type==='ImportDeclaration') {
      if(node.source.value==='./outlines.json')outline=node.specifiers.find(s=>s.type==='ImportDefaultSpecifier')?.local.name;
      for(const spec of node.specifiers)imports.set(spec.local.name,{node,spec});
    }
    const decl=node.declaration??node;
    if (decl.type!=='VariableDeclaration')continue;
    for(const d of decl.declarations) {
      if(d.id.name==='deck')scenes=prop(d.init,'scenes');
      const init=d.init;
      if(init?.type==='MemberExpression' && init.computed && init.property.type==='NumericLiteral' &&
          init.object?.property?.name==='pages' && init.object.object?.name===outline) {
        check(decl.declarations.length===1 && node===decl,unsupported);
        const page=pages[init.property.value];
        check(page,unsupported);
        bindings.set(d.id.name,{node,id:page.id,index:init.property,name:d.id.name});
      }
    }
  }
  check(scenes?.type==='ArrayExpression',unsupported);
  const entries=new Map();
  // Reject positional expressions that are not the starter's tracked bindings.
  // Moving these scenes could silently attach a different page's title or props.
  if(outline) {
    const list=slice(scenes);
    check(!list.includes(outline+'.pages['),unsupported);
  }
  for (const scene of scenes.elements) {
    check(scene?.type==='ObjectExpression' && scene.properties.every(p=>p.type==='ObjectProperty'&&!p.computed),unsupported);
    const value=prop(scene,'id');
    const binding=value?.property?.name==='id'?bindings.get(value.object?.name):null;
    const id=binding?.id??value?.value;
    check(pages.some(p=>p.id===id) && !entries.has(id),unsupported);
    const render=prop(scene,'render')?.body;
    const component=render?.openingElement?.name?.name;
    const comments=(scene.leadingComments??[]).filter(c=>c.start>scenes.start).map(slice);
    entries.set(id,{code:[...comments,slice(scene)].join('\n    '),component,binding,render,imported:imports.get(component)});
  }
  function remove(id) {
    const entry=entries.get(id);
    if(!entry)return;
    const imp=entry.imported;
    check(imp && imp.node.specifiers.length===1 && ![...entries.values()].some(e=>e!==entry&&e.component===entry.component),
      '该场景使用共享组件或自定义渲染，暂不自动删除源码');
    edits.push([imp.node,'']);
    entries.delete(id);
  }
  function add(id,name,folder,base,original) {
    check(!imports.has(name),'组件名已占用');
    const imported=original?.imported.spec.imported?.name??name;
    let prefix=`import {${imported===name?name:imported+' as '+name}} from './pages/${folder}/${base}';\n`;
    if(!outline) {
      outline='creatorOutline';
      prefix+=`import ${outline} from './outlines.json';\n`;
    }
    edits.push([{start:0,end:0},prefix]);
    const uuid=JSON.stringify(id);
    const title=`${outline}.pages.find(p => p.id === ${uuid})!.title`;
    let render=`<${name} title={${title}} />`;
    if(original) {
      const jsx=original.render;
      check(jsx?.openingElement?.selfClosing,unsupported);
      const attrs=jsx.openingElement.attributes.map(a=>{
        check(a.type==='JSXAttribute',unsupported);
        if(a.name.name==='title')return `title={${title}}`;
        check(!original.binding || !slice(a).includes(original.binding.name+'.'),unsupported);
        return slice(a).replaceAll(original.id,id);
      });
      render=`<${name} ${attrs.join(' ')} />`;
    }
    entries.set(id,{code:`{id: ${uuid}, title: ${title}, render: () => ${render}}`});
  }
  function finish(next) {
    for (const {node,id,index} of bindings.values()) {
      const n=next.findIndex(p=>p.id===id);
      edits.push(n<0?[node,'']:[index,String(n)]);
    }
    const codes=next.flatMap(({id})=>entries.has(id)?[entries.get(id).code]:[]);
    edits.push([scenes,codes.length?'[\n    '+codes.join(',\n    ')+',\n  ]':'[]']);
    let result=source;
    for (const [node,value] of edits.sort(([a],[b])=>b.start-a.start))
      result=result.slice(0,node.start)+value+result.slice(node.end);
    parse(result);
    return result;
  }
  return {entries,add,remove,finish};
}

export function pageFiles(root,entry) {
  const spec=entry.imported;
  const match=/^\.\/pages\/([A-Za-z][\w-]*)\/([A-Za-z][\w-]*)$/.exec(spec?.node.source.value??'');
  check(match && spec.spec.type==='ImportSpecifier','只支持由独立页目录具名导出的组件');
  const [,folder,base]=match;
  const dir=inside(root,'pages/'+folder);
  fs.accessSync(inside(dir,base+'.tsx'));
  return {dir,folder,base};
}
function copyPage(dir,from,to) {
  const files=new Map();
  function walk(prefix) {
    for(const item of fs.readdirSync(path.join(dir,prefix),{withFileTypes:true})) {
      if(item.name==='_scratchpad')continue;
      const name=prefix+item.name;
      const file=inside(dir,name);
      if(item.isDirectory())walk(name+'/');
      else {
        check(item.isFile(),'不能复制特殊文件');
        const content=fs.readFileSync(file);
        files.set(name,/\.(?:tsx?|jsx?|json|css)$/.test(name)?content.toString('utf8').replaceAll(from,to):content);
      }
    }
  }
  walk('');
  return files;
}

// Editing is also supported for non-standard decks. Only offer file undo
// when the registered page can be traced to one independent source folder.
export function canScaffold(course,id) {
  const name=course.ppt?.entry;
  if (!/^[\w-]+\.tsx$/.test(name??''))return false;
  try {
    const source=text(inside(course.directory,name));
    return source===null || !registry(source,course.pages).entries.has(id);
  } catch { return false; }
}

export function registeredFolder(course,id) {
  try {
    const name=course.ppt?.entry;
    if (!/^[\w-]+\.tsx$/.test(name??''))return null;
    const source=text(inside(course.directory,name));
    if (!source)return null;
    const {entries}=registry(source,course.pages);
    const entry=entries.get(id);
    if (!entry)return null;
    const {folder}=pageFiles(course.directory,entry);
    if([...entries.values()].some(e=>e!==entry && e.imported?.node.source.value.startsWith('./pages/'+folder+'/')))return null;
    return folder;
  } catch {return null;}
}

export function operate({course,project,outline,state,resolvePage,args,options,syntax}) {
  const [op,arg,target]=args;
  const {name,title,snippet}=options;
  const adding=op==='add',copy=op==='duplicate',scaffold=op==='scaffold';
  check(['move','remove','add','duplicate','scaffold'].includes(op),syntax);
  check(adding ? args.length===1 || (args.length===2 && title===undefined) : args.length===(op==='move'?3:2),syntax);
  check((adding||copy||(title===undefined&&snippet===undefined)) && (adding||copy||scaffold||name===undefined),syntax);
  const entry=outline.ppt?.entry;
  check(/^[\w-]+\.tsx$/.test(entry??''),'需要模块根目录中的 PPT TSX 入口');
  const root=course.directory;
  const src=text(inside(root,entry));
  check(src!==null||adding||scaffold||op==='move'||op==='remove','找不到课件入口');
  const deck=registry(src??emptyDeck,outline.pages);
  if(adding||copy)check(outline.pages.length<10000,'课程页数超出上限');
  const pages=[...outline.pages];
  const n=adding?pages.length:resolvePage(arg)-1;
  const old=pages[n];
  const existing=deck.entries.get(old?.id);
  let folder,contents,page=old;
  const updates={};
  if(adding||copy||scaffold) {
    if(!scaffold) {
      const label=title??(copy?old.title+'（副本）':arg??'未命名标题');
      check(label?.trim(),'请提供页面标题');
      page={id:randomUUID(),title:label.trim(),snippet:snippet??old?.snippet??''};
      pages.splice(copy?n+1:n,0,page);
    } else check(!existing,'该页已注册，未覆盖原实现');
    const component=name??'Slide'+page.id.slice(0,8);
    check(/^[A-Z][A-Za-z0-9_]{0,79}$/.test(component),'--name 请用大写字母开头的英文组件名');
    folder=component;
    check(!fs.existsSync(inside(root,'pages/'+folder)),'页面目录已存在：'+folder);
    if(copy) {
      check(existing,'原页尚未实现，无法复制');
      const {dir,base}=pageFiles(root,existing);
      contents=copyPage(dir,old.id,page.id);
      deck.add(page.id,component,folder,base,{...existing,id:old.id});
    } else {
      contents=new Map([[component+'.tsx',skeleton(component,n===0)]]);
      deck.add(page.id,component,folder,component);
    }
  } else if(op==='move') {
    const dest=resolvePage(target)-1;
    check(dest!==n,'该页已在目标位置');
    pages.splice(n,1);
    pages.splice(dest,0,page);
  } else {
    check(pages.length>1,'至少保留一页');
    pages.splice(n,1);
    if(existing) {
      const info=pageFiles(root,existing);
      folder=info.folder;
      check(![...deck.entries.values()].some(e=>e!==existing&&e.imported?.node.source.value.startsWith('./pages/'+folder+'/')),
        '该页目录由其他页面共用，未删除');
      // Avoid moving a directory still imported by another file.
      const importPath='./pages/'+folder+'/';
      for (const name of fs.readdirSync(root,{recursive:true,encoding:'utf8'})) {
        const relative=name.split(path.sep).join('/');
        if(relative===entry || relative.startsWith('pages/'+folder+'/') ||
          relative.split('/').includes('_scratchpad') || !/\.[jt]sx?$/.test(relative))continue;
        const code=text(inside(root,relative));
        if(!code?.includes(folder))continue;
        for(const match of code.matchAll(/(?:from\s*|import\s*\(?\s*)['"]([.][^'"]+)['"]/g)) {
          const dest=path.resolve(root,path.dirname(relative),match[1]);
          check(dest!==info.dir && !dest.startsWith(info.dir+path.sep),'页面目录仍被引用：'+relative);
        }
      }
      check(src.split(importPath).length===2,'该页面目录在入口中有其他引用');
      deck.remove(page.id);
    }
    if(state.pages[page.id] || state.samplePages?.includes(page.id)) {
      delete state.pages[page.id];
      if(state.samplePages) {
        state.samplePages=state.samplePages.filter(id=>id!==page.id);
        if(!state.samplePages.length)delete state.samplePages;
      }
      updates.progress=json(state);
    }
  }
  if(src!==null||contents)updates[entry]=deck.finish(pages);
  if(!scaffold)updates['outlines.json']=json({...outline,pages});
  const result=history(project,course).commit({op,page,folder,contents,updates});
  return {...result,number:op==='remove'?n+1:pages.indexOf(page)+1,entry,source:folder?path.join(root,'pages',folder):undefined};
}
