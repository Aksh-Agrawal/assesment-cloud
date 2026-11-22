import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";
const require = createRequire(import.meta.url);
const React = require("react");
function compile(file, imports = {}) {
  const code = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const output = { exports: {} };
  new Function("require", "module", "exports", code)(id => imports[id] || require(id), output, output.exports);
  return output.exports;
}
const domain = compile("../lib/practice.ts");
const empty = () => ({
  attempt_id: "attempt", study_profile_id: "p1", status: "in_progress", revision: 0,
  set_id: "cell", version: 1, title: "Cell", subject: "Biology", chapter: "Cells",
  question_order: ["q1", "q2"],
  questions: ["q1", "q2"].map(id => ({ id, question_text: "Question " + id, has_media: false,
    options: ["A", "B", "C", "D"].map(key => ({ key, text: key + " option" })) })),
  progress: { current_index: 0, phase: "question", responses: ["q1", "q2"].map(question_id =>
    ({ question_id, selected_key: null, confidence: null, marked_review: false, response_time_ms: 0 })) },
});
function harness(file, props, api) {
  const state = [], dependencies = [], jobs = [];
  let cursor = 0, effectCursor = 0;
  const destinations = [];
  const router = { push: path => destinations.push(path), replace: path => destinations.push(path) };
  const hooks = { ...React,
    useState(initial) { const i = cursor++; if (!(i in state)) state[i] = initial;
      return [state[i], value => { state[i] = typeof value === "function" ? value(state[i]) : value; }]; },
    useRef(initial) { const i = cursor++; if (!(i in state)) state[i] = { current: initial }; return state[i]; },
    useEffect(fn, deps) { const i = effectCursor++, key = JSON.stringify(deps);
      if (deps === undefined || !(i in dependencies) || dependencies[i] !== key) { dependencies[i] = key; jobs.push(fn); } },
  };
  const Component = compile(file, { react: hooks, "next/navigation": { useRouter: () => ({ push() {} }) }, "next/link": { __esModule: true, default: "a" },
    "next/navigation": { useRouter: () => router }, "@/lib/student-api": { studentApi: api }, "@/lib/api": { api },
    "@/lib/api": { api, ApiError: class extends Error {} }, "@/lib/practice": { ...domain, practiceClock: () => 1000 },
    "./institute-analytics.module.css": {},
    "./student-assignments": { __esModule: true, default: "student-assignments" },
    "./teacher-assignment-manager": { __esModule: true, default: "teacher-assignment-manager" },
  }).default;
  function render() { cursor = effectCursor = 0; return Component(props); }
  function nodes(tree) {
    if (tree == null || typeof tree === "boolean") return [];
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (typeof tree !== "object") return [tree];
    return [tree, ...nodes(tree.props?.children)];
  }
  function text(tree) { return nodes(tree).filter(n => typeof n === "string" || typeof n === "number").join("").replace(/\s+/g, " "); }
  return { nodes, text, destinations, render, async flush() {
    let tree;
    for (let i = 0; i < 4; i++) {
      tree = render();
      const original = globalThis.setInterval;
      globalThis.setInterval = () => 0;
      try { while (jobs.length) jobs.shift()(); } finally { globalThis.setInterval = original; }
      await new Promise(r => setTimeout(r, 0));
    }
    return render();
  }};
}
function button(h, tree, label) { return h.nodes(tree).find(n => n?.type === "button" && h.text(n) === label); }
test("institute invitation preview requires explicit consent and cancel sends no accept", async () => {
  const calls=[];
  const h=harness("../components/student-institutes.tsx",{}, async(path,method="GET",body) => {
    calls.push({path,method,body});
    if(path==="institutes") return [];
    if(path==="profiles") return [{id:"p1",name:"NEET"}];
    if(path.endsWith("institute-work")) return [];
    if(path.endsWith("preview")) return {institute_name:"Academy",profile_name:"NEET",request:"Join and share assigned results"};
    throw new Error("Unexpected mutation");
  });
  let tree=await h.flush();
  assert.match(h.text(tree),/not connected/);
  const input=h.nodes(tree).find(n=>n?.type==="input");input.props.onChange({target:{value:"ENR-test"}});
  tree=h.render();h.nodes(tree).find(n=>n?.type==="form").props.onSubmit({preventDefault(){}});
  tree=await h.flush();assert.match(h.text(tree),/Academy/);assert.match(h.text(tree),/Profile: NEET/);
  assert.equal(calls.filter(c=>c.path.endsWith("accept")).length,0);
  button(h,tree,"Cancel").props.onClick();tree=h.render();
  assert.ok(!button(h,tree,"Accept membership"));
  assert.equal(calls.filter(c=>c.method!=="GET").length,1);
});

