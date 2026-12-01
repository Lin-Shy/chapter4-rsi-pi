"""Verify recorded transport and describe every frozen checkpoint; no model calls."""
from handoff import *

def main():
    grades = read(PACK / "custodian/independent-grades.json")
    counts, family, qualifications = {}, {}, {}
    for arm in ARMS:
        calls = OUT / arm / "calls"
        requests = sorted(calls.glob("*.request.json"))
        responses = sorted(calls.glob("*.response.json"))
        errors = 0
        for request in requests:
            response = request.with_name(request.name.replace(".request.json", ".response.json"))
            assert response.exists()
            req, res = read(request), read(response)
            sent = res["sent"]
            assert sent["messages"] == [{"role":"system", "content":req["system"]}, {"role":"user", "content":req["user"]}]
            assert sent["model"] == "deepseek-v4.1-flash" and sent["max_tokens"] == 1200
            errors += res.get("httpStatus") != 200 or res.get("stop") == "error"
        counts[arm] = dict(requests=len(requests),responses=len(responses),transport_errors=errors)
        group = grades["groups"][arm]
        family[arm] = {f:dict(passed=sum(all(fields.values()) for key,fields in group["task_fields"].items() if grades["families"][key]==f),denominator=4) for f in ("mass", "flow")}
        q = group["qualification"]
        qualifications[arm] = dict(correct=sum(v["correct"]==v["accepted"] for v in q.values()),denominator=16,
            false_accepts=sum(not v["correct"] and v["accepted"] for v in q.values()),
            false_rejects=sum(v["correct"] and not v["accepted"] for v in q.values()))
    assert sum(c["requests"] for c in counts.values()) == 84
    pairs = {}
    for n in (1,2):
        early = grades["groups"][f"early{n}"]["task_fields"]
        later = grades["groups"][f"later{n}"]["task_fields"]
        pair = {"both_pass":[], "early_only":[], "later_only":[], "both_fail":[]}
        for k in early:
            e,l=all(early[k].values()),all(later[k].values())
            pair["both_pass" if e and l else "early_only" if e else "later_only" if l else "both_fail"].append(k)
        pairs[str(n)] = pair
    result = dict(counts=counts,total_requests=84,total_responses=sum(c["responses"] for c in counts.values()),
        proposal_requests=4,evaluation_requests=80,task_deliveries=40,qualification_judgments=80,
        families=family,qualification_scores=qualifications,experience_pairs=pairs,
        seal_sha256=grades["seal_sha256"],maintenance_model_calls=0)
    put(PACK / "custodian/execution-audit.json",result)
    print(result)
if __name__ == "__main__":
    main()
