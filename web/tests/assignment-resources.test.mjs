import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
import {test} from 'node:test';
import ts from 'typescript';
const require=createRequire(import.meta.url),React=require('react');
function compile(file,imports={}){const source=readFileSync(new URL(file,import.meta.url),'utf8');const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;const output={exports:{}};new Function('require','module','exports',code)(id=>imports[id]||require(id),output,output.exports);return output.exports;}
const learning=compile('../lib/learning.ts');
function harness(file,props,server){
  const state=[],deps=[],jobs=[],calls=[];let cursor=0,effectCursor=0;
  const hooks={...React,useState(initial){const i=cursor++;if(!(i in state))state[i]=typeof initial==='function'?initial():initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;return state[i]||=( {current:initial} );},useEffect(fn,values){const i=effectCursor++,key=JSON.stringify(values);if(deps[i]!==key){deps[i]=key;jobs.push(fn);}}};
  const api=async(path,method='GET',body)=>{calls.push({path,method,body});return structuredClone(await server(path,method,body));};
  globalThis.window={addEventListener(){},removeEventListener(){},confirm(){return true;}};
  const Component=compile(file,{react:hooks,'next/link':{__esModule:true,default:'a'},'@/lib/student-api':{studentApi:api},'@/lib/api':{api},'@/lib/learning':learning,
    './learning-workspace.module.css':{},'./content-importer':{__esModule:true,default:'content-importer'},'./submission-evidence':{__esModule:true,default:'submission-evidence'},'./personal-study-tasks':{__esModule:true,default:'personal-study-tasks'}}).default;
  function render(){cursor=effectCursor=0;return Component(props);}
  function nodes(tree){if(tree==null||typeof tree==='boolean')return[];if(Array.isArray(tree))return tree.flatMap(nodes);if(typeof tree!=='object')return[tree];return[tree,...nodes(tree.props?.children)];}
  function text(tree){return nodes(tree).filter(n=>typeof n==='string'||typeof n==='number').join(' ').replace(/\s+/g,' ');}
  function button(tree,label){const found=nodes(tree).find(n=>n.type==='button'&&text(n)===label);assert.ok(found,`Missing ${label}`);return found;}
  function field(tree,label){const group=nodes(tree).find(n=>n.type==='label'&&text(n).startsWith(label));assert.ok(group,`Missing field ${label}`);return nodes(group).find(n=>['input','textarea','select'].includes(n.type));}
  async function flush(){for(let i=0;i<6;i++){render();while(jobs.length)jobs.shift()();await new Promise(r=>setTimeout(r,0));}return render();}
  return{render,nodes,text,button,field,flush,calls};
}
const resource={id:'r1',title:'Physics notes',description:'Motion',resource_type:'notes',status:'active',revision:1,metadata:{subject:'Physics'},notes:'My notes',files:[],profile_ids:['p1','p2'],collection_ids:[],question_count:0};
const assignment={id:'a1',assignment_id:'a1',title:'Worksheet',institute_name:'Academy',instructions:'Show your steps',subject:'Physics',assignment_type:'file_submission',available:true,due_at:null,accept_late:true,max_score:null,status:'active',files:[],submission:null};
function studentServer(kind='file_submission'){return async(path,method)=>{if(path.startsWith('resources?'))return{items:[resource],next_offset:null};if(path.includes('/work?'))return{items:[{...assignment,assignment_type:kind}],next_offset:null,summary:{pending:1,submitted:0,overdue:0,returned:0}};if(path==='profiles/p1/work/a1')return{...assignment,assignment_type:kind,set_id:'cell',version:1};throw new Error('Unexpected '+method+' '+path);};}

