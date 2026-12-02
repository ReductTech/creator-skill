// Rendering and editing share the frozen Groups engine. No PDF conversion here.
import './engine/component-groups.js';
import './engine/component-clipboard.js';
import {selectionState,viewOperation} from './selection';

export type Matrix = [number, number, number, number, number, number];
export type Box = [number, number, number, number];
export interface FigureNode {
  id: string; kind: 'component' | 'group'; name: string; parent_id: string | null;
  matrix: Matrix; asset_ref?: string; local_bbox?: Box; paint_rank?: number;
  source_component_id?: string; source_instance_id?: string; placement?: unknown;
  [key: string]: unknown;
}
export interface Scene {
  schema_version: number; protocol: 'paperfigure-scene-v1'; unit: 'pt';
  nodes: Record<string, FigureNode>;
  assets: Record<string, {svg: string; viewBox: Box}>;
  selection: string[]; editing_root: string | null;
  catalogue: {schema_version: number; protocol: string; definitions: Record<string, Definition>};
  [key: string]: unknown;
}
export interface Definition { definition_id: string; name: string; [key: string]: unknown }
interface Operation {status: string; state: Scene; result: Record<string, unknown>; error?: {code: string; message: string}}
interface Groups {
  scene(): Scene; validate(s: Scene): unknown; verifyAssets(a: Scene['assets']): Promise<boolean>;
  verifyDefinition(d: Definition): Promise<boolean>;
  operate(s: Scene, action: string, parameters?: Record<string, unknown>): Promise<Operation>;
  children(s: Scene, parent: string | null): FigureNode[];
  roots(s: Scene): string[]; leaves(s: Scene, ids: string[]): FigureNode[];
  world(s: Scene, id: string): Matrix; bounds(s: Scene, ids: string[]): Box | null;
  hash(text: string): Promise<string>;
  mapBox(b: Box, m: Matrix): Box; union(bs: Box[]): Box | null;
  payload(s: Scene, id: string): ComponentPayload;
}
export interface ComponentPayload {
  type?: string; version?: number; svg?: string; sourceComponentId?: string;
  sourceInstanceId?: string; name?: string; suggestedSize?: number[]; placement?: unknown;
  [key: string]: unknown;
}
interface Clipboard {
  validateSVG(svg: string): {box: Box}; namespaceSVG(svg: string, id: string, source: string): string;
  encode(p: ComponentPayload): string; decode(text: string): ComponentPayload;
  copy(p: ComponentPayload): Promise<unknown>;
  readEvent(e: ClipboardEvent): ComponentPayload; writeEvent(e: ClipboardEvent, p: ComponentPayload): void;
}
export const G = (window as unknown as {PaperFigureGroups: Groups}).PaperFigureGroups;
export const C = (window as unknown as {PaperFigureClipboard: Clipboard}).PaperFigureClipboard;
export const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value));

export function sceneBounds(scene: Scene): Box {
  const assembly=scene.assembly as {current_state?:string;proof_json?:string}|undefined;
  if(assembly?.current_state==='pristine'&&assembly.proof_json){
    const v=JSON.parse(assembly.proof_json).canvas?.viewBox as Box|undefined;
    if(v)return [v[0],v[1],v[0]+v[2],v[1]+v[3]];
  }
  // SVG viewports include strokes, clipping margins and zero-ink components.
  // Fit is a presentation transform; the source matrices never change.
  return G.union(G.leaves(scene, G.roots(scene)).flatMap(n => {
    const v = scene.assets[n.asset_ref!].viewBox;
    const world=G.world(scene,n.id);
    return [G.mapBox([v[0], v[1], v[0]+v[2], v[1]+v[3]],world),G.mapBox(n.local_bbox!,world)];
  })) || [0, 0, 1600, 900];
}

async function verifyResources(assets:Scene['assets']) {
  await G.verifyAssets(assets);
  for (const a of Object.values(assets)) {
    const actual = C.validateSVG(a.svg).box;
    if (actual.some((v, i) => Math.abs(v-a.viewBox[i]) > 1e-6)) throw Error('SVG viewBox 与素材记录不一致');
  }
}
export async function verifyScene(value: Scene): Promise<Scene> {
  G.validate(value);await verifyResources(value.assets);
  await verifyAssembly(value);
  for (const d of Object.values(value.catalogue.definitions)){await G.verifyDefinition(d);await verifyResources((d.bundle as {assets:Scene['assets']}).assets);}
  return clone(value);
}

