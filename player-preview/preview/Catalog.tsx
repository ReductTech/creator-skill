import {useEffect,useRef,useState} from 'react';
import {BookOpen,Boxes,Check,ChevronDown,FileQuestion,FolderOpen,Layers3,List,MonitorPlay,Play,Presentation,Search,SearchX,X} from 'lucide-react';
import courses from 'virtual:preview-catalog';
import logo from '../src/assets/shuku-cn-black.svg';
import './catalog.css';

type Course=typeof courses[number];
const number=(value:number)=>String(value).padStart(2,'0');
const viewer=(c:Course,i:number)=>'?course='+c.id+'&view=ppt&page='+c.pages[i].id;
const guide=(c:Course)=>'?course='+c.id+'&view=guide';

function Poster({course,index,small=false}:{course:Course;index:number;small?:boolean}){
  const page=course.pages[index];
  const palette=parseInt(course.id.slice(0,4),16)%5;
  const url=page&&course.ppt?.entry?'/__creator/poster?course='+encodeURIComponent(course.id)+'&page='+encodeURIComponent(page.id):'';
  const [loaded,setLoaded]=useState('');
  return <div className="lib-poster" aria-hidden="true">
    {(!url||loaded!==url)&&<div className="lib-fallback" data-tone={palette}>
      <svg viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice">
        {Array.from({length:26},(_,i)=><ellipse key={i} cx={536+i*4} cy={201+i*(palette%2?3:5)} rx={80+i*8} ry={128+palette*21+i*6} fill="none" stroke="currentColor" strokeWidth="1.2" transform={'rotate('+(palette*34+21+i*1.5)+' 480 180)'}/>)}
      </svg>
      {small?<Presentation size={18}/>:<strong>{index?page?.title:course.title}</strong>}
    </div>}
    {url&&<img key={url} src={url} style={{opacity:loaded===url?1:0}} onLoad={()=>setLoaded(url)} loading={small?'lazy':'eager'} alt=""/>}
  </div>;
}

function CourseCard({course:c,feature=false}:{course:Course;feature?:boolean}){
  const [index,select]=useState(0);
  const pages=c.pages;
  const playable=Boolean(c.ppt?.entry&&pages.length);
  const hasList=feature&&playable&&pages.length>1;
  const href=playable?viewer(c,index):c.entry?guide(c):undefined;
  const label=playable?(index?'从此页播放':'播放课件'):'课程导览';
  return <article className={'lib-card'+(hasList?' lib-feature':'')}>
    <div className="lib-focus">
      <a className="lib-cover" href={href} aria-label={label+' · '+c.title}>
        <Poster course={c} index={index}/>
        {href&&<span className="lib-overlay"><Play size={26} fill="currentColor"/></span>}
      </a>
      <div className="lib-description">
        <div className="lib-copy">
          <h2 title={c.title}>{c.title}</h2>
          <div className="lib-meta">
            <Layers3 size={15}/>{pages.length} 页
            <i/>{c.badge||'交互课件'}
            {playable&&c.entry&&<a href={guide(c)}>课程导览</a>}
          </div>
        </div>
        {href?<a className="lib-play" href={href}><Play fill="currentColor" size={16}/>{label}</a>:<span className="lib-unavailable">暂无预览</span>}
      </div>
      {c.description&&<p className="lib-caption">{c.description}</p>}
    </div>
    {hasList&&<aside className="lib-outline" aria-label="页面预览">
      <div className="lib-outline-top"><List size={19}/><h3>课程目录</h3><span>{number(index+1)} / {number(pages.length)}</span></div>
      <div className="lib-items">{pages.map((p,i)=>
        <button key={p.id} type="button" title={p.title} aria-pressed={index===i} onClick={()=>select(i)}>
          <span className="lib-number">{number(i+1)}</span>
          <Poster course={c} index={i} small/>
          <span className="lib-page-title">{p.title||'第 '+(i+1)+' 页'}</span>
          {index===i&&<Check size={17} strokeWidth={2.5}/>}
        </button>
      )}</div>
    </aside>}
  </article>;
}

