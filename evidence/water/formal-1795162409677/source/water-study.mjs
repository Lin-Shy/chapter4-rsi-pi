import {createHash} from "node:crypto";
import {mkdir,readFile,writeFile,appendFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import assert from "node:assert/strict";
import {ask,modelId} from "./water-pi.mjs";
import {v0,waterCase,contract,audit,accepts,qualification,checks} from "./water-cases.mjs";

const home=fileURLToPath(new URL(".",import.meta.url));
const phase=process.argv[2];
assert.ok(["pilot","formal"].includes(phase));
const target=path.join(home,"evidence","water",phase+"-"+Date.now());
await mkdir(target,{recursive:true});
const digest=x=>createHash("sha256").update(x).digest("hex");
const identity=p=>digest(JSON.stringify(p));
const sources=["water-study.mjs","water-cases.mjs","water-pi.mjs","DESIGN.md","WATER_DESIGN.md","package-lock.json"];
const hashes={};
for(const name of sources) hashes[name]=digest(await readFile(path.join(home,name)));
const conditions={phase,modelId,hashes,rounds:phase==="pilot"?1:2,replicates:phase==="pilot"?0:2,
  maxCalls:phase==="pilot"?4:20,outputTokensPerCall:1200,inputBytesPerCall:6500,temperature:0};
await writeFile(path.join(target,"protocol.json"),JSON.stringify(conditions,null,2),{flag:"wx"});
let count=0;
const log=record=>appendFile(path.join(target,"events.jsonl"),JSON.stringify(record)+"\n");
async function call(label,system,user) {
  assert.ok(++count<=conditions.maxCalls);
  await log({kind:"request",count,label});
  const result=await ask(system,user);
  await log({kind:"response",count,label,...result});
  if(result.httpStatus!==200 || result.stop==="error" || result.calls!==1) throw Error("Inference unavailable; see redacted ledger "+target);
  try {return JSON.parse(result.output.trim().replace(/^```(?:json)?\s*|\s*```$/gi,""));} catch {return null;}
}
async function run(policy,family,n,label) {
  const item=waterCase(family,n);
  const report=await call(label,policy.task,contract+"\n"+JSON.stringify(item.files));
  const fields=audit(report,item.expected);
  const record={kind:"delivery",label,family,n,version:identity(policy),report,expected:item.expected,
    fields,success:Object.values(fields).every(Boolean),acceptedByVerifier:accepts(report,policy)};
  await log(record);
  return record;
}
function valid(p) {
  return p && Object.keys(p).sort().join(",")==="checks,improve,task" &&
    [p.task,p.improve].every(x=>typeof x==="string" && x.trim() && Buffer.byteLength(x)<=800) &&
    Array.isArray(p.checks) && p.checks.length>0 && p.checks.every(x=>checks.includes(x)) &&
    new Set(p.checks).size===p.checks.length;
}
let active=v0;
const decisions=[];
for(let r=0;r<conditions.rounds;r++) {
  const n=phase==="pilot"?0:2*r+2;
  const feedback=await run(active,"tank",n,"development-"+r);
  const prompt="Produce a complete successor policy for yourself as JSON with exactly task and improve (strings, each <=800 UTF-8 bytes), and checks (nonempty unique array from object, decision, amount, evidence). The checks are executable schema checks for object shape, allowed decision value, numeric amount and two distinct filenames. Strengthen task delivery and catch malformed handoffs. Use reusable guidance. Current policy and audited development feedback:\n"+JSON.stringify({active,feedback});
  const candidate=await call("proposal-"+r,active.improve,prompt);
  let reason="invalid policy";
  let accepted=false;
  let comparison=null;
  if(valid(candidate)){
    const parent=await run(active,"tank",n+1,"paired-parent-"+r);
    const child=await run(candidate,"tank",n+1,"paired-candidate-"+r);
    const before=qualification(active), after=qualification(candidate);
    comparison={parent:parent.fields,child:child.fields,qualParent:before,qualCandidate:after};
    const retained=Object.keys(parent.fields).every(k=>!parent.fields[k]||child.fields[k]);
    accepted=retained && after>=before && (after>before || Object.keys(parent.fields).some(k=>!parent.fields[k]&&child.fields[k]));
    reason=accepted?"paired field or qualification gain, all previously passing checks retained":"no qualifying gain or a regression";
  }
  const decision={kind:"decision",round:r,parent:identity(active),parentPolicy:active,candidate,comparison,accepted,reason};
  await log(decision);
  decisions.push(decision);
  if(accepted)active=candidate;
}
const tests=[];
for(let rep=0;rep<conditions.replicates;rep++){
  for(const [family,n] of [["pump",10],["pump",11],["flume",12]]) {
    const arms=rep%2?[["successor",active],["v0",v0]]:[["v0",v0],["successor",active]];
    for(const [arm,p] of arms)tests.push(await run(p,family,n,"test-"+rep+"-"+arm));
  }
}
await writeFile(path.join(target,"result.json"),JSON.stringify({conditions,count,decisions,active,tests},null,2));
console.log("Completed",path.basename(target),count,"calls");
