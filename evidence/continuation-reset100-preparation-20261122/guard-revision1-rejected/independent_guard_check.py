"""No-network injection checks through GuardedDriver and inherited Driver.single."""
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
HOME = ROOT.parents[1]
sys.path.insert(0, str(HOME))
guard = importlib.import_module('guarded_continuation_reset100')


def main():
    results = []
    def case(name, scenario):
        with tempfile.TemporaryDirectory(prefix='c4-independent-guard-') as temporary:
            output = Path(temporary)
            (output/'calls').mkdir()
            sent = []
            payload = {'httpStatus':200,'stop':'stop','calls':1,'output':'{"artifact":{"amount":1}}'}
            line = json.dumps(payload)+'\n'
            if scenario == 'missing_response': line = ''
            if scenario == 'host_error': line = json.dumps(dict(payload, hostError='MemoryError'))+'\n'
            if scenario == 'stop_error': line = json.dumps(dict(payload, stop='error'))+'\n'
            if scenario == 'transport_error': line = json.dumps(dict(payload, transportError='ENOMEM'))+'\n'
            class Input:
                def write(self, value):
                    if scenario == 'write_memory_error': raise MemoryError('synthetic')
                    sent.append(value)
                def flush(self): pass
                def close(self): pass
            class Process:
                stdin = Input()
                stdout = io.StringIO(line*2)
                def wait(self, timeout=None): return 0
                def kill(self): pass
            def launch(*args, **kwargs):
                assert args[0] == ['node','engineering_pi.mjs']
                if scenario == 'stderr_allocation': kwargs['stderr'].write(b'allocation failed\n'); kwargs['stderr'].flush()
                if scenario == 'stderr_virtualalloc': kwargs['stderr'].write(b'VirtualAlloc returned NULL\n'); kwargs['stderr'].flush()
                return Process()
            count = 0
            def sampler():
                nonlocal count
                count += 1
                if scenario == 'sample_failure': raise OSError('synthetic')
                return {'utc':guard.timestamp(),'available_physical_GiB':48,'commit_headroom_GiB':52,
                        'acceptable': scenario != 'low_memory' and not (scenario == 'after_low' and count >= 2)}
            with patch.object(guard, 'OUT', output), patch.object(guard.study, 'OUT', output), patch.object(guard.study, 'require_resume', lambda:None), patch.object(guard.subprocess, 'Popen', launch):
                monitor = guard.Monitor(sampler=sampler)
                driver = guard.GuardedDriver(monitor)
                if scenario == 'existing_stop': monitor.stop('pre-existing stop')
                if scenario == 'background_stop':
                    monitor.stop('injected periodic sampling failure')
                first_halted = False
                try: driver.single('first','system','user')
                except (guard.Halt, MemoryError): first_halted = True
                first_count = len(sent)
                try: driver.single('second','system','user')
                except (guard.Halt, MemoryError): pass
                driver.close()
                expected_stop = scenario != 'success'
                passed = (not first_halted and len(sent)==2 and not (output/'STOP.json').exists()) if not expected_stop else (first_halted and (output/'STOP.json').exists() and len(sent)==first_count)
                if expected_stop and scenario in {'low_memory','sample_failure','existing_stop','background_stop'}:
                    passed = passed and first_count == 0
                results.append({'case':name,'passed':passed,'first_dispatches':first_count,'total_dispatches':len(sent),'persistent_stop':(output/'STOP.json').exists()})
    for scenario in ['success','low_memory','sample_failure','existing_stop','background_stop','after_low','missing_response','host_error','stop_error','stderr_allocation','write_memory_error','stderr_virtualalloc','transport_error']:
        case(scenario, scenario)
    report={'passed':all(row['passed'] for row in results),'tests':results,'actual_guarded_and_inherited_driver_used':True,'network_transport_replaced':True,'model_calls':0,'node_processes':0,'local_solver_calls':0}
    (ROOT/'independent-guard-injection.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__': main()
