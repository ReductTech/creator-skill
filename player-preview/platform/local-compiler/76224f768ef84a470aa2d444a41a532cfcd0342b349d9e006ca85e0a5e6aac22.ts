import {requestCourse} from './courseRequests.ts';

export type PresentationValue = null | boolean | number | string | PresentationValue[] | {[key:string]:PresentationValue};
export type PresentationReceipt = {submission_id:string;submitted_at:string};

/** Write one current value for this visit, without contacting the server. */
export function savePresentationData(interactionId:string,value:PresentationValue){
 return requestCourse<{ok:true}>({action:'presentation.save',interactionId,value});
}

/** Finalize this visit at the time chosen by the presentation author. */
export function submitPresentationData(){
 return requestCourse<PresentationReceipt>({action:'presentation.submit'});
}