test('resources create private notes and organize one record under multiple profiles',async()=>{
  let saved;
  const h=harness('../components/library-resources.tsx',{profileId:'p1'},async(path,method,body)=>{
    if(path.startsWith('resources?'))return{items:[],next_offset:null};if(path==='profiles')return[{id:'p1',name:'JEE',status:'active'},{id:'p2',name:'IAT',status:'active'}];if(path==='resource-collections')return{items:[],next_offset:null};
    if(path==='resources'&&method==='POST'){saved=body;return{...resource,...body};}throw new Error(path);
  });
  let tree=await h.flush();h.button(tree,'Upload resource or write notes').props.onClick();tree=await h.flush();
  h.field(tree,'Resource title').props.onChange({target:{value:'My notes'}});tree=await h.flush();h.field(tree,'Study notes').props.onChange({target:{value:'Revision content'}});tree=await h.flush();
  h.field(tree,'IAT').props.onChange({target:{checked:true}});tree=await h.flush();h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});tree=await h.flush();
  assert.equal(saved.title,'My notes');assert.deepEqual(saved.profile_ids,['p1','p2']);assert.deepEqual(saved.asset_ids,[]);assert.match(h.text(tree),/saved privately/);
});

test('resource metadata editing archives a resource without deleting its files',async()=>{
  let saved;
  const h=harness('../components/library-resources.tsx',{profileId:'p1'},async(path,method,body)=>{
    if(path.startsWith('resources?'))return{items:[resource],next_offset:null};if(path==='profiles')return[{id:'p1',name:'JEE',status:'active'}];if(path==='resource-collections')return{items:[],next_offset:null};if(path==='resources/r1'&&method==='GET')return resource;
    if(path==='resources/r1'&&method==='PUT'){saved=body;return{...resource,...body,revision:2};}throw new Error(path);
  });let tree=await h.flush();h.button(tree,'Open resource').props.onClick();tree=await h.flush();h.field(tree,'Resource state').props.onChange({target:{value:'archived'}});tree=await h.flush();h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});await h.flush();assert.equal(saved.status,'archived');assert.equal(saved.revision,1);assert.ok(!h.calls.some(c=>c.method==='DELETE'));
});

test('online institute assessments still target the assignment-aware assessment runner',async()=>{
  const h=harness('../components/student-assignments.tsx',{profileId:'p1'},studentServer('online_assessment'));let tree=await h.flush();h.button(tree,'Open assignment').props.onClick();tree=await h.flush();
  const link=h.nodes(tree).find(n=>n.type==='a'&&h.text(n)==='Open assigned assessment');assert.equal(link.props.href,'/web-practice/setup/p1/cell/a1');assert.ok(!h.nodes(tree).some(n=>n.type==='button'&&h.text(n)==='Submit completed work'));
});

test('failed submission draft saving preserves written response and offers retry',async()=>{
  let fail=true;const original=studentServer('written_response');
  const h=harness('../components/student-assignments.tsx',{profileId:'p1'},async(path,method,body)=>{
    if(method==='PUT'){if(fail)throw new Error('Save failed. Retry.');return{id:'s1',status:'draft',revision:2,latest_number:0,draft:body.draft,revisions:[]};}return original(path,method,body);
  });let tree=await h.flush();h.button(tree,'Open assignment').props.onClick();tree=await h.flush();h.field(tree,'Written response').props.onChange({target:{value:'Keep this answer'}});tree=await h.flush();h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});tree=await h.flush();assert.match(h.text(tree),/Save failed/);assert.equal(h.field(tree,'Written response').props.value,'Keep this answer');
  fail=false;h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});tree=await h.flush();assert.match(h.text(tree),/Draft saved/);
});

test('submission retries reuse the request identity and never create a practice attempt',async()=>{
  let attempts=0;const original=studentServer('written_response');const keys=[];
  const h=harness('../components/student-assignments.tsx',{profileId:'p1'},async(path,method,body)=>{
    if(path.endsWith('/submission'))return{id:'s1',status:'draft',revision:2,latest_number:0,draft:body.draft,revisions:[]};
    if(path.endsWith('/submit')){keys.push(body.request_key);if(++attempts===1)throw new Error('Lost response. Retry.');return{id:'s1',status:'submitted',revision:3,latest_number:1,revisions:[]};}
    return original(path,method,body);
  });let tree=await h.flush();h.button(tree,'Open assignment').props.onClick();tree=await h.flush();h.field(tree,'Written response').props.onChange({target:{value:'My work'}});tree=await h.flush();h.button(tree,'Submit completed work').props.onClick();tree=await h.flush();h.button(tree,'Submit completed work').props.onClick();tree=await h.flush();assert.ok(keys[0]);assert.equal(keys[0],keys[1]);assert.ok(!h.calls.some(c=>c.path.includes('/practice')));assert.match(h.text(tree),/Work submitted/);
});

