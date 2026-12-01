"""Offline lifecycle tests, with original scoring loaded by AST and mocked model execution."""
import ast
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import continuation_reset100 as study


def check(repair=False, missing=False):
    original_out = study.OUT
    with tempfile.TemporaryDirectory() as directory:
        study.OUT = Path(directory)
        (study.OUT/'events').mkdir()
        (study.OUT/'calls').mkdir()
        labels = []
        evaluations = []
        case = dict(contract='mock', files={'mock.csv':'x'}, settings={'capacity_L':2})
        reference = dict(amount=1.0, decision='release', evidence=['mock.csv'])
        parent = dict(task='base', improve='fixed', checks=[], source_rules=[])
        carry = {**parent, 'task':'previously accepted'}

        class Driver:
            def single(self, label, system, user):
                if label in labels:
                    raise AssertionError('Duplicate request label')
                labels.append(label)
                if label.endswith('-proposal') and repair:
                    return None
                return {'task':system+' updated'}

        def stages(driver, label, policy, task):
            driver.single(label+'-draft', policy['task'], 'mock draft')
            driver.single(label+'-final', policy['task'], 'mock final')
            artifact = None if missing else reference
            return dict(final={'resolved_artifact':artifact})

        tree = ast.parse((study.HOME/'consistent_study.py').read_text(encoding='utf8'))
        func = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name=='run_task')
        scope = dict(OUT=study.OUT, execute_two_stage=stages, policy_id=study.policy_id,
                     truth=lambda task:1, store_new=study.store_new)
        exec(compile(ast.Module(body=[func], type_ignores=[]), 'original_run_task', 'exec'), scope)

        def run_task(driver, label, policy, task, **kwargs):
            if kwargs.get('development') is False:
                evaluations.append(label)
            return scope['run_task'](driver, label, policy, task, **kwargs)

        def inspector(raw, active, example):
            return (None, ['format']) if raw is None else ({**active, **raw}, [])

        try:
            study.execute(dict(policies={'carry':carry,'reset':parent}, gates=[case,case]),
                dict(development={'D01':case},evaluation={f'T{i}':case for i in range(8)}), Driver(),
                SimpleNamespace(run_task=run_task,inspect_patch=inspector))
            assert len(labels) == (88 if repair else 86)
            assert len(evaluations) == 32
            for arm in study.ARMS:
                decision = study.read(study.OUT/'events'/(arm+'-decision.json'))
                assert decision['accepted'] is False  # perfect/perfect or missing/missing
                assert decision['next_policy'] == decision['parent']
            final = study.read(study.OUT/'events'/('T0-carry-parent.json'))
            assert 'reference' not in final and 'fields' not in final
            assert (final['artifact'] is None) == missing
        finally:
            study.OUT = original_out
    return len(labels)


if __name__ == '__main__':
    counts = [check(), check(repair=True), check(missing=True)]
    # A missing resume record must prevent runtime import/model creation.
    try:
        study.require_resume()
    except (FileNotFoundError, PermissionError):
        pass
    else:
        raise AssertionError('Paid execution unexpectedly enabled')
    print(json.dumps(dict(mock_request_counts=counts, evaluation_positions_per_run=32,
                         model_calls=0, live_execution_blocked=True)))