function Header(){
  const menu=useRef<HTMLDetailsElement>(null);
  useEffect(()=>{
    const close=(e:Event)=>{if(menu.current&&!menu.current.contains(e.target as Node))menu.current.open=false;};
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'&&menu.current?.open){menu.current.open=false;menu.current.querySelector('summary')?.focus();}};
    document.addEventListener('pointerdown',close);
    document.addEventListener('keydown',escape);
    return ()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',escape);};
  },[]);
  return <header className="lib-header"><div className="lib-wrap">
    <div className="lib-brand"><img src={logo} alt="术库"/><span>本地工作台</span></div>
    <nav aria-label="创作工具">
      <a href="?wiki=author"><BookOpen size={18}/>创作 Wiki</a>
      <details ref={menu}>
        <summary><Boxes size={18}/>示例<ChevronDown size={14}/></summary>
        <div className="lib-menu">
          <a href="?demo=1"><MonitorPlay size={18}/>播放器交互演示</a>
          <a href="?demo=survey"><FileQuestion size={18}/>问卷与调研</a>
          <a href="?demo=survey-template"><List size={18}/>问卷控件模板</a>
        </div>
      </details>
      <span className="lib-status"><i/>本地预览</span>
    </nav>
  </div></header>;
}

export function Catalog(){
  const [folder,setFolder]=useState('');
  const [search,setSearch]=useState('');
  const input=useRef<HTMLInputElement>(null);
  const busy=folder==='正在选择工程…';
  useEffect(()=>{
    document.title='课程库 · 术库';
    const focus=(e:KeyboardEvent)=>{
      if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&document.activeElement!==input.current){e.preventDefault();input.current?.focus();}
    };
    document.addEventListener('keydown',focus);
    return ()=>document.removeEventListener('keydown',focus);
  },[]);
  async function openFolder(){
    setFolder('正在选择工程…');
    try{
      const response=await fetch('/__creator/folder',{method:'POST',headers:{'x-creator-ui':'1'}});
      const data=await response.json();
      setFolder(data.error||'');
    }catch{setFolder('未能打开文件夹，请在终端使用 creator preview <工程路径>。');}
  }
  const query=search.trim().toLowerCase();
  const visible=courses.filter(c=>(c.title+' '+c.id).toLowerCase().includes(query));
  return <div className="lib">
    <Header/>
    <main className="lib-wrap lib-main">
      <div className="lib-toolbar">
        <h1>课程库<span>{visible.length}</span></h1>
        <label className="lib-search"><Search size={18}/><input ref={input} type="search" placeholder="搜索课程名称或 UUID" aria-label="查找课程" value={search} onChange={e=>setSearch(e.target.value)}/>
          {search?<button type="button" aria-label="清空搜索" onClick={()=>{setSearch('');input.current?.focus();}}><X size={16}/></button>:<kbd>/</kbd>}
        </label>
        <button type="button" className="lib-folder" disabled={busy} onClick={openFolder}><FolderOpen size={18}/>{busy?folder:'打开工程文件夹'}</button>
      </div>
      {folder&&!busy&&<p className="lib-error" role="alert">{folder}</p>}
      {visible.length?<div className={'lib-grid'+(courses.length===1?' lib-single':'')}>
        {visible.map(c=><CourseCard key={c.id} course={c} feature={courses.length===1}/>)}
      </div>:<div className="lib-empty">
        {courses.length?<><SearchX size={38}/><h2>没有匹配的课程</h2><button onClick={()=>setSearch('')}>显示全部课程</button></>:<>
        <FolderOpen size={42}/><h2>还没有课程</h2><button onClick={openFolder} disabled={busy}>选择本地工程</button></>}
      </div>}
    </main>
  </div>;
}
