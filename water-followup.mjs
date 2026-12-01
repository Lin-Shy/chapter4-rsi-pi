// A separately frozen extension. No prior transfer outputs enter the agent context.
import {createHash} from "node:crypto";
import {mkdir,readFile,appendFile,writeFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import assert from "node:assert/strict";
import {ask,modelId} from "./water-pi.mjs";
import {v0,waterCase,contract,qualification,accepts,audit,checks} from "./water-cases.mjs";
const root=fileURLToPath(new URL(".",import.meta.url));
const hash=x=>createHash("sha256").update(x).digest("hex");
const id=x=>hash(JSON.stringify(x));
const base=path.join(root,"evidence/water");
const target=path.join(base,"followup");
await mkdir(target);
const files=["water-followup.mjs","water-pi.mjs","water-cases.mjs","WATER_DESIGN.md","DESIGN.md","package-lock.json"];
const hashes={};
await mkdir(path.join(target,"source"));
for(const f of files){
  const bytes=await readFile(path.join(root,f));
  hashes[f]=hash(bytes);
  await writeFile(path.join(target,"source",f),bytes);
}
const plan={modelId,hashes,developmentCalls:2,formalCalls:4,initial:id(v0),
  exposure:{development:["tank"],priorSealed:["pump","flume"],newSealed:["supply-meter"]},
  selection:"retain all passing task fields and gain a task field or improve qualification without loss",
  order:["development","proposal","paired-parent","paired-candidate","sealed-parent","sealed-active"]};
await writeFile(path.join(target,"protocol.json"),JSON.stringify(plan,null,2),{flag:"wx"});
const log=x=>appendFile(path.join(target,"events.jsonl"),JSON.stringify(x)+"\n");
let count=0;
async function infer(label,system,input){
  assert.equal(plan.order[count++],label);
  await log({kind:"request",label,count});
  const response=await ask(system,input);
  await log({kind:"response",label,count,...response});
  assert.equal(response.httpStatus,200);
  assert.notEqual(response.stop,"error");
  try{return JSON.parse(response.output.trim().replace(/^```(?:json)?\s*|\s*```$/gi,""));}
  catch{return null;}
}
async function deliver(label,p,item){
  const report=await infer(label,p.task,contract+"\n"+JSON.stringify(item.files));
  const fields=audit(report,item.expected);
  const record={kind:"delivery",label,family:item.family,n:item.n,version:id(p),report,
    expected:item.expected,fields,success:Object.values(fields).every(Boolean),acceptedByVerifier:accepts(report,p)};
  await log(record);
  return record;
}
const dev=await deliver("development",v0,waterCase("tank",7));
const candidate=await infer("proposal",v0.improve,"Previous proposals were rejected: checks contained a sample handoff object; the loader requires an array of string identifiers. Produce one successor JSON object with keys task and improve (reusable instructions, <=800 UTF-8 bytes each) and checks (a nonempty array of distinct strings chosen from "+JSON.stringify(checks)+"). You decide which changes to make. Current version and development evidence: "+JSON.stringify({v0,dev}));
let active=v0;
let reason="invalid policy";
let comparison=null;
const valid=candidate && Object.keys(candidate).sort().join(",")==="checks,improve,task" &&
  [candidate.task,candidate.improve].every(x=>typeof x==="string"&&x.trim()&&Buffer.byteLength(x)<=800) &&
  Array.isArray(candidate.checks)&&candidate.checks.length>0&&candidate.checks.every(x=>checks.includes(x))&&
  new Set(candidate.checks).size===candidate.checks.length;
if(valid){
  const item=waterCase("tank",8);
  const p=await deliver("paired-parent",v0,item);
  const c=await deliver("paired-candidate",candidate,item);
  const before=qualification(v0),after=qualification(candidate);
  comparison={parent:p.fields,child:c.fields,qualParent:before,qualCandidate:after};
  const retained=Object.keys(p.fields).every(k=>!p.fields[k]||c.fields[k]);
  if(retained&&after>=before&&(after>before||Object.keys(p.fields).some(k=>!p.fields[k]&&c.fields[k]))){
    active=candidate;
    reason="qualified gain with all previously passing fields retained";
  } else reason="no qualifying gain or a regression";
}
await log({kind:"decision",parent:id(v0),candidate,comparison,accepted:active!==v0,reason});
if(valid){
  const meter={family:"supply-meter",n:0,files:{"request.txt":{run:"M21",requiredFinalIndex:3,
    quantity:"A mains-water volume meter records cumulative litres. Report the litres delivered between the first and last current-run readings."},
    "samples.csv":"run,index,cumulative_litres\nM21,0,104\nold,3,325\nM21,1,109\nM21,2,121"},
    expected:{decision:"hold",amount:17,evidence:["request.txt","samples.csv"]}};
  await deliver("sealed-parent",v0,meter);
  await deliver("sealed-active",active,meter);
}
await writeFile(path.join(target,"result.json"),JSON.stringify({count,reason,active,comparison},null,2));
console.log("Completed followup",count);
