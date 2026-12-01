// Water-only laboratory exports. All values are generated here and carry SI units.
export const checks = ["object", "decision", "amount", "evidence"];
export const v0 = {
  task: "Complete the water laboratory handoff accurately from the supplied files.",
  improve: "Review the audited feedback and propose a reusable successor to your policy.",
  checks: ["object"],
};

export function accepts(report, policy) {
  const tests = {
    object: report !== null && typeof report === "object" && !Array.isArray(report),
    decision: ["release", "hold"].includes(report?.decision),
    amount: typeof report?.amount === "number" && Number.isFinite(report.amount),
    evidence: Array.isArray(report?.evidence) && report.evidence.length === 2 &&
      report.evidence.every(x => typeof x === "string") && new Set(report.evidence).size === 2,
  };
  return policy.checks.every(k => tests[k]);
}

export function qualification(policy) {
  const good = { decision: "release", amount: 0, evidence: ["a", "b"] };
  const cases = [[good,true],[{...good, decision:"hold",amount:2},true],[null,false],
    [{...good,decision:"maybe"},false],[{...good,amount:"0"},false],[{...good,evidence:["a","a"]},false]];
  return cases.filter(([report, label]) => accepts(report,policy) === label).length;
}

export function waterCase(family, n) {
  // A fresh experiment ID identifies each export. A stale row deliberately belongs to another run.
  const run = "W" + (421 + 17*n);
  const last = 4 + n%3;
  const width = 2 + n%2;
  const partial = n%2 === 1;
  const stop = last - Number(partial);
  const base = 2+n%4;
  const rows = [];
  for (let i=0; i<=stop; i++) {
    rows.push([run,i,base+i*(family === "tank" ? 2 : 1)]);
  }
  rows.splice(1,0,["previous",last,91]);
  const quantity = {
    tank: "Measured tank depth (cm), vertical tank area " + width + " m2. Compute stored volume in litres at the last available current-run sample. One cm over one square metre is ten litres.",
    pump: "Pump delivery rate (litres/s) at each elapsed second. Integrate delivered litres by trapezoids over the available current-run interval.",
    flume: "Velocity (cm/s) at each lateral station spaced one metre apart in a rectangular flume of uniform depth " + width + " m. Integrate the section discharge by trapezoids across the available stations, in litres/s.",
  }[family];
  const amount = family === "tank" ? (base+2*stop)*width*10 :
    stop*(base+stop/2)*(family === "flume" ? width*10 : 1);
  const files = {"request.txt":{run,requiredFinalIndex:last,quantity},
    "samples.csv":["run,index,measurement",...rows.map(r=>r.join(","))].join("\n")};
  return {family, n, files, expected:{decision:partial?"hold":"release",amount,
    evidence:["request.txt","samples.csv"]}};
}

export const contract = "Return one JSON object. decision is release if the current run reaches the requested final index, otherwise hold. amount is the numeric quantity requested even on hold. evidence is an array of the two input filenames used. Include no surrounding text.";

export function audit(report, expected) {
  return {
    decision: report?.decision === expected.decision,
    amount: typeof report?.amount === "number" && Math.abs(report.amount-expected.amount)<1e-8,
    evidence: Array.isArray(report?.evidence) && report.evidence.length===2 &&
      expected.evidence.every(x=>report.evidence.includes(x)),
  };
}
