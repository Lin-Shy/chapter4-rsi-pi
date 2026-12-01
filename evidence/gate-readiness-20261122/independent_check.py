"""Standard-library-only independent audit; no model host or numerical libraries."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

OUT=Path(__file__).resolve().parent
PI=OUT.parents[1]
WS=PI.parent


def sha(path):
    # Stream large PDFs rather than loading all bytes into memory.
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(65536),b''):h.update(block)
    return h.hexdigest()


def main():
    sys.path.insert(0,str(PI))
    import check_gate_replay as check
    import gate_replay_core as core
    original=(OUT/'audit.json').read_bytes()
    with tempfile.TemporaryDirectory(prefix='gate-independent-') as td:
        check.OUT=Path(td)/'audit'
        check.main()
        assert json.loads((check.OUT/'audit.json').read_bytes())==json.loads(original)
    assert (OUT/'audit.json').read_bytes()==original
    audit=json.loads(original)
    assert audit['frozen_ast_equivalence_cases']==49152
    assert len(audit['historical_decisions'])==8
    assert sum(x['recorded_acceptance'] for x in audit['historical_decisions'])==2
    assert len(audit['next_round_identity_links'])==4
    assert sum(x['prior_accepted'] for x in audit['next_round_identity_links'])==1
    for name,h in audit['input_hashes'].items():assert sha(PI/name)==h
    # Independent algebra: a retained fully passing parent has no gain space.
    saturated=check.panel((True,)*6,(True,)*6)
    assert not core.replay_original(saturated,proposal_valid=True,policy_changed=True)['eligible']
    four=check.panel((False,True,True)*4,(True,True,True)*4)
    before=copy.deepcopy(four)
    assert core.shadow_four_source_single(four,proposal_valid=True,policy_changed=True)['shadow_eligible']
    assert four==before
    second=copy.deepcopy(four)
    for row in second:
        for role in ('parent','candidate'):row[role]['observation_id']='second:'+row[role]['observation_id']
    shadow=core.shadow_four_source_repeated([four,second],proposal_valid=True,policy_changed=True)
    assert shadow['shadow_eligible'] and shadow['deployment_authorized'] is False
    # Gains may occur on different sources in the two repetitions: record the exact rule.
    varied=check.panel((False,True,True)*4,(False,True,True)*4)
    varied[0]['candidate']['fields']['amount']=True
    varied2=copy.deepcopy(varied)
    varied2[0]['candidate']['fields']['amount']=False
    varied2[1]['candidate']['fields']['amount']=True
    for row in varied2:
        for role in ('parent','candidate'):row[role]['observation_id']='second:'+row[role]['observation_id']
    assert core.shadow_four_source_repeated([varied,varied2],proposal_valid=True,policy_changed=True)['shadow_eligible']
    # A missing-parent failure remains eligible under the original rule, not a new veto.
    missing=check.panel((False,False,False,True,True,True),(True,)*6)
    missing[0]['parent']['artifact_present']=False
    assert core.replay_original(missing,proposal_valid=True,policy_changed=True)['eligible']
    assert not any(n in sys.modules for n in ('numpy','scipy','win32crypt','engineering_calc','feedback_compare'))
    imports=[]
    for p in PI.glob('*.py'):
        tree=ast.parse(p.read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if isinstance(node,ast.ImportFrom) and node.module=='gate_replay_core':imports.append(p.name)
            if isinstance(node,ast.Import) and any(a.name=='gate_replay_core' for a in node.names):imports.append(p.name)
    assert set(imports)=={'check_gate_replay.py'}
    lit=WS/'graduation-thesis-materials/graduation-literature'
    catalog={r['id']:r for r in json.loads((lit/'catalog.json').read_bytes())['papers']}
    binding=json.loads((OUT/'literature-binding.json').read_bytes());page_count=0
    for r in binding['pages_re_read']:
        for kind in ('pdf','text'):assert sha(WS/r[kind])==r[kind+'_sha256']
        assert catalog[r['id']]['arxiv_version']==r['version']
        assert catalog[r['id']]['archive']['pdf_sha256']==r['pdf_sha256']
        text=(WS/r['text']).read_text(encoding='utf8')
        for page,h in r['page_text_sha256'].items():
            match=re.search(r'=== PAGE '+page+r' ===(.*?)(?==== PAGE |\Z)',text,re.S)
            canonical='\n'+match[1].strip()+'\n\n'
            assert hashlib.sha256(canonical.encode()).hexdigest()==h
            page_count+=1
    assert page_count==7
    files=[PI/'gate_replay_core.py',PI/'check_gate_replay.py',PI/'GATE_REPLAY_READINESS.md',OUT/'audit.json',OUT/'literature-binding.json',
           lit/'annotations/rsi-acceptance-20261122.md',Path(__file__)]
    result=dict(approved=True,standard_library_only=True,archived_audit_unchanged=True,
        equivalence_cases=49152,historical_decisions=8,historical_acceptances=2,next_round_links=4,accepted_then_loaded=1,
        single_and_repeated_shadow_checked=True,deployment_authorized=False,
        production_import_observed=False,root_python_importers=sorted(set(imports)),
        missing_parent_semantics_preserved=True,repeated_shadow_does_not_require_same_gain_source=True,
        archived_pdf_catalog_and_text_hashes_verified=True,page_text_hashes_verified=7,
        literature_scope_review_pass=True,visual_pdf_review_performed=False,
        model_calls=0,node_jobs=0,local_solver_calls=0,latex_invocations=0,
        files_sha256={str(p.relative_to(WS)):sha(p) for p in files})
    raw=json.dumps(result,ensure_ascii=False,indent=2).encode();dest=OUT/'independent-review.json'
    if dest.exists():assert dest.read_bytes()==raw
    else:dest.write_bytes(raw)
    print('Independent audit passed: 49152 equivalences, 8 decisions, 4 links, 7 archived pages; zero model calls.')


if __name__=='__main__':main()
