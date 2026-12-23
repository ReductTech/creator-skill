import type {ReactNode} from 'react';
import {Maximize} from 'lucide-react';
import {PlayerMenu} from './PlayerMenu';
import './styles/header.css';
import './styles/controls.css';

const brandUrl = new URL('./assets/shuku-cn-black.svg', import.meta.url).href;

export interface PlayerHeaderProps {
 title:string;
 titleHref?:string;
 onTitleNavigate?:()=>void;
 versionLabel?:string;
 modeIndicator?:ReactNode;
 contextBeforeTitle?:ReactNode;
 contextAfterTitle?:ReactNode;
 controls?:ReactNode;
 primaryAction?:ReactNode;
 tone?:'default'|'editing';
 children?:ReactNode;
 fullscreenLabel?:string;
 canEdit?:boolean;
 showMenu?:boolean;
 download?:string;
 onHome:()=>void;
 onFullscreen?:()=>void;
 onEdit?:()=>void;
}

/** Shared course chrome; modes supply their own controls and menu actions. */
export function PlayerHeader({title,titleHref,onTitleNavigate,versionLabel,modeIndicator,contextBeforeTitle,contextAfterTitle,controls,primaryAction,tone='default',children,fullscreenLabel='全屏播放',canEdit=false,showMenu=true,download,onHome,onFullscreen,onEdit}:PlayerHeaderProps){
 return <div className="shuku-ppt-reader cw-streamlined shuku-player-header-host" data-tone={tone}>
  <header className="cw-topbar">
   <div className="cw-header-identity"><a href="/" className="cw-brand cw-shuku-brand" aria-label="术库首页" onClick={event=>{event.preventDefault();onHome();}}><img className="cw-brand-image" src={brandUrl} alt="术库" width={57.2} height={30} draggable={false}/></a><div className="cw-course-context">{contextBeforeTitle}{titleHref?<a className="cw-managed-title" href={titleHref} title={title} onClick={event=>{if(onTitleNavigate&&event.button===0&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){event.preventDefault();onTitleNavigate();}}}>{title}</a>:<strong className="cw-managed-title" title={title}>{title}</strong>}{versionLabel&&<span className="cw-version-label">{versionLabel}</span>}{contextAfterTitle}</div>{modeIndicator}</div>
   <div className="cw-actions">{controls}{primaryAction??(onFullscreen&&<button data-ui-action="standard" className="cw-present-button" onClick={onFullscreen}><Maximize/>{fullscreenLabel}</button>)}{showMenu&&<PlayerMenu canEdit={canEdit} onEdit={()=>onEdit?.()} download={download}>{children}</PlayerMenu>}</div>
  </header>
 </div>;
}
