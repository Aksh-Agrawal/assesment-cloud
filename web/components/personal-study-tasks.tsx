"use client";
import { useEffect, useState } from "react";
import { studentApi, type Selection } from "@/lib/student-api";
import { contract, dateLabel, statusLabel, type Page, type Resource, type Task } from "@/lib/learning";
import styles from "./learning-workspace.module.css";
type EditTask=Omit<Task,"id"|"completed_at">&{id?:string};
export default function PersonalStudyTasks({profileId}:{profileId:string}){
  const [rows,setRows]=useState<Task[]>([]),[resources,setResources]=useState<Resource[]>([]),[selections,setSelections]=useState<Selection[]>([]);
  const [opened,setOpened]=useState<EditTask|null>(null),[offset,setOffset]=useState(0),[next,setNext]=useState<number|null>(null),[status,setStatus]=useState("");
  const [refresh,setRefresh]=useState(0),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(""),[message,setMessage]=useState("");
  useEffect(()=>{let active=true;Promise.all([studentApi<Page<Task>>(`study-tasks?profile_id=${profileId}&offset=${offset}${status?`&status=${status}`:""}`),studentApi<Page<Resource>>(`resources?profile_id=${profileId}&limit=50`),studentApi<Selection[]>(`profiles/${profileId}/library`)])
    .then(([page,r,s])=>{if(active){setRows(page.items);setNext(page.next_offset);setResources(r.items);setSelections(s);}}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[profileId,offset,status,refresh]);
  function patch(value:Partial<EditTask>){setOpened(old=>old&&({...old,...value}));}
  async function save(){if(!opened)return;setBusy(true);setError("");try{const {id,title,description,study_profile_id,resource_id,set_id,due_at,priority,status,revision}=opened;await studentApi(id?`study-tasks/${id}`:"study-tasks",id?"PUT":"POST",{title,description,study_profile_id,resource_id,set_id,due_at,priority,status,revision});setOpened(null);setMessage("Study task saved.");setLoading(true);setRefresh(v=>v+1);}catch(e){setError(e instanceof Error?e.message:"Please retry.");}finally{setBusy(false);}}
  return <section className={styles.root} aria-label="My study tasks"><h2>My Tasks</h2><p>Personal plans for this study profile. Teachers do not see these tasks.</p>
    {error&&<div role="alert"><p>{error}</p><button className="button secondary" onClick={()=>{setError("");setLoading(true);setRefresh(v=>v+1);}}>Retry tasks</button></div>}{message&&<p role="status">{message}</p>}
    {opened?<form className={styles.panel} onSubmit={e=>{e.preventDefault();void save();}}><fieldset disabled={busy}><legend>Study task</legend><label>Task title<input required maxLength={200} value={opened.title} onChange={e=>patch({title:e.target.value})}/></label>
      <label>Task description<textarea maxLength={4000} value={opened.description} onChange={e=>patch({description:e.target.value})}/></label><div className={styles.grid}>
      <label>Task status<select value={opened.status} onChange={e=>patch({status:e.target.value})}>{Object.entries(contract.task_states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <label>Priority<select value={opened.priority} onChange={e=>patch({priority:e.target.value})}>{["low","normal","high"].map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Due date<input type="datetime-local" value={opened.due_at?new Date(new Date(opened.due_at).getTime()-new Date(opened.due_at).getTimezoneOffset()*60000).toISOString().slice(0,16):""} onChange={e=>patch({due_at:e.target.value?new Date(e.target.value).toISOString():null})}/></label>
      <label>Related resource<select value={opened.resource_id||""} onChange={e=>patch({resource_id:e.target.value||null})}><option value="">No resource</option>{resources.map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select></label>
      <label>Related practice set<select value={opened.set_id||""} onChange={e=>patch({set_id:e.target.value||null})}><option value="">No practice set</option>{selections.filter(s=>s.pack).map(s=><option key={s.id} value={s.set_id}>{s.pack!.title}</option>)}</select></label></div>
      <div className={styles.actions}><button className="button">Save study task</button><button type="button" className="button secondary" onClick={()=>setOpened(null)}>Cancel task editing</button></div></fieldset></form>:<>
      <button className="button" onClick={()=>setOpened({title:"",description:"",study_profile_id:profileId,resource_id:null,set_id:null,due_at:null,priority:"normal",status:"not_started",revision:1})}>Create personal task</button>
      <label>Filter tasks<select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0);setLoading(true);}}><option value="">All task statuses</option>{Object.entries(contract.task_states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      {loading?<div className={styles.loading} role="status">Loading tasks.</div>:rows.length?rows.map(task=><article key={task.id} className={styles.panel}><span className={styles.badge}>Personal</span><h3>{task.title}</h3><p>{statusLabel(task.status)} · {task.priority} priority</p><p>{dateLabel(task.due_at)}</p>{task.completed_at&&<p>Completed {dateLabel(task.completed_at)}</p>}<p>{task.description}</p><button className="button" onClick={()=>{const {completed_at:_,...editable}=task;void _;setOpened(editable);}}>Update task</button></article>):!error&&<p>No tasks yet. Create a small next step for your studies.</p>}
      <nav className={styles.actions} aria-label="Task pages"><button className="button secondary" disabled={loading||offset===0} onClick={()=>{setLoading(true);setOffset(Math.max(0,offset-20));}}>Previous tasks</button><button className="button secondary" disabled={loading||next===null} onClick={()=>{setLoading(true);setOffset(next!);}}>Next tasks</button></nav>
    </>}
  </section>;
}
