// Screen-space interaction only. Never writes SVG geometry or presentation styles.
import type {Scene} from './scene';

export const PICK_RADIUS=6;
export type Point={x:number;y:number};
type Rect={left:number;top:number;right:number;bottom:number;width:number;height:number};
export interface Hit {id:string;distance:number;score:number;feature:boolean;paint:number;area:number;element_id:string|null;reason:'paint'|'near-geometry'|'near-content'}
interface Shape {id:string;el:SVGGraphicsElement;shadow:ShadowRoot;rect:Rect;matrix:DOMMatrix;inverse:DOMMatrix;fill:boolean;stroke:boolean;strokeRadius:number;feature:boolean;paint:number;area:number;points?:Point[];length?:number}
export interface PickTarget {id:string;leaf_id:string;hit:Hit}
const drawable='path,rect,circle,ellipse,line,polyline,polygon,text,image,use';
const hiddenResource='defs,clipPath,mask,pattern,marker,symbol';
const map=(m:DOMMatrix,p:Point):Point=>({x:m.a*p.x+m.c*p.y+m.e,y:m.b*p.x+m.d*p.y+m.f});
const paint=(s:string)=>s!=='none'&&s!=='transparent'&&!/rgba\([^)]*,\s*0(?:\.0*)?\s*\)/.test(s);
const expanded=(r:Rect,p:Point,radius:number)=>p.x>=r.left-radius&&p.x<=r.right+radius&&p.y>=r.top-radius&&p.y<=r.bottom+radius;
const rectDistance=(r:Rect,p:Point)=>Math.hypot(Math.max(r.left-p.x,0,p.x-r.right),Math.max(r.top-p.y,0,p.y-r.bottom));
export function closestSegment(p:Point,a:Point,b:Point){
  const dx=b.x-a.x,dy=b.y-a.y,q=dx*dx+dy*dy,t=q?Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/q)):0;
  const point={x:a.x+t*dx,y:a.y+t*dy};return {point,t,distance:Math.hypot(p.x-point.x,p.y-point.y)};
}
function pathPoints(shape:Shape){
  if(shape.points)return shape.points;
  const el=shape.el as SVGGeometryElement;
  if(typeof el.getTotalLength!=='function')return [];
  const length=el.getTotalLength();if(!Number.isFinite(length))return [];
  const first=el.getPointAtLength(0),last=el.getPointAtLength(length);
  const straight=Math.abs(Math.hypot(last.x-first.x,last.y-first.y)-length)<1e-5;
  const scale=Math.max(Math.hypot(shape.matrix.a,shape.matrix.b),Math.hypot(shape.matrix.c,shape.matrix.d));
  const steps=straight?1:Math.max(8,Math.min(2048,Math.ceil(length*scale/6)));
  const points:Point[]=[];for(let i=0;i<=steps;i++)points.push(map(shape.matrix,el.getPointAtLength(length*i/steps)));
  shape.points=points;shape.length=length;return points;
}

