import {SceneDeck,type DeckDefinition} from '@shuku/course-style/react/presentation';
import {ImageRebuild} from './pages/ImageRebuild/ImageRebuild';
import outline from './outlines.json';
export const deck:DeckDefinition={id:outline.id,title:outline.title,scenes:[{id:outline.pages[0].id,title:outline.pages[0].title,render:()=> <ImageRebuild/>}]};
export function ImagePpt(){return <SceneDeck catalog={[deck]} moduleId={outline.id} assetId={outline.id} progressKey={'integration:'+outline.id}/>;}
