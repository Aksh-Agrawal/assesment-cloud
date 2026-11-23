"use client";
import { useEffect, useRef, useState } from "react";
import { studentApi, type StudyProfile } from "@/lib/student-api";
import { contract, uploadFile, type Asset, type Page, type Resource, type ResourceType } from "@/lib/learning";
import ContentImporter from "./content-importer";
import styles from "./learning-workspace.module.css";
type Collection={id:string;name:string};
const blank=():Resource=>({id:"",job_id:null,title:"",description:"",notes:"",resource_type:"document",status:"active",revision:1,metadata:{},question_count:0,created_at:"",files:[],profile_ids:[],collection_ids:[]});
export default function LibraryResources({profileId}:{profileId:string}) {
  const [rows,setRows]=useState<Resource[]>([]),[next,setNext]=useState<number|null>(null),[offset,setOffset]=useState(0);
  const [profiles,setProfiles]=useState<StudyProfile[]>([]),[collections,setCollections]=useState<Collection[]>([]);
  const [filters,setFilters]=useState({search:"",subject:"",resource_type:"",status:"active",collection_id:"",scope:"profile"});
  const [opened,setOpened]=useState<Resource|null>(null),[files,setFiles]=useState<File[]>([]),[preview,setPreview]=useState("");
  const [error,setError]=useState(""),[message,setMessage]=useState(""),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[refresh,setRefresh]=useState(0);
  const [progress,setProgress]=useState<number|null>(null),[importJob,setImportJob]=useState("");
  const [importProfile,setImportProfile]=useState(profileId);
  const keys=useRef<Record<string,string>>({});
  const [dirty,setDirty]=useState(false);
  useEffect(()=>{const warn=(event:BeforeUnloadEvent)=>{if(dirty)event.preventDefault();};window.addEventListener("beforeunload",warn);return()=>window.removeEventListener("beforeunload",warn);},[dirty]);
  useEffect(()=>{
    let active=true;const query=new URLSearchParams({...filters,offset:String(offset)});query.delete("scope");
    for(const [key,value] of [...query.entries()])if(!value)query.delete(key);
    if(filters.scope==="profile")query.set("profile_id",profileId);
    Promise.all([studentApi<Page<Resource>>(`resources?${query}`),studentApi<StudyProfile[]>("profiles"),studentApi<Page<Collection>>("resource-collections")])
      .then(([page,p,c])=>{if(active){setRows(page.items);setNext(page.next_offset);setProfiles(p);setCollections(c.items);}})
      .catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};
  },[profileId,filters,offset,refresh]);
  function reload(){setLoading(true);setRefresh(v=>v+1);}
  async function action(fn:()=>Promise<void>){setBusy(true);setError("");setMessage("");try{await fn();}catch(e){setError(e instanceof Error?e.message:"Please retry.");}finally{setBusy(false);setProgress(null);}}
  function patch(values:Partial<Resource>){setOpened(old=>old&&({...old,...values}));setDirty(true);}
  function filter(key:string,value:string){setLoading(true);setOffset(0);setFilters(old=>({...old,[key]:value}));}
  async function save(){
    if(!opened)return;const assets:Asset[]=[...(opened.files||[])];
    for(const file of files){const identity=`${file.name}:${file.size}:${file.lastModified}`;keys.current[identity]||=crypto.randomUUID();
      const asset=await uploadFile("/api/student/resource-files",file,keys.current[identity],setProgress);if(!assets.some(a=>a.id===asset.id))assets.push(asset);}
    const body={request_key:keys.current.create||=(crypto.randomUUID()),title:opened.title,description:opened.description,notes:opened.notes||"",resource_type:opened.resource_type,
      metadata:opened.metadata,profile_ids:opened.profile_ids||[],asset_ids:assets.map(a=>a.id),status:opened.status,revision:opened.revision};
    setOpened(await studentApi<Resource>(opened.id?`resources/${opened.id}`:"resources",opened.id?"PUT":"POST",body));
    setFiles([]);setDirty(false);setMessage("Resource saved privately. Your files are retained.");reload();
  }
  return <section className={styles.root} aria-label="Learning resources"><h2>My Resources</h2><p>Private, ungraded notes, worksheets and reference files.</p>
    {error&&<div role="alert" className={styles.panel}><p>{error}</p><button className="button secondary" disabled={busy} onClick={()=>{setError("");reload();}}>Retry resources</button></div>}{message&&<p role="status">{message}</p>}
    {importJob?<><button className="button secondary" onClick={()=>setImportJob("")}>Back to resources</button><ContentImporter profileId={importProfile} initialJobId={importJob}/></>:opened?<>
      <button className="button secondary" disabled={busy} onClick={()=>{if(!dirty||window.confirm("Leave without saving these resource changes?")){setOpened(null);setFiles([]);setPreview("");setDirty(false);}}}>Back to resources</button>
      <form className={styles.panel} onSubmit={e=>{e.preventDefault();void action(save);}}><fieldset disabled={busy}><legend>{opened.id?"Resource details":"Add a resource"}</legend>
        <label>Resource title<input required maxLength={200} value={opened.title} onChange={e=>patch({title:e.target.value})}/></label>
        <label>Description<textarea maxLength={4000} value={opened.description} onChange={e=>patch({description:e.target.value})}/></label>
        <div className={styles.grid}><label>Resource type<select value={opened.resource_type} onChange={e=>patch({resource_type:e.target.value as ResourceType})}>{Object.entries(contract.resource_types).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
          <label>Resource state<select aria-label="Resource state" value={opened.status} onChange={e=>patch({status:e.target.value as "active"|"archived"})}><option value="active">Active</option><option value="archived">Archived</option></select></label></div>
        <details><summary>Organize this resource</summary><div className={styles.grid}>{["exam","subject","chapter","topic","language","tags"].map(field=><label key={field}>{field[0].toUpperCase()+field.slice(1)}<input maxLength={255} value={opened.metadata[field]||""} onChange={e=>patch({metadata:{...opened.metadata,[field]:e.target.value}})}/></label>)}</div>
          <fieldset><legend>Study profiles</legend>{profiles.filter(p=>p.status==="active").map(p=><label className={styles.check} key={p.id}><input type="checkbox" checked={opened.profile_ids?.includes(p.id)||false} onChange={e=>patch({profile_ids:e.target.checked?[...(opened.profile_ids||[]),p.id]:(opened.profile_ids||[]).filter(id=>id!==p.id)})}/>{p.name}</label>)}<p>Organizing under several profiles reuses the same files.</p></fieldset></details>
        <label>Study notes<textarea maxLength={100000} value={opened.notes||""} onChange={e=>patch({notes:e.target.value})}/></label>
        <div className={styles.drop} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();setFiles(Array.from(e.dataTransfer.files));setDirty(true);}}><label>Add files<input type="file" multiple accept=".pdf,.docx,.png,.jpg,.jpeg,.webp,.txt,.md,.csv,.xlsx,.json" onChange={e=>{setFiles(Array.from(e.target.files||[]));setDirty(true);}}/></label><p>Choose or drop up to 20 files, 20 MB combined.</p>{files.map((f,i)=><p key={i}>{f.name}</p>)}</div><button className="button" disabled={busy}>Save resource</button>
      </fieldset></form>{progress!==null&&<p role="status">Uploading <progress aria-label="File upload progress" max={100} value={progress}/>{progress}%</p>}
      {opened.files?.map(asset=><article className={styles.panel} key={asset.id}><h3>{asset.filename}</h3><p>{Math.ceil(asset.byte_size/1024)} KB</p><a href={`/api/student/resources/${opened.id}/files/${asset.id}`} download>Download file</a>
        {["application/pdf","image/png","image/jpeg","image/webp","text/plain"].includes(asset.mime_type)&&<><button className="button secondary" onClick={()=>setPreview(preview===asset.id?"":asset.id)}>Preview file</button>{preview===asset.id&&<iframe className={styles.frame} title={`Preview ${asset.filename}`} sandbox="" src={`/api/student/resources/${opened.id}/files/${asset.id}?preview=true`}/>}</>}</article>)}
      {opened.id&&<section className={styles.panel}><h3>Collections</h3>{collections.map(c=><label key={c.id} className={styles.check}><input type="checkbox" disabled={busy||dirty} checked={opened.collection_ids?.includes(c.id)||false} onChange={e=>{const checked=e.target.checked;void action(async()=>{await studentApi(`resource-collections/${c.id}/items/${opened.id}`,checked?"PUT":"DELETE");setOpened(await studentApi<Resource>(`resources/${opened.id}`));reload();});}}/>{c.name}</label>)}</section>}
      {opened.id&&opened.question_count>0&&opened.status==="active"&&<section className={styles.panel}><h3>Questions for Practice</h3><p>Review an editable question draft. The original resource stays available.</p><button className="button" disabled={busy||dirty} onClick={()=>void action(async()=>{const response=await fetch(`/api/student/resources/${opened.id}/convert`,{method:"POST",headers:{"Idempotency-Key":keys.current.convert||=(crypto.randomUUID())}});const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:"Unable to prepare questions.");setImportProfile(data.profile_id);setImportJob(data.id);})}>Review questions for Practice</button></section>}
    </>:<>
      <button className="button" disabled={busy} onClick={()=>{setOpened({...blank(),profile_ids:[profileId]});setFiles([]);setPreview("");keys.current={};}}>Upload resource or write notes</button>
      <form className={styles.panel} onSubmit={e=>{e.preventDefault();filter("search",String(new FormData(e.currentTarget).get("search")||""));}}><div className={styles.grid}>
        <label>Search resources<input name="search" defaultValue={filters.search} maxLength={200}/></label><label>Subject filter<input value={filters.subject} onChange={e=>filter("subject",e.target.value)}/></label>
        <label>Resource type filter<select value={filters.resource_type} onChange={e=>filter("resource_type",e.target.value)}><option value="">All resource types</option>{Object.entries(contract.resource_types).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
        <label>Show resources<select aria-label="Show resources" value={filters.status} onChange={e=>filter("status",e.target.value)}><option value="active">Active</option><option value="archived">Archived</option></select></label>
        <label>Resource profiles<select value={filters.scope} onChange={e=>filter("scope",e.target.value)}><option value="profile">Current profile</option><option value="all">All my resources</option></select></label>
        <label>Collection filter<select value={filters.collection_id} onChange={e=>filter("collection_id",e.target.value)}><option value="">All collections</option>{collections.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label></div><button className="button secondary">Search resources</button></form>
      <details className={styles.panel}><summary>Create a collection</summary><form onSubmit={e=>{e.preventDefault();const name=String(new FormData(e.currentTarget).get("name")||"");void action(async()=>{await studentApi("resource-collections","POST",{name});setMessage("Collection created.");reload();});}}><label>Collection name<input name="name" required maxLength={100}/></label><button className="button secondary" disabled={busy}>Create collection</button></form></details>
      {loading?<div className={styles.loading} role="status">Loading your resources.</div>:rows.length?<div className={styles.grid}>{rows.map(row=><article className={styles.panel} key={row.id}><span className={styles.badge}>Learning resource</span><h3>{row.title}</h3><p>{contract.resource_types[row.resource_type]} · {row.metadata.subject||"Unclassified"}</p><p>{row.description}</p><p>{row.status==="archived"?"Archived":"Private"}</p><button className="button" disabled={busy} onClick={()=>void action(async()=>{setOpened(await studentApi<Resource>(`resources/${row.id}`));setFiles([]);setPreview("");keys.current={};})}>Open resource</button></article>)}</div>:!error&&<p>No resources match these filters. Upload notes or a worksheet to start.</p>}
      <nav className={styles.actions} aria-label="Resource pages"><button className="button secondary" disabled={loading||offset===0} onClick={()=>{setLoading(true);setOffset(Math.max(0,offset-20));}}>Previous resources</button><button className="button secondary" disabled={loading||next===null} onClick={()=>{setLoading(true);setOffset(next!);}}>Next resources</button></nav>
    </>}
  </section>;
}
