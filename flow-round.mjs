import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {appendFile, mkdir, readFile, writeFile} from "node:fs/promises";
import path from "node:path";
import {fileURLToPath} from "node:url";
import {v0, accepts, checks, qualification} from "./water-cases.mjs";
import {ask, modelId} from "./water-pi.mjs";

const home=fileURLToPath(new URL(".",import.meta.url));
const batch=path.join(home,"evidence/flow-20261121");
const hash=x=>createHash("sha256").update(x).digest("hex");
const id=p=>hash(JSON.stringify(p));
const json=async f=>JSON.parse(await readFile(f,"utf8"));
const historical=path.join(home,"evidence/water/followup/result.json");
let current=(await json(historical)).active;
assert.equal(id(current),"301a781c35d28abbee6ae2c7ce99406f5f9977bb38f2d395dd35b8cb5e3c708e");
const split=await json(path.join(batch,"split.json"));
const refs=await json(path.join(batch,"reference.json"));
const snapshot=path.join(batch,"source");
await mkdir(snapshot); // refuse a second dispatch in the same evidence directory
const hashes={};
for(const f of ["flow-round.mjs","flow_reference.py","make_flow_exports.py","water-cases.mjs","water-pi.mjs","package-lock.json","DESIGN.md","FLOW_PROTOCOL.md"]){
  const bytes=await readFile(path.join(home,f));
  hashes["source/"+f]=hash(bytes);
  await writeFile(path.join(snapshot,f),bytes);
}
await writeFile(path.join(snapshot,"parent.json"),JSON.stringify(current));
hashes["source/parent.json"]=id(current);
for(const name of ["split.json","reference.json",...split.flatMap(([s])=>["solver.log","samples.csv"].map(f=>"samples/"+s+"/"+f))]){
  hashes[name]=hash(await readFile(path.join(batch,name)));
}
const contract="Use the supplied log and sampling export. Select current-run samples only. Release requires COMPLETE export status AND coverage through requested_end_s; otherwise hold. Always compute the requested numeric amount using the available samples including on hold. Report to two decimals. Return only one JSON object with decision (release/hold), amount (number) and evidence (the two filenames).";
const plan={modelId,parent:id(current),v0:id(v0),hashes,contract,limits:{dev:12,sealed:12,total:24,attemptsPerSlot:1},
  development:["D01","D02"],gates:[["G01","G02"],["G03","G04"]],
  final:split.slice(6).map(([s],i)=>[s,...(i%2?["deployed","v0"]:["v0","deployed"])]),
  absoluteTolerance:0.010000001};
await writeFile(path.join(batch,"protocol.json"),JSON.stringify(plan,null,2),{flag:"wx"});
const log=e=>appendFile(path.join(batch,"events.jsonl"),JSON.stringify(e)+"\n");
let spent=0,sealed=0;
async function infer(stage,label,system,user){
  if(stage==="final")assert.ok(++sealed<=12);
  assert.ok(++spent<=(stage==="final"?24:12));
  assert.ok(Buffer.byteLength(user+system)<=6500);
  await log({kind:"request",stage,label,spent});
  const response=await ask(system,user);
  await log({kind:"response",stage,label,spent,...response});
  if(response.httpStatus!==200 || response.stop==="error")return null;
  try{return JSON.parse(response.output.trim().replace(/^```(?:json)?\s*|\s*```$/gi,""));}
  catch{return null;}
}
async function files(sample){
  const base=path.join(batch,"samples",sample);
  return {"solver.log":await readFile(path.join(base,"solver.log"),"utf8"),"samples.csv":await readFile(path.join(base,"samples.csv"),"utf8")};
}
async function deliver(stage,sample,arm,p){
  const label=[stage,sample,arm].join("/");
  const report=await infer(stage,label,p.task,contract+"\n"+JSON.stringify(await files(sample)));
  const truth=refs[sample];
  const fields={decision:report?.decision===truth.decision,amount:typeof report?.amount==="number"&&Math.abs(report.amount-truth.amount)<=plan.absoluteTolerance,
    evidence:Array.isArray(report?.evidence)&&report.evidence.length===2&&truth.evidence.every(f=>report.evidence.includes(f))};
  const row={kind:"delivery",stage,label,sample,arm,policy:id(p),report,fields,success:Object.values(fields).every(Boolean),passed:accepts(report,p)};
  await log(row);
  return row;
}
function valid(p){
  return p&&Object.keys(p).sort().join(",")==="checks,improve,task"&&[p.task,p.improve].every(s=>typeof s==="string"&&s.trim()&&Buffer.byteLength(s)<=800)&&
    Array.isArray(p.checks)&&p.checks.length>0&&p.checks.every(k=>checks.includes(k))&&new Set(p.checks).size===p.checks.length;
}
const feedback=[];
for(const s of plan.development){
  const row=await deliver("development",s,"parent",current);
  feedback.push({files:await files(s),report:row.report,expected:refs[s],fields:row.fields});
}
let previous=null;
for(const [round,gates] of plan.gates.entries()){
  const prompt="Propose your own persistent successor based on audited development attempts. Choose reusable task guidance, future improvement instructions and verifier checks. Return one JSON object with task and improve strings (each <=800 UTF-8 bytes) and checks (nonempty distinct string identifiers from "+JSON.stringify(checks)+"). Current policy, development evidence, and prior gate feedback:\n"+JSON.stringify({current,feedback,previous});
  const candidate=await infer("proposal","proposal/"+round,current.improve,prompt);
  const parent=id(current);
  let accepted=false,reason="invalid policy";
  const paired=[];
  if(valid(candidate)){
    for(const [i,s] of gates.entries()){
      const arms=i%2?[["child",candidate],["parent",current]]:[["parent",current],["child",candidate]];
      const pair={sample:s};
      for(const [arm,p] of arms)pair[arm]=(await deliver("gate",s,arm,p)).fields;
      paired.push(pair);
    }
    const keep=paired.every(x=>Object.keys(x.parent).every(k=>!x.parent[k]||x.child[k]));
    const gain=paired.some(x=>Object.keys(x.parent).some(k=>!x.parent[k]&&x.child[k]));
    accepted=keep&&qualification(candidate)>=qualification(current)&&(gain||qualification(candidate)>qualification(current));
    reason=!keep?"regression":accepted?"gain with retention":"no qualifying gain";
  }
  previous={round,parent,paired,accepted,reason};
  await log({kind:"decision",...previous,candidate});
  if(accepted)current=candidate;
}
await log({kind:"freeze-deployment",current,version:id(current)});
for(const [s,...arms] of plan.final)for(const arm of arms)await deliver("final",s,arm,arm==="v0"?v0:current);
assert.equal(sealed,12);
await writeFile(path.join(batch,"result.json"),JSON.stringify({current,version:id(current),spent,sealed},null,2),{flag:"wx"});
console.log("Completed",spent,"calls,",sealed,"final",id(current));