test('teacher review omits scoring controls without a configured maximum',async()=>{
  const sub={id:'s1',status:'submitted',revision:3,latest_number:1,revisions:[{id:'rev1',number:1,files:[],feedback:[],text:'Solution',resource_snapshots:[],submitted_at:'2026-11-22T00:00:00Z'}]};let feedback;
  const h=harness('../components/teacher-assignment-manager.tsx',{instituteId:'i1',members:[],groups:[],packs:[],onChange(){},onResults(){}},async(path,method,body)=>{
    if(path.startsWith('institutes/i1/work?'))return{items:[{...assignment,submission_counts:{submitted:1}}],next_offset:null};if(path.includes('/assignment-files?'))return{items:[],next_offset:null};if(path.endsWith('/work'))return assignment;
    if(path.includes('/submissions?'))return{items:[{profile_name:'Learner',submission_id:'s1',status:'submitted'}],next_offset:null};if(path.endsWith('/submissions/s1'))return sub;
    if(path.endsWith('/feedback')){feedback=body;return{...sub,status:'returned'};}throw new Error(path);
  });let tree=await h.flush();h.button(tree,'Open assignment management').props.onClick();tree=await h.flush();h.button(tree,'Review submitted work').props.onClick();tree=await h.flush();assert.ok(!h.nodes(tree).some(n=>n.type==='input'&&n.props.type==='number'));
  h.field(tree,'Review decision').props.onChange({target:{value:'returned'}});tree=await h.flush();h.field(tree,'Teacher feedback').props.onChange({target:{value:'Explain your steps'}});tree=await h.flush();h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});await h.flush();assert.equal(feedback.action,'returned');assert.equal(feedback.score,null);assert.equal(feedback.revision_id,'rev1');
});

test('personal tasks save explicit completion state without creating institute work',async()=>{
  let body;const h=harness('../components/personal-study-tasks.tsx',{profileId:'p1'},async(path,method,input)=>{
    if(path.startsWith('study-tasks?'))return{items:[],next_offset:null};if(path.startsWith('resources?'))return{items:[],next_offset:null};if(path==='profiles/p1/library')return[];if(path==='study-tasks'){body=input;return{id:'t1',...input};}throw new Error(path);
  });let tree=await h.flush();h.button(tree,'Create personal task').props.onClick();tree=await h.flush();h.field(tree,'Task title').props.onChange({target:{value:'Revise notes'}});tree=await h.flush();h.field(tree,'Task status').props.onChange({target:{value:'completed'}});tree=await h.flush();h.nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});await h.flush();assert.equal(body.status,'completed');assert.equal(body.study_profile_id,'p1');assert.ok(!h.calls.some(c=>c.path.includes('institutes')));
});

test('submitted file previews load only on demand through the authorized submission route',async()=>{
  const h=harness('../components/submission-evidence.tsx',{submission:{id:'s1',status:'submitted',revision:1,latest_number:1,revisions:[{id:'v1',number:1,text:'Response',submitted_at:'2026-11-22T00:00:00Z',late:false,files:[{id:'f1',filename:'answer.pdf',mime_type:'application/pdf',byte_size:20}],shared_resources:[],feedback:[]}]},fileBase:'/api/student/submissions/s1/files'},async()=>{throw new Error('No request before preview');});
  let tree=await h.flush();assert.ok(!h.nodes(tree).some(n=>n.type==='iframe'));h.button(tree,'Preview submitted file').props.onClick();tree=await h.flush();const frame=h.nodes(tree).find(n=>n.type==='iframe');assert.equal(frame.props.src,'/api/student/submissions/s1/files/f1?preview=true');assert.equal(frame.props.sandbox,'');
});
