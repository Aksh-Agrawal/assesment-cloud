"use client";
import { dateLabel, statusLabel, type Submission } from "@/lib/learning";
import { useState } from "react";
import styles from "./learning-workspace.module.css";
export default function SubmissionEvidence({submission,fileBase}:{submission:Submission;fileBase:string}){
  const [older,setOlder]=useState<Submission["revisions"]>([]),[next,setNext]=useState(submission.next_revision_offset??null),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [preview,setPreview]=useState("");
  return <section aria-label="Submission history"><h3>Submission history</h3>{!submission.revisions.length&&<p>No work submitted yet. Drafts remain private.</p>}
    {[...submission.revisions,...older].map(revision=><article className={styles.panel} key={revision.id}><h4>Submission {revision.number}</h4><p>Submitted {dateLabel(revision.submitted_at)}{revision.late?" · Late submission":""}</p>
      {revision.text&&<p className={styles.note}>{revision.text}</p>}{revision.files.map(file=><div key={file.id}><p><a href={`${fileBase}/${file.id}`} download>{file.filename}</a> · {Math.ceil(file.byte_size/1024)} KB</p>
        {["application/pdf","image/png","image/jpeg","image/webp","text/plain"].includes(file.mime_type)&&<><button type="button" className="button secondary" onClick={()=>setPreview(preview===revision.id+file.id?"":revision.id+file.id)}>Preview submitted file</button>{preview===revision.id+file.id&&<iframe title={`Submitted file: ${file.filename}`} className={styles.frame} sandbox="" src={`${fileBase}/${file.id}?preview=true`}/>}</>}
      </div>)}
      {revision.shared_resources.map((resource,i)=><details key={i}><summary>{resource.title} · Shared resource snapshot</summary><p>{resource.description}</p><p className={styles.note}>{resource.notes}</p>{resource.questions?.map((q,i)=><p key={i}>{q.question_text}</p>)}</details>)}
      <h4>Feedback</h4>{revision.feedback.length?revision.feedback.map(feedback=><article key={feedback.id}><p>{statusLabel(feedback.action)} · {dateLabel(feedback.created_at)}</p><p className={styles.note}>{feedback.notes}</p>{feedback.score!==null&&<p>Teacher score: {feedback.score}</p>}</article>):<p>Feedback has not been added yet.</p>}
    </article>)}
    {error&&<p role="alert">{error}</p>}{next!==null&&<button className="button secondary" disabled={busy} onClick={()=>{setBusy(true);setError("");void fetch(`${fileBase.slice(0,-6)}?revision_offset=${next}`,{cache:"no-store"}).then(async response=>{const value=await response.json();if(!response.ok)throw new Error(typeof value.detail==="string"?value.detail:"Unable to load older submissions.");setOlder(old=>[...old,...value.revisions]);setNext(value.next_revision_offset);}).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>Load older submissions</button>}
  </section>;
}
