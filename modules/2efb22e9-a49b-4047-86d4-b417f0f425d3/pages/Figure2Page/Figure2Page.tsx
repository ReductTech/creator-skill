import { PaperFigure } from '../../components/paperfigure/PaperFigure';

const sceneUrl = new URL('../../assets/paperfigure.scene.json', import.meta.url).href;

export function Figure2Page() {
  return <PaperFigure src={sceneUrl} title="MOSS-Image Figure 2" />;
}