interface AssemblyProof {proof_json:string;sha256:string;current_state:'pristine'|'edited'}
const ordered=(v:unknown):unknown=>Array.isArray(v)?v.map(ordered):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b)).map(([k,x])=>[k,ordered(x)])):v;
const same=(a:unknown,b:unknown)=>JSON.stringify(ordered(a))===JSON.stringify(ordered(b));
async function verifyAssembly(value:Scene) {
  const source=value.source as Record<string,unknown>|undefined,assembly=value.assembly as AssemblyProof|undefined;
  if(!assembly){if(source?.kind==='pdf_objects'||source?.pdf||source?.pdf_sha256)throw Error('PDF_ASSEMBLY_PROOF_REQUIRED：请使用 assemble-scene');return;}
  if(await G.hash(assembly.proof_json)!==assembly.sha256)throw Error('ASSEMBLY_PROOF_HASH_MISMATCH');
  const proof=JSON.parse(assembly.proof_json);
  if(proof.protocol!=='paperfigure-assembly-v1'||proof.coverage.status!=='verified_exact_once'||proof.source.sha256!==source?.sha256)throw Error('ASSEMBLY_PROOF_INVALID');
  for(const row of proof.layers) {
    for(const ref of [row.asset_ref,row.original_asset_ref])if(!value.assets[ref])throw Error('ASSEMBLY_ASSET_MISSING');
    if(assembly.current_state==='pristine'){
      const n=value.nodes[row.node_id];
      if(!n||n.asset_ref!==row.asset_ref||n.parent_id!==row.parent_id||n.paint_rank!==row.sequence_index||!same(n.matrix,row.matrix)||!same(n.placement,row.placement))throw Error('ASSEMBLY_INSTANCE_CHANGED');
    }
  }
  if(assembly.current_state==='pristine'){
    const ids=Object.values(value.nodes).filter(n=>n.kind==='component').map(n=>n.source_instance_id).sort();
    if(!same(ids,[...proof.expected_primitive_ids].sort()))throw Error('ASSEMBLY_SCENE_COVERAGE_INVALID');
    const parents=Object.fromEntries(Object.values(value.nodes).filter(n=>n.kind==='group').map(n=>[n.id,n.parent_id]));
    if(!same(parents,proof.group_parents))throw Error('ASSEMBLY_HIERARCHY_CHANGED');
  }else if(assembly.current_state!=='edited')throw Error('ASSEMBLY_CURRENT_STATE_REQUIRED');
}
function markEdited(value:Scene) {if(value.assembly)(value.assembly as AssemblyProof).current_state='edited';}

