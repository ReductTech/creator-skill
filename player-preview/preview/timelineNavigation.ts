/** Wheel delta is normalized across pixel, line and page input devices. */
export function wheelZoom(current:number,delta:number,mode:number,pageHeight:number){
 const pixels=delta*(mode===1?16:mode===2?pageHeight:1);
 return Math.max(1,Math.min(8,current*Math.exp(-Math.max(-120,Math.min(120,pixels))*.003)));
}
export function zoomScroll(fraction:number,contentWidth:number,pointerX:number,viewportWidth:number){
 return Math.max(0,Math.min(contentWidth-viewportWidth,fraction*contentWidth-pointerX));
}
