import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import ts from 'typescript';
const require=createRequire(import.meta.url), React=require('react');
const question=()=>({id:'q-one',position:1,question_text:'What is 2+2?',question_type:'mcq',options:['3','4','5','6'].map((text,i)=>({key:'ABCD'[i],text})),correct_key:'',explanation:'',subject:'',chapter:'',topic:'',difficulty:1,source_filename:'paper.csv',source_page:2,source_number:'1',warnings:['Verify the answer.'],reviewed:false,media_ids:[]});
const job=()=>({id:'job-one',profile_id:'p1',status:'needs_review',revision:1,draft:{metadata:{title:'Revision',subject:'Mathematics',chapter:'Arithmetic',exam_context:'JEE',source:'My upload',language:''},questions:[question()]},warnings:[],error_message:null,result_set_id:null,resource_id:null,assets:[]});
function harness({failUpload=false,failSave=false,token}={}) {
  const values=[],refs=[],deps=[],effects=[],calls=[],keys=[];let cursor=0,refCursor=0,effectCursor=0,uploads=0;
  let current=job();
  const hooks={...React,useState(initial){const i=cursor++;if(!(i in values))values[i]=initial;return[values[i],v=>{values[i]=typeof v==='function'?v(values[i]):v;}];},
    useRef(initial){const i=refCursor++;return refs[i]||=( {current:initial} );},
    useEffect(fn,dependencies){const i=effectCursor++,key=JSON.stringify(dependencies);if(deps[i]!==key){deps[i]=key;effects.push(fn);}}};
  globalThis.window={addEventListener(){},removeEventListener(){}};
  globalThis.fetch=async(path,options={})=>{
    calls.push({path,...options});
    if(options.method==='PUT') {
      if(failSave)return{ok:false,json:async()=>({detail:'Save failed. Try again.'})};
      const body=JSON.parse(options.body);current={...current,draft:body.draft,revision:current.revision+1};
      return{ok:true,json:async()=>structuredClone(current)};
    }
    if(path.endsWith('/publish')){const body=JSON.parse(options.body);current={...current,status:body.mode==='resource'?'resource':'published',result_set_id:body.mode==='resource'?null:'student-one'};return{ok:true,json:async()=>structuredClone(current)};}
    if(path.endsWith('/job-one'))return{ok:true,json:async()=>structuredClone(current)};
    return{ok:true,json:async()=>({items:[{id:'job-one',title:'Revision',status:'needs_review',question_count:1}],next_offset:null})};
  };
  globalThis.XMLHttpRequest=class {
    upload={};headers={};open(method,path){this.path=path;}setRequestHeader(k,v){this.headers[k]=v;}
    send(){uploads++;keys.push(this.headers['Idempotency-Key']);queueMicrotask(()=>{this.upload.onprogress?.({lengthComputable:true,loaded:50,total:100});this.status=failUpload&&uploads===1?503:201;this.responseText=JSON.stringify(this.status===503?{detail:'Upload interrupted.'}:current);this.onload();});}
    abort(){this.onabort?.();}
  };
  const source=readFileSync(new URL('../components/content-importer.tsx',import.meta.url),'utf8');
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;
  const compiled={exports:{}};
  new Function('require','module','exports',code)(id=>({react:hooks,'next/link':{__esModule:true,default:'a'},'@/lib/student-api':{studentApi:async(...args)=>calls.push(args)},'./content-importer.module.css':{__esModule:true,default:{}}})[id]||require(id),compiled,compiled.exports);
  function render(){cursor=refCursor=effectCursor=0;return compiled.exports.default({profileId:token?undefined:'p1',token});}
  function nodes(tree){if(tree==null)return[];if(Array.isArray(tree))return tree.flatMap(nodes);if(typeof tree!=='object')return[tree];return[tree,...nodes(tree.props?.children)];}
  function text(tree){return nodes(tree).filter(n=>typeof n==='string'||typeof n==='number').join(' ');}
  async function flush(){for(let i=0;i<6;i++){render();while(effects.length)effects.shift()();await new Promise(r=>setTimeout(r,0));}return render();}
  function button(tree,label){const match=nodes(tree).find(n=>n.type==='button'&&text(n)===label);assert.ok(match,`Missing button: ${label}`);return match;}
  function input(tree,label){const container=nodes(tree).find(n=>n.type==='label'&&text(n).startsWith(label));assert.ok(container,`Missing field ${label}`);return nodes(container).find(n=>['input','select','textarea'].includes(n.type));}
  async function open(){let tree=await flush();button(tree,'Open import').props.onClick();return flush();}
  return{render,flush,nodes,text,button,input,open,calls,keys};
}
test('Create or Import exposes five clear entry choices',async()=>{
  const h=harness(),tree=await h.flush();
  for(const label of ['Upload a Document','Upload Photos','Import a Spreadsheet','Create Questions Manually','Import Existing JSON Pack'])assert.ok(h.button(tree,label));
});
test('missing answers disable graded publication while draft and resource saving remain available',async()=>{
  const h=harness(),tree=await h.open();assert.equal(h.button(tree,'Publish private question set').props.disabled,true);assert.equal(h.button(tree,'Save draft').props.disabled,false);assert.equal(h.button(tree,'Save as learning resource').props.disabled,false);
});
test('candidate edits require explicit review and save the corrected answer',async()=>{
  const h=harness();let tree=await h.open();h.input(tree,'Correct answer').props.onChange({target:{value:'B'}});tree=await h.flush();
  h.input(tree,'I checked this question').props.onChange({target:{checked:true}});tree=await h.flush();assert.equal(h.button(tree,'Publish private question set').props.disabled,false);
  h.input(tree,'Question text').props.onChange({target:{value:'Corrected prompt'}});tree=await h.flush();assert.equal(h.input(tree,'I checked this question').props.checked,false);
  h.input(tree,'I checked this question').props.onChange({target:{checked:true}});tree=await h.flush();h.button(tree,'Save draft').props.onClick();await h.flush();
  const saved=JSON.parse(h.calls.find(c=>c.method==='PUT').body);assert.equal(saved.draft.questions[0].question_text,'Corrected prompt');assert.equal(saved.draft.questions[0].correct_key,'B');
});
test('duplicate and reorder retain unique stable question identities',async()=>{
  const h=harness();let tree=await h.open();h.button(tree,'Duplicate question').props.onClick();tree=await h.flush();
  const down=h.nodes(tree).find(n=>n.type==='button'&&h.text(n)==='Move down'&&!n.props.disabled);down.props.onClick();tree=await h.flush();h.button(tree,'Save draft').props.onClick();await h.flush();
  const qs=JSON.parse(h.calls.find(c=>c.method==='PUT').body).draft.questions;assert.equal(qs.length,2);assert.equal(new Set(qs.map(q=>q.id)).size,2);assert.equal(qs[1].id,'q-one');assert.deepEqual(qs.map(q=>q.position),[1,2]);
});
test('descriptive questions remain ungraded resources',async()=>{
  const h=harness();let tree=await h.open();h.input(tree,'Question type').props.onChange({target:{value:'descriptive'}});tree=await h.flush();assert.equal(h.button(tree,'Publish private question set').props.disabled,true);
  h.button(tree,'Save as learning resource').props.onClick();tree=await h.flush();assert.match(h.text(tree),/Learning resource saved/);assert.ok(!h.nodes(tree).some(n=>n.type==='button'&&h.text(n)==='Add to Practice'));
});
test('recoverable draft save failure preserves corrections',async()=>{
  const h=harness({failSave:true});let tree=await h.open();h.input(tree,'Question text').props.onChange({target:{value:'Keep my correction'}});tree=await h.flush();h.button(tree,'Save draft').props.onClick();tree=await h.flush();assert.match(h.text(tree),/Save failed/);assert.equal(h.input(tree,'Question text').props.value,'Keep my correction');assert.match(h.text(tree),/Unsaved changes/);
});
test('interrupted file upload retries use the same idempotency key',async()=>{
  const h=harness({failUpload:true});let tree=await h.flush();h.button(tree,'Upload a Document').props.onClick();tree=await h.flush();h.input(tree,'Choose your file').props.onChange({target:{files:[new File(['test'],'paper.pdf',{type:'application/pdf'})]}});tree=await h.flush();h.button(tree,'Upload and extract').props.onClick();tree=await h.flush();assert.match(h.text(tree),/Upload interrupted/);h.button(tree,'Upload and extract').props.onClick();await h.flush();assert.ok(h.keys[0]);assert.equal(h.keys[0],h.keys[1]);
});
test('manual creation opens the shared durable review editor',async()=>{
  const h=harness();let tree=await h.flush();h.button(tree,'Create Questions Manually').props.onClick();tree=await h.flush();h.button(tree,'Open question builder').props.onClick();tree=await h.flush();assert.ok(h.input(tree,'Question text'));assert.ok(h.button(tree,'Save draft'));
});

test('QR refresh resumes only imports available through its scoped endpoint',async()=>{
  const h=harness({token:'test-qr'});let tree=await h.flush();
  assert.ok(h.calls.some(c=>c.path==='/api/mobile-upload/test-qr/imports'));
  assert.match(h.text(tree),/Imports from this QR link/);
  tree=await h.open();assert.ok(h.input(tree,'Question text'));
  h.button(tree,'Back to import choices').props.onClick();await h.flush();
  assert.equal(h.calls.filter(c=>c.path==='/api/mobile-upload/test-qr/imports').length,2);
  assert.ok(!h.calls.some(c=>c.path?.startsWith('/api/student/')));
});