test("accept membership uses only reviewed enrollment code", async()=>{
  const calls=[];
  const h=harness("../components/student-institutes.tsx",{},async(path,method="GET",body)=>{
    calls.push({path,method,body});
    if(path==="profiles") return [{id:"p1",name:"NEET"}];
    if(path==="institutes"||path.endsWith("institute-work")) return [];
    if(path.endsWith("preview")) return {institute_name:"Academy",profile_name:"NEET",request:"Join"};
    return {status:"active"};
  });
  let tree=await h.flush();h.nodes(tree).find(n=>n?.type==="input").props.onChange({target:{value:"ENR-reviewed"}});
  tree=h.render();h.nodes(tree).find(n=>n?.type==="form").props.onSubmit({preventDefault(){}});
  tree=await h.flush();button(h,tree,"Accept membership").props.onClick();await h.flush();
  const accepted=calls.find(c=>c.path.endsWith("accept"));
  assert.deepEqual(accepted.body,{code:"ENR-reviewed"});assert.equal(accepted.method,"POST");
});

test("institute membership screen scopes the assignment workspace to the selected profile",async()=>{
  const h=harness("../components/student-institutes.tsx",{},async(path)=>{
    if(path==="profiles")return[{id:"p1",name:"NEET",status:"active"}];
    if(path==="institutes")return[{id:"m1",institute_name:"Academy",study_profile_id:"p1",status:"active"}];
    return[{assignment_id:"a1",institute_name:"Academy",title:"Mock Test",set_id:"cell",version:1,attempts:[],instructions:"Answer all"}];
  });
  const tree=await h.flush();assert.match(h.text(tree),/Your assigned work/);
  const work=h.nodes(tree).find(n=>n?.type==="student-assignments");
  assert.equal(work.props.profileId,"p1");
  assert.ok(!h.nodes(tree).some(n=>n?.props?.href?.includes("/library/")));
});


test("teacher analytics validates selected institute and preserves direct Results",async()=>{
  const calls=[];
  const analytics={schema_version:1,status:"available",institute_id:"i1",scope:"assigned_work_only",period:"all_time",
    totals:{active_students:2,assignments:1,assigned_work:2,completed_work:1,completion_rate:.5,attempts:2,web_attempts:1,
      device_attempts:1,answered:10,correct:8,incorrect:2,skipped:4,accuracy:.8,practice_time_ms:3600000,
      response_time_ms:300000,average_response_time_ms:30000,
      confidence:{sure:{correct:4,incorrect:1},not_sure:{correct:1,incorrect:0},guessing:{correct:0,incorrect:1},unrated:{correct:0,incorrect:0}}},
    assignments:[{id:"a1",title:"Mock Test",due_at:null,assigned_students:2,completed_students:1,completion_rate:.5,
      attempts:2,web_attempts:1,device_attempts:1,answered:10,correct:8,incorrect:2,skipped:4,accuracy:.8,practice_time_ms:3600000,
      response_time_ms:300000,average_response_time_ms:30000,
      confidence:{sure:{correct:4,incorrect:1},not_sure:{correct:1,incorrect:0},guessing:{correct:0,incorrect:1},unrated:{correct:0,incorrect:0}}}]};
  const h=harness("../components/institute-portal.tsx",{},async path=>{
    calls.push(path);
    if(path==="auth/me")return {role:"teacher"};
    if(path==="institutes")return [{id:"i1",name:"Academy A",role:"teacher"}];
    if(path==="institutes/i1/analytics")return analytics;
    return [];
  });
  let tree=await h.flush();button(h,tree,"Analytics").props.onClick();tree=await h.flush();
  assert.match(h.text(tree),/Institute Analytics/);assert.match(h.text(tree),/assigned institute work only/);
  assert.match(h.text(tree),/Overall accuracy/);assert.match(h.text(tree),/80%/);
  assert.match(h.text(tree),/Average answer time/);assert.match(h.text(tree),/30 sec/);
  assert.match(h.text(tree),/Raspberry Pi 1/);assert.match(h.text(tree),/Confidence and answers/);
  assert.ok(calls.includes("institutes/i1/analytics"));
  button(h,tree,"View assignment results").props.onClick();tree=h.render();assert.match(h.text(tree),/Assignment Results/);
});
