"""Opt-in feedback candidate. No grading oracle, answer rewriting, or deployment."""
import json
import math
from fractions import Fraction

from engineering_calc import GUIDE
from execution_feedback_v2 import execution_feedback as calculator_feedback
from execution_feedback_v3 import SCHEMA

AMOUNT_TOLERANCE = 1e-8


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def decision_analysis(amount, capacity, decision):
    """Conservative conditional check, including binary64 conversion uncertainty.

    The interval describes possible source volumes IF amount passes the existing
    absolute-tolerance score. It does not establish that amount is source-correct.
    A threshold crossing must remain unresolved without source recomputation.
    """
    result = dict(status='unavailable', compatible_decisions=[],
                  condition='Conditional on reported amount being source-correct within tolerance.',
                  amount_tolerance_L=AMOUNT_TOLERANCE)
    if not finite_number(amount) or not finite_number(capacity):
        return result
    center = Fraction.from_float(float(amount))
    # Widen the tolerance to cover rounded subtraction in math.isclose.
    tolerance = Fraction.from_float(math.nextafter(AMOUNT_TOLERANCE, math.inf))
    low, high = center - tolerance, center + tolerance
    try:
        magnitude = float(max(abs(low), abs(high)))
    except OverflowError:
        return result
    if not math.isfinite(magnitude):
        return result
    # Cover conversion of an exact source volume to its nearest binary64 value.
    # Twice the spacing at the interval's greatest magnitude is conservative.
    guard = 2 * Fraction.from_float(math.ulp(magnitude))
    low, high = low - guard, high + guard
    threshold = Fraction(str(capacity))
    if high <= threshold:
        compatible = ['release']
    elif low > threshold:
        compatible = ['hold']
    else:
        compatible = ['release', 'hold']
    result['compatible_decisions'] = compatible
    if decision not in ('release', 'hold'):
        result['status'] = 'invalid_decision'
    elif len(compatible) == 2:
        result['status'] = 'ambiguous'
    elif decision in compatible:
        result['status'] = 'compatible'
    else:
        result['status'] = 'contradiction'
    return result


def execution_feedback(case, raw):
    result = calculator_feedback(case, raw)
    artifact = result['resolved_artifact']
    required, optional, actions = [], [], []
    analysis = decision_analysis(None, None, None)
    if not isinstance(artifact, dict):
        required.append('artifact must be an object')
    else:
        amount, decision = artifact.get('amount'), artifact.get('decision')
        if not finite_number(amount):
            required.append('amount must resolve to a finite number')
        if decision not in ('release', 'hold'):
            required.append('decision must be release or hold')
        evidence = artifact.get('evidence')
        if not isinstance(evidence, list) or not all(isinstance(x, str) for x in evidence):
            required.append('evidence must be an array of filename strings')
        elif evidence != list(case['files']):
            required.append('evidence must match the supplied data filename list')
        analysis = decision_analysis(amount, case['settings'].get('capacity_L'), decision)
        for key, value in result['evaluated_witnesses'].items():
            if key != '/amount':
                optional.append('witness key must be the JSON pointer /amount')
            if not finite_number(value):
                optional.append('optional witness could not be evaluated to a finite number')
            elif finite_number(amount) and not math.isclose(float(value), float(amount),
                                                           rel_tol=0, abs_tol=AMOUNT_TOLERANCE):
                optional.append('reported amount disagrees with optional witness; neither is a reference answer')
    if required or result['calculator_errors']:
        actions.append(dict(code='check_required_output',
            instruction='Inspect calculator errors and required fields; correct the expression or output using original files.'))
    if analysis['status'] == 'contradiction':
        actions.append(dict(code='reconcile_amount_and_decision',
            instruction='Recompute amount from original files before resolving the decision conflict; do not assume the reported amount is correct.'))
    elif analysis['status'] == 'ambiguous':
        actions.append(dict(code='resolve_threshold_from_source',
            instruction='The allowed amount interval crosses capacity. Recompute from original files at full precision; do not force a decision from the rounded amount alone.'))
    if optional:
        actions.append(dict(code='check_optional_witness',
            instruction='Check the witness separately. Do not replace a correct amount merely to agree with an optional witness.'))
    result.update(required_field_issues=required, optional_witness_issues=optional,
                  decision_analysis=analysis, recheck_actions=actions,
                  internal_consistency_issues=required + (
                      ['decision conflicts with all tolerance-compatible volumes']
                      if analysis['status'] == 'contradiction' else []),
                  scope='Diagnostic only: no source reference computed, no answer rewritten, no acceptance decision made.')
    return result


def execute_two_stage(driver, label, policy, case):
    """Candidate-only entry point; callers must explicitly opt in in a new protocol."""
    initial = (case['contract'] + '\nTask settings: ' + json.dumps(case['settings']) +
               '\n' + GUIDE + '\n' + SCHEMA + '\n' + json.dumps(case['files']))
    draft = driver.single(label + '-draft', policy['task'], initial)
    feedback = execution_feedback(case, draft)
    prompt = ('Review the executed calculator results and the recheck_actions. '
              'Threshold ambiguity and optional witness warnings are not proof of a wrong answer. '
              'Use original files to resolve them. Return exactly one JSON object with artifact '
              'and optional witnesses; no prose or Markdown. ' + SCHEMA + '\n' + GUIDE +
              '\n' + json.dumps(dict(execution=feedback, files=case['files'])))
    final = driver.single(label + '-final', policy['task'], prompt)
    return dict(draft=feedback, final=execution_feedback(case, final))