export class SVGHitIndex {
  private signature='';private shapes:Shape[]=[];private generation=0;
  private last:{signature:string;point:Point;hits:Hit[]}|null=null;
  cacheHit=false;
  invalidate(){this.generation++;}
  find(viewport:HTMLElement,scene:Scene,geometryVersion:string,p:Point,radius=PICK_RADIUS):Hit[]{
    const box=viewport.getBoundingClientRect();
    const signature=JSON.stringify([this.generation,geometryVersion,box.x,box.y,box.width,box.height,radius]);
    this.cacheHit=Boolean(this.last&&this.last.signature===signature&&this.last.point.x===p.x&&this.last.point.y===p.y);
    if(this.cacheHit)return this.last!.hits;
    if(signature!==this.signature){this.build(viewport,scene);this.signature=signature;}
    // Native probes retain browser clipping/dash/use/text semantics. Occluded SVGs
    // are included in elementsFromPoint, so overlap candidates remain selectable.
    const nativeCache=new Map<ShadowRoot,Map<string,Element[]>>();
    const hostCache=new Map<string,Element[]>();
    const native=(shape:Shape,q:Point)=>{
      const key=q.x.toFixed(3)+','+q.y.toFixed(3);
      let hosts=hostCache.get(key);if(!hosts){hosts=document.elementsFromPoint(q.x,q.y);hostCache.set(key,hosts);}
      if(!hosts.includes(shape.shadow.host))return false;
      let cache=nativeCache.get(shape.shadow);if(!cache){cache=new Map();nativeCache.set(shape.shadow,cache);}
      let hits=cache.get(key);
      if(!hits){hits=shape.shadow.elementsFromPoint(q.x,q.y);cache.set(key,hits);}
      return hits.some(hit=>hit===shape.el||shape.el.contains(hit));
    };
    const visibleNear=(shape:Shape,q:Point)=>{
      for(const [x,y]of [[0,0],[.2,0],[-.2,0],[0,.2],[0,-.2]]){
        const point={x:q.x+x,y:q.y+y};if(native(shape,point))return point;
      }return null;
    };
    const best=new Map<string,Hit>();
    for(const shape of this.shapes){
      if(!expanded(shape.rect,p,radius+shape.strokeRadius))continue;
      let distance=Infinity,reason:Hit['reason']='paint';
      if(native(shape,p))distance=0;
      else if(typeof (shape.el as SVGGeometryElement).getTotalLength==='function'){
        const points=pathPoints(shape),near=[];
        for(let i=1;i<points.length;i++){
          const item=closestSegment(p,points[i-1],points[i]);
          if(item.distance<=radius+shape.strokeRadius+.5)near.push({...item,length:(i-1+item.t)*shape.length!/(points.length-1)});
        }
        near.sort((a,b)=>a.distance-b.distance);
        for(const item of near.slice(0,12)){
          const el=shape.el as SVGGeometryElement,total=shape.length!;
          const actual=map(shape.matrix,el.getPointAtLength(item.length));
          let visible=visibleNear(shape,actual);
          if(!visible){
            const a=Math.max(0,item.length-.05),b=Math.min(total,item.length+.05);
            const pa=map(shape.matrix,el.getPointAtLength(a)),pb=map(shape.matrix,el.getPointAtLength(b));
            const derivative=Math.hypot(pb.x-pa.x,pb.y-pa.y)/Math.max(1e-9,b-a);
            for(const offset of [.5,-.5,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6]){
              const candidate=map(shape.matrix,el.getPointAtLength(Math.max(0,Math.min(total,item.length+offset/Math.max(.0001,derivative)))));
              if(Math.hypot(candidate.x-p.x,candidate.y-p.y)>radius+.3)continue;
              const painted=visibleNear(shape,candidate);if(painted){visible=painted;break;}
            }
          }
          if(!visible)continue;
          let d=Math.hypot(p.x-visible.x,p.y-visible.y);
          if(d>radius){
            const direction={x:(visible.x-p.x)/d,y:(visible.y-p.y)/d};
            if(!native(shape,{x:p.x+direction.x*radius,y:p.y+direction.y*radius}))continue;
            let low=0,high=radius;for(let step=0;step<6;step++){const middle=(low+high)/2;
              if(native(shape,{x:p.x+direction.x*middle,y:p.y+direction.y*middle}))high=middle;else low=middle;}
            d=high;
          }
          if(d<=radius){distance=Math.min(distance,d);reason='near-geometry';}
        }
      }else if(rectDistance(shape.rect,p)<=radius){
        // Native probes, rather than an expanded text/image bounding rectangle,
        // avoid selecting clipped content and transparent gaps in an SVG viewport.
        const nearest={x:Math.max(shape.rect.left,Math.min(shape.rect.right,p.x)),y:Math.max(shape.rect.top,Math.min(shape.rect.bottom,p.y))};
        const probes=[nearest];for(const r of [radius/2,radius])for(let i=0;i<8;i++)probes.push({x:p.x+Math.cos(i*Math.PI/4)*r,y:p.y+Math.sin(i*Math.PI/4)*r});
        for(const q of probes)if(native(shape,q)){distance=Math.min(distance,Math.hypot(q.x-p.x,q.y-p.y));reason='near-content';}
      }
      if(distance>radius)continue;
      // Prefer a nearby fine feature over a large backdrop, but preserve exact
      // text/small-object hits and paint order for otherwise equivalent objects.
      const score=distance+(!shape.feature&&shape.fill&&shape.area>4096?8:0);
      const hit:Hit={id:shape.id,distance,score,feature:shape.feature,paint:shape.paint,area:shape.area,
        element_id:shape.el.getAttribute('data-pf-source-element-id')||shape.el.getAttribute('data-primitive-id'),reason};
      const old=best.get(shape.id);if(!old||score<old.score)best.set(shape.id,hit);
    }
    const hits=[...best.values()].sort((a,b)=>a.score-b.score||a.distance-b.distance||b.paint-a.paint||a.area-b.area||a.id.localeCompare(b.id));
    this.last={signature,point:{...p},hits};return hits;
  }
  private build(viewport:HTMLElement,scene:Scene){
    this.shapes=[];const opacity=new WeakMap<Element,number>();
    const alpha=(el:Element):number=>{const saved=opacity.get(el);if(saved!==undefined)return saved;
      const parent=el.parentElement,value=Number(getComputedStyle(el).opacity)*(parent?alpha(parent):1);opacity.set(el,value);return value;};
    for(const host of viewport.querySelectorAll<HTMLElement>('.pf-native-component')){
      const id=host.dataset.nodeId!,node=scene.nodes[id],shadow=host.shadowRoot;
      if(!node||!shadow||host.dataset.resourceReady!=='true')continue;
      const hostRect=host.getBoundingClientRect();
      for(const element of shadow.querySelectorAll<SVGGraphicsElement>(drawable)){
        if(element.closest(hiddenResource))continue;
        const style=getComputedStyle(element);if(style.display==='none'||style.visibility!=='visible'||alpha(element)===0)continue;
        const matrix=element.getScreenCTM();if(!matrix)continue;const inverse=matrix.inverse();if(!Number.isFinite(inverse.a))continue;
        const raw=element.getBoundingClientRect();
        const left=Math.max(raw.left,hostRect.left),right=Math.min(raw.right,hostRect.right),top=Math.max(raw.top,hostRect.top),bottom=Math.min(raw.bottom,hostRect.bottom);
        if(right<left||bottom<top)continue;
        const rect={left,right,top,bottom,width:right-left,height:bottom-top};
        const fill=paint(style.fill)&&Number(style.fillOpacity)>0,stroke=paint(style.stroke)&&Number(style.strokeOpacity)>0;
        if(!fill&&!stroke&&!['text','image','use'].includes(element.localName))continue;
        const scale=Math.max(Math.hypot(matrix.a,matrix.b),Math.hypot(matrix.c,matrix.d));
        const strokeRadius=stroke?Math.max(0,parseFloat(style.strokeWidth)*scale/2):0;
        this.shapes.push({id,el:element,shadow,rect,matrix,inverse,fill,stroke,strokeRadius,
          feature:(stroke&&!fill)||Math.min(rect.width,rect.height)<=6||rect.width*rect.height<=256,
          paint:node.paint_rank||0,area:rect.width*rect.height});
      }
    }
  }
}

