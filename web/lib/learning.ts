import contract from "../../schemas/learning-content.json";
export { contract };
export type AssignmentType = keyof typeof contract.assignment_types;
export type ResourceType = keyof typeof contract.resource_types;
export type Asset = {id:string;filename:string;mime_type:string;byte_size:number;created_at?:string};
export type Resource = {id:string;job_id:string|null;title:string;description:string;resource_type:ResourceType;status:"active"|"archived";revision:number;metadata:Record<string,string>;question_count:number;created_at:string;files?:Asset[];notes?:string;profile_ids?:string[];collection_ids?:string[]};
export type Feedback = {id:string;action:string;notes:string;score:number|null;created_at:string};
export type Submission = {id:string;status:string;revision:number;latest_number:number;next_revision_offset?:number|null;draft?:{text:string;asset_ids:string[];resource_ids:string[]};revisions:{id:string;number:number;submitted_at:string;late:boolean;text:string;files:Asset[];shared_resources:{title:string;description:string;notes:string;questions?:{question_text:string}[]}[];feedback:Feedback[]}[]};
export type Assignment = {id:string;assignment_id:string;assignment_type:AssignmentType;title:string;instructions:string;subject:string;status:string;institute_name:string;available_from:string;due_at:string|null;accept_late:boolean;max_score:number|null;available?:boolean;submission_status?:string;overdue?:boolean;files?:Asset[];submission?:Submission|null;set_id?:string;version?:number};
export type Task = {id:string;title:string;description:string;study_profile_id:string|null;resource_id:string|null;set_id:string|null;due_at:string|null;priority:string;status:string;revision:number;completed_at:string|null};
export type Page<T> = {items:T[];next_offset:number|null};
export const dateLabel = (value?:string|null) => value ? new Date(value).toLocaleString() : "No due date";
export const statusLabel = (status:string) => contract.submission_states[status as keyof typeof contract.submission_states] || contract.task_states[status as keyof typeof contract.task_states] || status.replaceAll("_"," ");
export function uploadFile(path:string,file:File,key:string,progress:(value:number)=>void):Promise<Asset> {
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();xhr.open("POST",path);xhr.timeout=90000;xhr.setRequestHeader("Idempotency-Key",key);
    xhr.upload.onprogress=e=>{if(e.lengthComputable)progress(Math.round(e.loaded/e.total*100));};
    xhr.onload=()=>{try{const value=JSON.parse(xhr.responseText);if(xhr.status>=400)throw new Error(typeof value.detail==="string"?value.detail:value.detail?.message||"Upload failed. Retry the same files.");resolve(value);}catch(e){reject(e);}};
    xhr.onerror=xhr.ontimeout=()=>reject(new Error("Upload interrupted. Your saved files are safe. Retry the same files."));
    const data=new FormData();data.append("file",file);xhr.send(data);
  });
}
