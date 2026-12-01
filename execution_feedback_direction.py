"""Unrun successor diagnostic: preserve reported direction without claiming source truth."""
import json
from fractions import Fraction

from engineering_calc import GUIDE
from execution_feedback_v3 import SCHEMA
from execution_feedback_candidate import execution_feedback as conservative_feedback, finite_number


def execution_feedback(case, raw):
    result = conservative_feedback(case, raw)
    artifact = result['resolved_artifact']
    comparison = dict(status='unavailable', source_amount_verified=False)
    if isinstance(artifact,dict):
        amount = artifact.get('amount')
        capacity = case['settings'].get('capacity_L')
        if finite_number(amount) and finite_number(capacity):
            # Compare the reported numeric value with the public decimal setting.
            # This is deliberately not a reference-volume computation.
            delta = Fraction.from_float(float(amount)) - Fraction(str(capacity))
            relation = 'above' if delta > 0 else 'below' if delta < 0 else 'equal'
            comparison.update(status='observed_report_only', relation=relation,
                              reported_minus_capacity_L_exact=str(delta),
                              source_amount_verified=False)
            if result['decision_analysis']['status']=='ambiguous':
                result['recheck_actions'].append(dict(code='preserve_direction_and_verify_source',
                    instruction=('The reported numeric amount is '+relation+' capacity. '
                                 'Ambiguous does not mean the current decision is correct. '
                                 'Verify the amount from the original files, then compare at full precision; '
                                 'do not treat this reported direction as proof of the source volume.')))
    result['reported_comparison'] = comparison
    return result


def execute_two_stage(driver, label, policy, case):
    initial = (case['contract']+'\nTask settings: '+json.dumps(case['settings'])+
               '\n'+GUIDE+'\n'+SCHEMA+'\n'+json.dumps(case['files']))
    raw = driver.single(label+'-draft',policy['task'],initial)
    feedback = execution_feedback(case,raw)
    prompt = ('Review calculator results, recheck_actions, and reported_comparison. '
              'Reported direction is distinct from a source-verified decision; ambiguity is not approval. '
              'Resolve the decision from the original files at full precision. '
              'Return exactly one JSON object with artifact and optional witnesses; no prose or Markdown. '+
              SCHEMA+'\n'+GUIDE+'\n'+json.dumps(dict(execution=feedback,files=case['files'])))
    final=driver.single(label+'-final',policy['task'],prompt)
    return dict(draft=feedback,final=execution_feedback(case,final))
