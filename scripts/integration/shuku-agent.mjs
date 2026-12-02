// Optional Vite middleware: current Agent CLI <-> live React scene. No chat service.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

export function paperfigureAgentPlugin(targetRoot){
  const prefix='/__paperfigure_agent',sessions=new Map(),pending=new Map();let focused=null;
  const root=targetRoot&&path.join(targetRoot,'_scratchpad','agent-preview');
  function json(response,status,value){response.statusCode=status;response.setHeader('Content-Type','application/json; charset=utf-8');response.setHeader('Cache-Control','no-store');response.end(JSON.stringify(value));}
  const hash=value=>crypto.createHash('sha256').update(value).digest('hex');
  const atomic=(file,value)=>{fs.mkdirSync(path.dirname(file),{recursive:true});const temp=file+'.tmp';fs.writeFileSync(temp,JSON.stringify(value));fs.renameSync(temp,file);};
  function persist(s){
    const digest=hash(JSON.stringify([s.scene.nodes,Object.keys(s.scene.assets),s.scene.catalogue]));
    if(digest===s.digest)return;
    if(s.digest)atomic(path.join(s.directory,'history',String(Date.now())+'-'+s.digest.slice(0,10)+'.json'),s.previous);
    atomic(path.join(s.directory,'scene.json'),s.scene);s.previous=s.scene;s.digest=digest;
  }
  async function body(request){let length=0;const chunks=[];for await(const chunk of request){length+=chunk.length;if(length>64*1024*1024)throw Error('Request exceeds 64 MiB');chunks.push(chunk);}return JSON.parse(Buffer.concat(chunks).toString('utf8'));}
  function find(id){
    let s=sessions.get(id||focused);
    if(!id&&(!s||Date.now()-s.seen>15000)){
      const candidates=[...sessions.values()].filter(item=>Date.now()-item.seen<15000&&(!s||item.document===s.document));
      if(candidates.length===1){s=candidates[0];focused=s.instance;}
    }
    if(!s||Date.now()-s.seen>15000)throw Error('没有明确的已连接论文图；请点击目标组件，或用 sessions 指定页面');return s;
  }
  return {name:'paperfigure-agent-bridge',configureServer(server){
    if(!root)return;
    server.middlewares.use(async(req,res,next)=>{
      const url=new URL(req.url||'/', 'http://localhost');if(!url.pathname.startsWith(prefix+'/'))return next();
      try{
        // The bridge is local to the preview origin and never enables CORS.
        if(req.headers.origin&&new URL(req.headers.origin).host!==req.headers.host)return json(res,403,{error:'Cross-origin request refused'});
        const route=url.pathname.slice(prefix.length),value=req.method==='POST'?await body(req):{};
        if(route==='/join'&&req.method==='POST'){
          if(typeof value.instance!=='string'||!/^pf-session-[a-f0-9-]{36}$/.test(value.instance))throw Error('Invalid session');
          const seed=String(value.seed||hash(JSON.stringify(value.scene)));if(!/^[a-f0-9]{64}$/.test(seed))throw Error('Invalid seed');
          const document=String(value.document),directory=path.join(root,hash(document).slice(0,20),seed.slice(0,20));
          const file=path.join(directory,'scene.json');let scene=value.scene;
          if(fs.existsSync(file))scene=JSON.parse(fs.readFileSync(file,'utf8'));
          const s={instance:value.instance,document,title:value.title,directory,scene,context:value.context,seen:Date.now(),jobs:[],digest:null,previous:null};
          const previous=sessions.get(value.replaces);
          if(focused===value.replaces&&previous?.document===document)focused=s.instance;
          sessions.set(s.instance,s);focused ||= s.instance;persist(s);return json(res,200,{scene});
        }
        if(route==='/sessions')return json(res,200,{focused,sessions:[...sessions.values()].filter(s=>Date.now()-s.seen<15000).map(s=>({instance:s.instance,document:s.document,title:s.title,revision:s.context.revision,selected_ids:s.context.selected_ids}))});
        if(route==='/selection'){const s=find(url.searchParams.get('instance'));return json(res,200,{instance:s.instance,document:s.document,title:s.title,...s.context});}
        if(route==='/poll'){const s=find(url.searchParams.get('instance'));s.seen=Date.now();return json(res,200,s.jobs.splice(0));}
        if(route==='/focus'){const s=find(value.instance);focused=s.instance;s.seen=Date.now();return json(res,200,{status:'focused'});}
        if(route==='/state'){
          const s=find(value.instance);s.context=value.context;s.seen=Date.now();
          if(value.scene){s.scene=value.scene;persist(s);}
          s.scene.selection=value.context.selected_ids;s.scene.editing_root=value.context.editing_root;
          return json(res,200,{revision:s.context.revision});
        }
        if(route==='/run'){
          const s=find(value.instance),id=crypto.randomUUID();
          const expected=value.request.expected_revision;
          if(expected!==undefined&&expected!==s.context.revision)return json(res,409,{error:'STALE_SELECTION：请重新读取选择'});
          return await new Promise(resolve=>{
            const timer=setTimeout(()=>{pending.delete(id);s.jobs=s.jobs.filter(j=>j.id!==id);json(res,504,{error:'页面未确认操作；请读取选择核实，不要盲目重试'});resolve();},25000);
            pending.set(id,{instance:s.instance,finish:reply=>{clearTimeout(timer);json(res,reply.error?409:200,reply.error?{error:reply.error}:reply.result);resolve();}});
            s.jobs.push({id,request:value.request});
          });
        }
        if(route==='/reply'){
          const job=pending.get(value.id);if(job&&job.instance===value.instance){pending.delete(value.id);job.finish(value);}return json(res,200,{status:'received'});
        }
        return json(res,404,{error:'Unknown bridge endpoint'});
      }catch(error){return json(res,400,{error:error.message});}
    });
  }};
}
