"use client";
import Link from "next/link";
import { useState, useEffect } from "react";
import { studentApi } from "@/lib/student-api";
type Question = { id: string; position: number; question_text: string; options: {key: string; text: string}[]; correct_key: string; explanation: string; topic: string; difficulty: number; media_ref: null };
type Pack = { schema_version: number; set: {id: string; version: number; title: string; subject: string; chapter: string; marking: {correct: number; wrong: number; skip: number}}; questions: Question[] };
type Upload = {set_id: string; title: string; question_count: number; version: number};
const question = (): Question => ({id: crypto.randomUUID(), position: 1, question_text: "", options: ["A","B","C","D"].map(key => ({key,text:""})), correct_key:"A", explanation:"", topic:"Practice", difficulty:1, media_ref:null});
export default function StudentUploads({profileId}: {profileId: string}) {
  const [rows,setRows] = useState<Upload[]>([]);
  const [pack,setPack] = useState<Pack | null>(null);
  const [editing,setEditing] = useState("");
  const [preview,setPreview] = useState(false);
  const [error,setError] = useState("");
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  async function load() {setRows(await studentApi<Upload[]>("uploads"));}
  useEffect(() => {
    let active=true;
    studentApi<Upload[]>("uploads").then(rows => {if(active)setRows(rows);}).catch(e => {if(active)setError(e.message);});
    return () => {active=false;};
  }, []);
  async function act(action: () => Promise<void>) { setBusy(true);setError("");setMessage("");try{await action();}catch(e){setError(e instanceof Error ? e.message : "Invalid question set.");}finally{setBusy(false);} }
  function update(q: Question, values: Partial<Question>) { if(pack) {setPack({...pack,questions:pack.questions.map(p => p.id === q.id ? {...p,...values} : p)});setPreview(false);} }
  function fresh() {setEditing("");setPreview(false);setPack({schema_version:1,set:{id:"preview",version:1,title:"",subject:"Biology",chapter:"",marking:{correct:4,wrong:-1,skip:0}},questions:[question()]});}
  return <section><h2>My Uploads</h2><p>Your question sets are private. Only your account’s study profiles can use them.</p>
    {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
    <button disabled={busy} onClick={fresh}>Create Question Set</button>
    <label>Upload Question Set — JSON<input type="file" accept="application/json,.json" disabled={busy} onChange={e => { const file=e.target.files?.[0]; if(!file)return; void act(async () => { if(file.size>25*1024*1024)throw Error("Question set exceeds 25 MB."); const value=JSON.parse(await file.text()) as Pack; await studentApi("uploads/preview","POST",value);setEditing("");setPack(value);setPreview(true); }); }}/></label>
    <p>PDF reference resources are deferred. Upload a compatible JSON MCQ pack or use the builder.</p>
    {pack && <form onSubmit={e => {e.preventDefault();void act(async () => {await studentApi("uploads/preview","POST",pack);setPreview(true);});}}>
      {(["title","subject","chapter"] as const).map(key => <label key={key}>{key}<input required maxLength={key === "subject" ? 64 : 200} value={pack.set[key]} onChange={e => {setPack({...pack,set:{...pack.set,[key]:e.target.value}});setPreview(false);}} /></label>)}
      {pack.questions.map((q,i) => <fieldset key={q.id}><legend>Question {i+1}</legend>
        <label>Question text<textarea required value={q.question_text} onChange={e => update(q,{question_text:e.target.value})}/></label>
        {q.options.map((o,j) => <label key={o.key}>{o.key}<input required value={o.text} onChange={e => update(q,{options:q.options.map((v,k) => k === j ? {...v,text:e.target.value} : v)})}/></label>)}
        <label>Correct answer<select value={q.correct_key} onChange={e => update(q,{correct_key:e.target.value})}>{["A","B","C","D"].map(k => <option key={k}>{k}</option>)}</select></label>
        <label>Explanation<textarea value={q.explanation || ""} onChange={e => update(q,{explanation:e.target.value})}/></label>
        <button type="button" disabled={pack.questions.length===1} onClick={() => {setPack({...pack,questions:pack.questions.filter((_,j) => j!==i).map((q,j) => ({...q,position:j+1}))});setPreview(false);}}>Remove Question</button>
      </fieldset>)}
      <button type="button" onClick={() => {setPack({...pack,questions:[...pack.questions,{...question(),position:pack.questions.length+1}]});setPreview(false);}}>Add Question</button>
      <button disabled={busy}>Preview</button>
      {preview && <section aria-label="Question set preview"><h3>{pack.set.title} — {pack.questions.length} questions / Private</h3>{pack.questions.map(q => <p key={q.id}>{q.question_text} — Correct: {q.correct_key} — {q.explanation}</p>)}
        <button type="button" disabled={busy} onClick={() => void act(async () => {await studentApi(editing ? "uploads/"+editing : "uploads",editing ? "PUT" : "POST",pack);setPack(null);setPreview(false);setMessage("Private question set saved.");await load();})}>Save private question set</button></section>}
    </form>}
    {rows.map(r => <article key={r.set_id}><h3>{r.title}</h3><p>{r.question_count} questions / Private / Version {r.version}</p>
      <button disabled={busy} onClick={() => void act(async () => {setPack(await studentApi<Pack>("uploads/"+r.set_id));setEditing(r.set_id);setPreview(false);})}>Edit</button>
      <button disabled={busy || !profileId} onClick={() => void act(async () => {await studentApi("profiles/"+profileId+"/library","POST",{set_id:r.set_id});setMessage("Added to Practice & Downloads. Start practice or send to Pi there.");})}>Add to Practice / Send to Pi</button>
      <Link href={"/practice/"+profileId}>Open Practice &amp; Downloads</Link>
      <button disabled={busy} onClick={() => {if(window.confirm("Archive this question set? Completed history will be retained."))void act(async () => {await studentApi("uploads/"+r.set_id,"DELETE");await load();});}}>Archive</button>
    </article>)}
  </section>;
}
