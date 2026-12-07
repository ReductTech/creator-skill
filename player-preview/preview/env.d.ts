declare module '*.css';
declare module '*?url' {const url:string;export default url;}

declare module 'virtual:preview-catalog' {
  export const shukuPublishOrigin: string;
  interface Course {
    id: string; alias?: string; assetId: string; title: string;
    description?: string; badge?: string; entry?: string;
    ppt?: {entry?: string};
    pages: {id: string; title?: string; snippet?: unknown}[];
  }
  const courses: Course[];
  export default courses;
}
declare module '@preview/course-entry' {
  export function mountCourse(wrap?: (node: import('react').ReactNode) => import('react').ReactNode): void;
}

declare module 'virtual:shuku-course' {
  import type { ComponentType } from 'react';
  import type { DeckDefinition } from '@shuku/course-runtime/react/presentation/types';
  export function loadGuide(): Promise<Record<string, ComponentType> | null>;
  export function loadPresentation(): Promise<{ deck?: DeckDefinition } | null>;
  export const guideExport: string;
  export const metadata: {
    id: string; title: string; asset_id: string; modes: string[];
    pages: {id: string; snippet?: string}[];
    pageSources?: Record<string, unknown>;
  };
}

declare module 'virtual:shuku-style' {
  import type { ComponentType } from 'react';
  import type { SceneDeckProps } from '@shuku/course-runtime/react/presentation/types';
  export function loadStylePresentation(): Promise<{SceneDeck?: ComponentType<SceneDeckProps>} | null>;
}

declare module '@preview/survey-template' {
  import type {ComponentType, ReactNode} from 'react';
  export interface PreviewQuestion {key: string; title: string; kind: string; options?: {key: string; label: string}[]; [key: string]: unknown}
  export interface PreviewDefinition {title: string; description?: string; questions: PreviewQuestion[]; [key: string]: unknown}
  export const SurveyTemplate: ComponentType<{
    definition: PreviewDefinition; answers: Record<string, unknown>;
    onChange: (answers: Record<string, unknown>) => void;
    onSubmit?: (answers: Record<string, unknown>) => void;
    renderQuestion?: (question: PreviewQuestion, value: unknown, onChange: (value: unknown) => void) => ReactNode;
    disabled?: boolean; submitting?: boolean; submitLabel?: string; footer?: ReactNode; feedback?: ReactNode;
  }>;
}
declare module '@preview/survey-example' {
  import type {ComponentType} from 'react';
  import type {PreviewDefinition} from '@preview/survey-template';
  export const surveyExampleDefinition: PreviewDefinition;
  export const SurveyExample: ComponentType<{onSubmit?: (answers: Record<string, unknown>) => void}>;
}
declare module 'virtual:preview-survey-template' {
  export const SurveyTemplateDemo: import('react').ComponentType;
}
