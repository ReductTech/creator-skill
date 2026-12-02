import { SceneDeck, type DeckDefinition } from '@shuku/course-style/react/presentation';
import { Figure2Page } from './pages/Figure2Page/Figure2Page';
import outline from './outlines.json';

export const deck: DeckDefinition = {
  id: outline.id,
  title: outline.title,
  scenes: [{ id: outline.pages[0].id, title: outline.pages[0].title, render: () => <Figure2Page /> }],
};

export function MossFigure2Ppt() {
  return (
    <SceneDeck
      catalog={[deck]}
      moduleId={outline.id}
      assetId={outline.id}
      progressKey={`lesson-flow:${outline.id}`}
    />
  );
}