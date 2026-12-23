import {useEffect,useState} from 'react';

type Article={id:string;title:string;content:string;path:string};
function Document({entry,docs}:{entry:Article;docs:Article[]}){
 const link=(value:string)=>{
  const url=new URL(value,'https://local/'+entry.path);
  return docs.find(d=>url.origin==='https://local'&&d.path===decodeURI(url.pathname.slice(1)));
 };
 const inline=(line:string)=>line.split(/(\x60[^\x60]+\x60|\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*)/g).map((chunk,i)=>{
  if(chunk.startsWith('`'))return <code key={i}>{chunk.slice(1,-1)}</code>;
  if(chunk.startsWith('**'))return <strong key={i}>{chunk.slice(2,-2)}</strong>;
  const m=/^\[([^\]]+)\]\(([^)]+)\)$/.exec(chunk);
  if(m){
   const target=link(m[2]);
   if(target)return <a key={i} href={'?wiki='+encodeURIComponent(target.id)}>{m[1]}</a>;
  }
  return chunk;
 });
 return <>{entry.content.split(/^```[^\n]*$/m).map((block,n)=>n%2?<pre key={n}>{block.trim()}</pre>:<section key={n}>
  {block.split('\n').map((line,i)=>{
   if(line.startsWith('# '))return <h1 key={i}>{inline(line.slice(2))}</h1>;
   if(line.startsWith('## '))return <h2 key={i}>{inline(line.slice(3))}</h2>;
   if(line.startsWith('### '))return <h3 key={i}>{inline(line.slice(4))}</h3>;
   return line.trim()?<p key={i}>{inline(line)}</p>:null;
  })}
 </section>)}</>;
}
export function Wiki({id}:{id:string}){
 const [docs,setDocs]=useState<Article[]>([]),[q,search]=useState(''),[error,fail]=useState(false);
 useEffect(()=>{fetch('/__creator/wiki').then(r=>r.json()).then(setDocs).catch(()=>fail(true))},[]);
 const current=docs.find(d=>d.id===id)??docs.find(d=>d.id==='author')??docs[0];
 const hits=docs.filter(d=>(d.title+d.id+d.content).toLowerCase().includes(q.toLowerCase()));
 return <main className="cw-wiki">
  <aside><a href="/">← 返回课程列表</a><h2>创作 Wiki</h2>
   <input type="search" placeholder="搜索标题、命令或正文" aria-label="搜索知识库" value={q} onChange={e=>search(e.target.value)}/>
   <small>本地文档 · {hits.length} 篇</small>
   {hits.map(d=><a key={d.id} aria-current={d===current?'page':undefined} href={'?wiki='+encodeURIComponent(d.id)}>{d.title}</a>)}
  </aside>
  <article>{current?<><small>{current.path}</small><Document entry={current} docs={docs}/></>:error?'无法载入文档，请检查本地服务。':'正在载入文档…'}</article>
 </main>
}
