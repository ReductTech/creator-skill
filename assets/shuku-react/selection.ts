import type {Scene} from './scene';

// Only selection and navigation are view state. Geometry edits remain in Groups.
function node(scene:Scene,id:unknown){
  const n=typeof id==='string'?scene.nodes[id]:undefined;
  if(!n)throw Error('NODE_NOT_FOUND: 组件或组合不存在：'+String(id));return n;
}
export function selectionState(scene:Scene,ids:unknown,scope:unknown=scene.editing_root):Scene{
  if(!Array.isArray(ids)||new Set(ids).size!==ids.length)throw Error('INVALID_SELECTION: 选择必须是互不重复的 ID 数组');
  for(const id of ids)node(scene,id);
  if(scope!==null&&node(scene,scope).kind!=='group')throw Error('NOT_GROUP: 此操作需要组合');
  return {...scene,selection:ids.slice(),editing_root:scope as string|null};
}
export function viewOperation(scene:Scene,action:string,p:Record<string,unknown>):Scene|null{
  if(!['select','enter_group','exit_group'].includes(action))return null;
  if(!p||typeof p!=='object'||Array.isArray(p))throw Error('INVALID_PARAMETERS: parameters 必须是对象');
  if(action==='select')return selectionState(scene,p.ids||[]);
  if(action==='enter_group'){
    const group=node(scene,p.id);if(group.kind!=='group')throw Error('NOT_GROUP: 此操作需要组合');
    return selectionState(scene,[],group.id);
  }
  return selectionState(scene,[],scene.editing_root?node(scene,scene.editing_root).parent_id:null);
}