export function inScope(scene:Scene,id:string,scope:string|null){
  if(!scope)return true;let n=scene.nodes[id];while(n?.parent_id){if(n.parent_id===scope)return true;n=scene.nodes[n.parent_id];}return false;
}
export function normalTarget(scene:Scene,hits:Hit[],scope=scene.editing_root):PickTarget|null{
  const hit=hits.find(h=>inScope(scene,h.id,scope))||hits[0];if(!hit)return null;
  let id=hit.id;
  if(hit.feature)return {id,leaf_id:hit.id,hit};
  if(scope&&inScope(scene,id,scope)){while(scene.nodes[id].parent_id!==scope)id=scene.nodes[id].parent_id!;}
  else if(!hit.feature&&scene.nodes[id].parent_id)id=scene.nodes[id].parent_id!;
  return {id,leaf_id:hit.id,hit};
}
export function directTarget(scene:Scene,hits:Hit[],scope=scene.editing_root):PickTarget|null{
  const hit=hits.find(h=>inScope(scene,h.id,scope))||hits[0];return hit?{id:hit.id,leaf_id:hit.id,hit}:null;
}
export function overlapTargets(scene:Scene,hits:Hit[],leavesOnly=false):PickTarget[]{
  const out:PickTarget[]=[],seen=new Set<string>();
  const add=(id:string,hit:Hit)=>{if(!seen.has(id)){seen.add(id);out.push({id,leaf_id:hit.id,hit});}};
  for(const hit of hits)add(hit.id,hit);
  if(!leavesOnly)for(const hit of hits){let parent=scene.nodes[hit.id].parent_id;while(parent){add(parent,hit);parent=scene.nodes[parent].parent_id;}}
  return out;
}
