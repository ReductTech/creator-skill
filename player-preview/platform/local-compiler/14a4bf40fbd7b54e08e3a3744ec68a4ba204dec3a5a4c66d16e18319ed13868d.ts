import type {ReactNode} from 'react';

export interface PlayerPage {id:string;title?:string|null;snippet?:unknown;number?:number}

/** UI contract only. The host owns authentication, APIs, storage and navigation. */
export interface PlayerProps {
 title:string;
 titleHref?:string;
 onTitleNavigate?:()=>void;
 versionLabel?:string;
 pages:PlayerPage[];
 activeId:string;
 notes?:string;
 slide:ReactNode;
 /** Status shown at viewport scale while the host cannot render a slide. */
 viewportStatus?:ReactNode;
 narration?:ReactNode;
 /** Host-owned controls shown in the top-right toolbar. */
 headerControls?:ReactNode;
 /** Optional host content beside the standard player title. */
 contextBeforeTitle?:ReactNode;
 contextAfterTitle?:ReactNode;
 /** Extra actions after the fullscreen button. */
 presentationActions?:ReactNode;
 showFullscreen?:boolean;
 showMenu?:boolean;
 subtitle?:string;
 /** Shown on the fullscreen control bar while this visit is playing from an offline snapshot. */
 fullscreenNote?:string;
 error?:string;
 download?:string;
 /** Additional items inside the player's More menu. */
 actions?:ReactNode;
 onPresenter?:()=>void;
 canEdit:boolean;
 renderThumbnail?:(page:PlayerPage,active:boolean)=>ReactNode;
 onHome:()=>void;
 onEdit:()=>void;
 onSelect:(id:string)=>void;
}
