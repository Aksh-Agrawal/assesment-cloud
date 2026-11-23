// Rendered LOCAL acceptance. API fixtures exercise UI behavior; backend tests cover grants/evidence.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {BrowserEvidence} from './browser-evidence.mjs';
const require=createRequire(import.meta.url),{chromium}=require('playwright');
const origin=process.env.LEARNING_TEST_URL||'http://127.0.0.1:3104';
assert.ok(['localhost','127.0.0.1'].includes(new URL(origin).hostname));
const browser=await chromium.launch({channel:'msedge',executablePath:process.env.BROWSER_EXECUTABLE,headless:true});
const evidence=new BrowserEvidence(process.env.LEARNING_TEST_OUTPUT||'../artifacts/phase6/browser/assignments');
const clone=value=>structuredClone(value);
const profile={id:'p1',account_id:'account',name:'JEE learner',exam_context:'JEE Main',status:'active'};
const assignment={id:'a1',assignment_id:'a1',assignment_type:'file_submission',title:'Motion worksheet',instructions:'Show each step and attach your completed worksheet.',institute_name:'Academy',subject:'Physics',available:true,status:'active',due_at:null,available_from:'2026-11-01T00:00:00Z',accept_late:true,max_score:null,files:[]};
const report=[];
async function audit(page,selector){
  await page.addScriptTag({content:readFileSync(require.resolve('axe-core/axe.min.js'),'utf8')});
  const violations=await page.evaluate(async selector=>(await window.axe.run(document.querySelector(selector),{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})),selector);
  assert.deepEqual(violations,[]);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  const short=await page.locator(selector).locator('button,input:not([type=checkbox]),select,textarea,summary').evaluateAll(nodes=>nodes.filter(n=>n.getClientRects().length&&!n.disabled).filter(n=>n.getBoundingClientRect().height<48).map(n=>n.textContent||n.tagName));assert.deepEqual(short,[]);
}
try{
  for(const width of [1440,1024,390]){
    const page=await browser.newPage({viewport:{width,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
    await evidence.watch(page, `assignments-${width}`);
    let resource=null,submission=null,submitCalls=0;const submitKeys=[];
    await page.route('**/api/student/**',async route=>{
      const request=route.request(),url=new URL(request.url()),path=url.pathname.replace('/api/student/','');const send=(json,status=200)=>route.fulfill({status,json:clone(json)});
      if(path==='me')return send({id:'account',display_name:'Learner',email:'student@example.test'});
      if(path==='profiles')return send([profile]);if(path==='profiles/p1')return send(profile);
      if(path==='institutes')return send([{id:'m1',institute_name:'Academy',study_profile_id:'p1',status:'active'}]);
      if(path==='library'||path==='library/facets')return send({items:[],next_offset:null});
      if(path==='resource-collections')return send({items:[],next_offset:null});
      if(path==='resource-files')return send({id:'file-one',filename:'completed.txt',mime_type:'text/plain',byte_size:12},201);
      if(path==='resources'){
        if(request.method()==='POST'){resource={id:'r1',...request.postDataJSON(),files:[],question_count:0,collection_ids:[]};return send(resource,201);}
        return send({items:resource&&resource.status===(url.searchParams.get('status')||'active')?[resource]:[],next_offset:null});
      }
      if(path==='resources/r1'){
        if(request.method()==='PUT')resource={...resource,...request.postDataJSON(),revision:resource.revision+1};return send(resource);
      }
      if(path==='profiles/p1/work')return send({items:[{...assignment,submission_status:submission?.status||'not_started'}],next_offset:null,summary:{pending:submission?0:1,submitted:submission?1:0,overdue:0,returned:submission?.status==='returned'?1:0}});
      if(path==='profiles/p1/work/a1')return send({...assignment,submission});
      if(path==='profiles/p1/work/a1/submission'){
        const body=request.postDataJSON();submission={...(submission||{id:'s1',status:'draft',latest_number:0,revisions:[]}),revision:body.revision+1,draft:body.draft};return send(submission);
      }
      if(path==='profiles/p1/work/a1/submission/submit'){
        const body=request.postDataJSON();submitKeys.push(body.request_key);submitCalls++;
        if(submitCalls!==2){const number=submission.latest_number+1;submission={...submission,status:number>1?'resubmitted':'submitted',latest_number:number,revision:submission.revision+1,revisions:[{id:'revision-'+number,number,text:submission.draft.text,submitted_at:'2026-11-22T00:00:00Z',late:false,files:[{id:'file-one',filename:'completed.txt',mime_type:'text/plain',byte_size:12}],shared_resources:[],feedback:[]},...submission.revisions]};}
        if(submitCalls===1){evidence.expectFailure(request.url());return send({detail:'Submission response interrupted. Retry submitting.'},503);}return send(submission);
      }
      return send([]);
    });
    await page.route('**/api/admin/**',async route=>{
      const request=route.request(),path=new URL(request.url()).pathname.replace('/api/admin/','');const send=json=>route.fulfill({json:clone(json)});
      if(path==='auth/me')return send({role:'teacher'});if(path==='institutes')return send([{id:'i1',name:'Academy',role:'teacher'}]);
      if(path==='institutes/i1/work')return send({items:[{...assignment,submission_counts:{submitted:1}}],next_offset:null});
      if(path==='institutes/i1/assignment-files')return send({items:[],next_offset:null});
      if(path==='institutes/i1/assignments/a1/work')return send(assignment);
      if(path==='institutes/i1/assignments/a1/submissions')return send({items:[{profile_name:'Learner',submission_id:'s1',status:submission.status,submitted_at:'2026-11-22T00:00:00Z'}],next_offset:null});
      if(path==='institutes/i1/assignments/a1/submissions/s1')return send(submission);
      if(path.endsWith('/feedback')){const body=request.postDataJSON();assert.equal(body.score,null);submission.status=body.action;submission.revision++;submission.revisions[0].feedback.push({id:'feedback1',...body,created_at:'2026-11-22T01:00:00Z'});return send(submission);}
      if(path.endsWith('/members'))return send([{id:'m1',profile_name:'Learner',status:'active'}]);return send([]);
    });
    await page.goto(origin+'/library/p1');await page.getByRole('button',{name:'My Library',exact:true}).click();
    const resources=page.getByRole('region',{name:'Learning resources',exact:true});await resources.getByRole('button',{name:'Upload resource or write notes',exact:true}).click();
    await resources.getByLabel('Resource title',{exact:true}).fill('Revision notes');await resources.getByLabel('Study notes',{exact:true}).fill('Review motion before solving the worksheet.');
    await resources.getByRole('button',{name:'Save resource',exact:true}).click();await resources.getByText('Resource saved privately. Your files are retained.').waitFor();
    await resources.getByLabel('Resource state',{exact:true}).selectOption('archived');await resources.getByRole('button',{name:'Save resource',exact:true}).click();
    await resources.getByRole('button',{name:'Back to resources',exact:true}).click();await resources.getByLabel('Show resources',{exact:true}).selectOption('archived');await resources.getByRole('button',{name:'Open resource',exact:true}).waitFor();
    await audit(page,'section[aria-label="Learning resources"]');
    await page.goto(origin+'/institutes/p1');const work=page.getByRole('region',{name:'Assignments',exact:true});
    await work.getByRole('button',{name:'Open assignment',exact:true}).click();await work.getByLabel('Written response',{exact:true}).fill('My complete worked solution.');
    await work.getByLabel('Completed files',{exact:true}).setInputFiles({name:'completed.txt',mimeType:'text/plain',buffer:Buffer.from('completed work')});
    await work.getByRole('button',{name:'Save submission draft',exact:true}).click();await work.getByText('Draft saved. It remains private until you submit.').waitFor();
    await page.reload();await work.getByRole('button',{name:'Open assignment',exact:true}).click();assert.equal(await work.getByLabel('Written response',{exact:true}).inputValue(),'My complete worked solution.');
    await work.getByText('Review and submit work',{exact:true}).click();await work.getByRole('button',{name:'Submit completed work',exact:true}).click();await work.getByRole('alert').getByText('Submission response interrupted. Retry submitting.').waitFor();
    await work.getByRole('button',{name:'Submit completed work',exact:true}).click();await work.getByText('Work submitted. Your revision has been preserved.').waitFor();assert.equal(submitKeys[0],submitKeys[1]);assert.equal(submission.revisions.length,1);
    await audit(page,'section[aria-label="Assignments"]');
    await page.goto(origin+'/teaching');await page.getByRole('navigation',{name:'Institute workspace'}).getByRole('button',{name:'Assignments',exact:true}).click();
    const teaching=page.getByRole('region',{name:'Teacher assignments',exact:true});await teaching.getByRole('button',{name:'Open assignment management',exact:true}).click();await teaching.getByRole('button',{name:'Review submitted work',exact:true}).click();
    await teaching.getByLabel('Review decision',{exact:true}).selectOption('returned');await teaching.getByLabel('Teacher feedback',{exact:true}).fill('Explain the final step.');await teaching.getByRole('button',{name:'Save teacher feedback',exact:true}).click();await teaching.getByText('Feedback saved. Previous review notes remain in history.').waitFor();
    await audit(page,'section[aria-label="Teacher assignments"]');
    await page.goto(origin+'/institutes/p1');await work.getByRole('button',{name:'Open assignment',exact:true}).click();await work.getByText('Explain the final step.',{exact:true}).waitFor();
    await work.getByLabel('Written response',{exact:true}).fill('My corrected complete solution.');await work.getByRole('button',{name:'Save submission draft',exact:true}).click();await work.getByText('Draft saved. It remains private until you submit.').waitFor();
    await work.getByText('Review and submit work',{exact:true}).click();await work.getByRole('button',{name:'Submit completed work',exact:true}).click();await work.getByText('Work submitted. Your revision has been preserved.').waitFor();
    assert.equal(submission.revisions.length,2);assert.equal(submission.revisions[1].text,'My complete worked solution.');assert.deepEqual(errors,[]);
    evidence.assertClean(page);report.push({width,passed:true,axeViolations:0,unhandledErrors:0});await evidence.finish(page);await page.close();
  }
  console.log(JSON.stringify(report,null,2));
}finally{try{await evidence.finishAll();}finally{await browser.close();}}
