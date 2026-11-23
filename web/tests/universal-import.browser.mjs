// LOCAL rendered UI acceptance with fixture API responses; backend tests verify persistence.
import assert from 'node:assert/strict';
import { readFileSync, mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { BrowserEvidence } from './browser-evidence.mjs';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const origin = process.env.IMPORT_TEST_URL || 'http://127.0.0.1:3103';
assert.ok(['localhost', '127.0.0.1'].includes(new URL(origin).hostname));
const output = resolve(process.env.IMPORT_TEST_OUTPUT || '../artifacts/phase6/browser/import'); mkdirSync(output, { recursive: true });
const evidence = new BrowserEvidence(output);
const browser = await chromium.launch({ channel: 'msedge', executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
const clone = value => JSON.parse(JSON.stringify(value));
const question = { id: 'q-one', position: 1, question_text: 'What is 2 + 2?', question_type: 'mcq', options: ['3', '4', '5', '6'].map((text, i) => ({key:'ABCD'[i], text})), correct_key: '', explanation:'', subject:'', chapter:'', topic:'', difficulty:1, source_filename:'paper.csv', source_page:2, source_number:'1', warnings:['Check the answer key.'], reviewed:false, media_ids:[] };
const freshJob = () => ({ id:'job-one', profile_id:'p1', status:'queued', revision:1, draft:{metadata:{title:'My revision',subject:'Mathematics',chapter:'Arithmetic',exam_context:'JEE Main',language:'English',source:'My upload'},questions:[clone(question)],headers:[]}, warnings:['Found 1 candidate. Check the source for missed questions.'],error_message:null,result_set_id:null,resource_id:null,assets:[] });
const results = [];
try {
  for (const width of [1440,1024,390]) {
    const page = await browser.newPage({ viewport:{width,height:1000} });
    await evidence.watch(page, `import-${width}`);
    const errors=[]; page.on('pageerror',error=>errors.push(error.message));
    let job=freshJob(), uploads=0, saved=0, selected=false, resource=false;
    const retryKeys=[];
    await page.route('**/api/student/**',async route=>{
      const request=route.request(), url=new URL(request.url()), path=url.pathname.replace('/api/student/','');
      const send=(json,status=200)=>route.fulfill({status,json});
      if(path==='me') return send({id:'a',display_name:'Learner',email:'learner@example.test'});
      if(path==='profiles') return send([{id:'p1',account_id:'a',name:'JEE learner',exam_context:'JEE Main',status:'active'}]);
      if(path==='library' || path==='library/facets') return send({items:[],next_offset:null});
      if(path==='resources' || path==='resource-collections') return send({items:[],next_offset:null});
      if(path==='profiles/p1/resources') return send({items:resource?[{id:'resource-one',job_id:job.id,title:job.draft.metadata.title,question_count:job.draft.questions.length}]:[],next_offset:null});
      if(path==='profiles/p1/imports') {
        if(request.method()==='GET') return send({items:[],next_offset:null});
        uploads++; retryKeys.push(request.headers()['idempotency-key']);
        if(uploads===1) {evidence.expectFailure(request.url()); return send({detail:'Upload interrupted. Retry these files.'},503);}
        return send(job,201);
      }
      if(path==='profiles/p1/imports/job-one') {
        if(request.method()==='GET') {job.status='needs_review';job.revision++;return send(job);}
        const body=request.postDataJSON();job.draft=body.draft;job.revision++;saved++;return send(job);
      }
      if(path==='profiles/p1/imports/job-one/publish') {
        const body=request.postDataJSON();
        if(body.mode==='resource') {resource=true;job.status='resource';job.resource_id='resource-one';}
        else {assert.ok(job.draft.questions.every(q=>q.reviewed&&q.correct_key));job.status='published';job.result_set_id='student-import-one';}
        job.revision++;return send(job);
      }
      if(path==='profiles/p1/library'&&request.method()==='POST') {selected=true;return send({id:'selection-one'});}
      return send([]);
    });
    await page.goto(origin+'/library/p1');
    await page.getByRole('button',{name:'My Library',exact:true}).click();
    await page.getByRole('button',{name:'Create or Import',exact:true}).click();
    const importer=page.getByRole('region',{name:'Create or Import',exact:true});
    await importer.getByRole('button',{name:'Import a Spreadsheet',exact:true}).click();
    await importer.getByLabel('Choose your file',{exact:true}).setInputFiles({name:'paper.csv',mimeType:'text/csv',buffer:Buffer.from('Question,Option A,Option B,Option C,Option D,Correct answer\n2+2?,3,4,5,6,B\n')});
    await importer.getByRole('button',{name:'Upload and extract',exact:true}).click();
    await importer.getByRole('alert').getByText('Upload interrupted. Retry these files.').waitFor();
    await importer.getByRole('button',{name:'Upload and extract',exact:true}).click();
    const group=importer.getByRole('group',{name:'Question 1',exact:true});
    await group.waitFor();
    assert.equal(retryKeys[0],retryKeys[1]); assert.ok(retryKeys[0]);
    await importer.getByText('Preview and save',{exact:true}).click();
    assert.equal(await importer.getByRole('button',{name:'Publish private question set',exact:true}).isDisabled(),true);
    await group.getByLabel('Correct answer',{exact:true}).selectOption('B');
    await group.getByLabel('Explanation',{exact:true}).fill('Add two and two.');
    await group.getByLabel('I checked this question, any diagrams, and its answer against the source.').check();
    await group.getByRole('button',{name:'Duplicate question',exact:true}).click();
    const second=importer.getByRole('group',{name:'Question 2',exact:true});
    await second.getByRole('button',{name:'Move up',exact:true}).click();
    await importer.getByRole('group',{name:'Question 1',exact:true}).getByRole('button',{name:'Delete question',exact:true}).click();
    await importer.getByRole('button',{name:'Save draft',exact:true}).click();
    await importer.getByText('Draft saved. You can return to it later.').waitFor(); assert.equal(saved,1);
    await page.addScriptTag({content:readFileSync(require.resolve('axe-core/axe.min.js'),'utf8')});
    const accessibility=await page.evaluate(async()=>await window.axe.run(document.querySelector('section[aria-label="Create or Import"]'),{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}}));
    assert.deepEqual(accessibility.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>n.target)})),[]);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await page.screenshot({path:resolve(output,`review-${width}.png`),fullPage:true});
    await importer.getByRole('button',{name:'Publish private question set',exact:true}).click();
    await importer.getByRole('heading',{name:'Saved to My Library',exact:true}).waitFor();
    await importer.getByRole('button',{name:'Add to Practice',exact:true}).click();
    await importer.getByRole('link',{name:'Practice on Web or send to Pi',exact:true}).waitFor();assert.ok(selected);
    assert.deepEqual(errors,[]);
    evidence.assertClean(page);
    results.push({width,passed:true,axeViolations:0,consoleErrors:errors.length});
    await evidence.finish(page); await page.close();
  }
  console.log(JSON.stringify(results,null,2));
} finally {try {await evidence.finishAll();} finally {await browser.close();}}
