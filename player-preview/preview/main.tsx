import {type ReactNode} from 'react';
import {createRoot} from 'react-dom/client';
import courses, {shukuPublishOrigin} from 'virtual:preview-catalog';
import {LocalPreviewContext} from '../src/LocalPreviewContext';
import {Catalog} from './Catalog';

const container = document.getElementById('root')!;
// Reuse this tab for explicit navigation. Ordinary preview calls leave it alone.
if(container.hasAttribute('data-managed')){
  const windows=new EventSource('/__creator/window');
  windows.onmessage=({data})=>{
    const target=new URLSearchParams(data),current=new URLSearchParams(location.search);
    if(target.get('course')!==current.get('course') ||
      (target.has('page') && (target.get('page')!==current.get('page') || current.get('mode')!=='ppt'))){
      location.assign('/?'+target);
    }
  };
}
const render = (element: ReactNode) => createRoot(container).render(
  <LocalPreviewContext.Provider value={{}}>{element}</LocalPreviewContext.Provider>
);
const params = new URLSearchParams(location.search);
if (!params.has('course') || params.has('demo')) void import('./styles.css');

async function openCourse(id: string) {
  const course = courses.find(course => course.id === id);
  if (!course) throw Error('没有找到课程：' + id);
  const mode = ('kind' in course && course.kind==='live')?'live':params.get('view') || params.get('mode') || (course.ppt?.entry ? 'ppt' : 'guide');
  const url = new URL(location.href);
  url.searchParams.set('mode', mode);
  history.replaceState(null, '', url);
  const {CompiledCoursePreview}=await import('./CompiledCoursePreview');
  render(<CompiledCoursePreview course={course} origin={shukuPublishOrigin}/>);
}

if(params.has('wiki')){
  document.title='本地创作 Wiki';
  void import('./Wiki').then(({Wiki})=>render(<Wiki id={params.get('wiki')!}/>));
} else if (params.get('demo') === 'survey-template') {
  document.title = '标准问卷控件 · 本地预览';
  import('virtual:preview-survey-template').then(({SurveyTemplateDemo}) => render(<SurveyTemplateDemo />));
} else if (params.get('demo') === 'survey') {
  document.title = '问卷与调研 · 本地效果预览';
  import('./survey-demo').then(({SurveyDemo}) => render(<SurveyDemo />));
} else if (params.has('demo')) {
  import('./demo').then(({Demo}) => render(<Demo />));
} else if (params.has('course')) {
  container.textContent = '正在加载课程…';
  openCourse(params.get('course')!).catch(async error => {
    await import('./styles.css');
    render(<main className="preview-status" role="alert">
      <h1>课程加载失败</h1><p>{String(error.message || error)}</p><p>详细信息可查看终端和浏览器控制台。</p><a href="/">返回课程列表</a>
    </main>);
  });
} else render(<Catalog />);