export function createFigureStore() {
  let state = G.scene(), queue = Promise.resolve<unknown>(undefined);
  let revision=0,contentRevision=0;
  let interaction:Record<string,unknown>|null=null;
  let undo: Scene[] = [], redo: Scene[] = [];
  const listeners = new Set<() => void>();
  const emit = (content=true) => {revision++;if(content)contentRevision++;listeners.forEach(fn => fn());};
  const serial = <T,>(fn: () => Promise<T>) => {
    const next = queue.then(fn); queue = next.catch(() => undefined); return next;
  };
  const checkRevision=(expected?:number)=>{if(expected!==undefined&&revision!==expected)throw Error('STALE_SELECTION：请重新读取当前选择');};
  const command = (action: string, parameters: Record<string, unknown> = {}, expected?:number) => serial(async () => {
    checkRevision(expected);
    const view=viewOperation(state,action,parameters);
    if(view){state=view;emit(false);return {status:'success',state,result:{}};}
    if(action==='component_add'){
      const box=C.validateSVG(parameters.svg as string).box;
      if(parameters.viewBox&&(parameters.viewBox as number[]).some((v,i)=>v!==box[i]))throw Error('SVG viewBox 与素材记录不一致');
      parameters={...parameters,viewBox:box};
    }
    if(action==='group_paste')await verifyResources((parameters.payload as {bundle:{assets:Scene['assets']}}).bundle.assets);
    if(action==='group_load'){
      const d=(parameters.definition||state.catalogue.definitions[String(parameters.definition_id)]) as Definition|undefined;
      if(d)await verifyResources((d.bundle as {assets:Scene['assets']}).assets);
    }
    if(action==='catalogue_import')for(const d of Object.values((parameters.catalogue as Scene['catalogue']).definitions))await verifyResources((d.bundle as {assets:Scene['assets']}).assets);
    const result = await G.operate(state, action, parameters);
    if (result.status !== 'success') throw Error(`${result.error?.code}: ${result.error?.message}`);
    for(const [key,asset]of Object.entries(result.state.assets)) {
      const old=state.assets[key];
      if(old&&old.svg===asset.svg&&old.viewBox.every((v,i)=>v===asset.viewBox[i])) result.state.assets[key]=old;
    }
    if (!['select', 'enter_group', 'exit_group'].includes(action)) {
      // Keep original assets shared across history entries; operations never mutate their SVGs.
      undo.push(state); undo = undo.slice(-40); redo = [];
      markEdited(result.state);
    }
    state = result.state; emit(); return result;
  });
  const store = {
    getSnapshot: () => state,
    getRevision: () => revision,
    getContentRevision:()=>contentRevision,
    select:(ids:string[],scope?:string|null,expected?:number)=>serial(async()=>{
      checkRevision(expected);state=selectionState(state,ids,scope);emit(false);
    }),
    getInteraction:()=>interaction,
    setInteraction:(value:Record<string,unknown>|null)=>{interaction=value;},
    subscribe(fn: () => void) {listeners.add(fn); return () => {listeners.delete(fn);};},
    command,
    importScene: (value: Scene, current: () => boolean = () => true) => serial(async () => {
      const checked = await verifyScene(value); if(!current())return false;
      state = checked; undo = []; redo = []; emit(); return true;
    }),
    exportScene: () => clone(state),
    undo: (expected?:number) => serial(async () => {checkRevision(expected);const previous=undo.pop(); if(previous){redo.push(state); state=previous; emit();}}),
    redo: (expected?:number) => serial(async () => {checkRevision(expected);const next=redo.pop(); if(next){undo.push(state); state=next; emit();}}),
    replaceSVG: (id:string,svg:string,expected?:number) => serial(async()=>{
      checkRevision(expected);
      const node=state.nodes[id];if(!node||node.kind!=='component')throw Error('需要选择单个叶组件');
      const {box}=C.validateSVG(svg),key='svg-'+await G.hash(svg),next=clone(state);
      next.assets[key]={svg,viewBox:box};
      const changed=next.nodes[id];changed.source_asset_ref ||= node.asset_ref;
      changed.asset_ref=key;
      markEdited(next);
      changed.svg_edit_history=[...((node.svg_edit_history as unknown[])||[]),{from:node.asset_ref,to:key}];
      if(box.some((v,i)=>v!==state.assets[node.asset_ref!].viewBox[i]))changed.local_bbox=[box[0],box[1],box[0]+box[2],box[1]+box[3]];
      G.validate(next);undo.push(state);undo=undo.slice(-40);redo=[];state=next;emit();
      return {id,asset_ref:key,original_asset_ref:changed.source_asset_ref};
    }),
    async add(payload: ComponentPayload, point?: number[], expected?:number) {
      const value = C.decode(C.encode(payload));
      if (value.version === 2) return command('group_paste', {payload: value, offset: point || [24,24]},expected);
      const v = C.validateSVG(value.svg!).box;
      const sx = value.suggestedSize ? value.suggestedSize[0]/v[2] : 1;
      const sy = value.suggestedSize ? value.suggestedSize[1]/v[3] : 1;
      const p = point || [v[0]+24, v[1]+24];
      return command('component_add', {svg:value.svg, viewBox:v, source_component_id:value.sourceComponentId,
        source_instance_id:value.sourceInstanceId, name:value.name, placement:value.placement,
        matrix:[sx,0,0,sy,p[0]-v[0]*sx,p[1]-v[1]*sy]},expected);
    },
    selectedPayload(): ComponentPayload {
      if(state.selection.length!==1) throw Error('请选择一个组件或组合；多选后可先组合');
      const n=state.nodes[state.selection[0]];
      if(n.kind==='group') return G.payload(state,n.id);
      const v=state.assets[n.asset_ref!], w=G.world(state,n.id);
      // v1 has no affine matrix. Preserve rotated/mirrored instances in a v2 bundle.
      if(w[1]!==0 || w[2]!==0 || w[0]<=0 || w[3]<=0) {
        const temporary=G.scene(),id='pf-affine-copy-'+crypto.randomUUID();
        temporary.assets={[n.asset_ref!]:v};
        temporary.nodes[id]={id,kind:'group',name:n.name,parent_id:null,matrix:w};
        temporary.nodes[n.id]={...clone(n),parent_id:id,matrix:[1,0,0,1,0,0]};
        return G.payload(temporary,id);
      }
      // writeEvent expects a complete wire payload, unlike copy(), which normalizes
      // its input. Plain clipboard text must decode without an HTML fallback.
      return C.decode(C.encode({svg:v.svg, sourceComponentId:n.source_component_id, sourceInstanceId:n.source_instance_id,
        name:n.name, placement:n.placement, suggestedSize:[v.viewBox[2]*w[0],v.viewBox[3]*w[3]]}));
    },
  };
  return store;
}
export type FigureStore = ReturnType<typeof createFigureStore>;

export function downloadJSON(name: string, value: unknown) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  const link=document.createElement('a'); link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
