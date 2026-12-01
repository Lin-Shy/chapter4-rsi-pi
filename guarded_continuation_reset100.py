"""Operational resume guard around the unchanged, frozen carry/reset experiment."""
import ctypes
from datetime import datetime, timezone
import json
import subprocess
import sys
import threading
import time

import continuation_reset100 as study

OUT = study.OUT
INTERVAL_SECONDS = 2
MIN_PHYSICAL_GIB = 16
MIN_COMMIT_GIB = 16


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class MemoryStatus(ctypes.Structure):
    _fields_ = [('length',ctypes.c_ulong),('load',ctypes.c_ulong),
        ('total_physical',ctypes.c_ulonglong),('available_physical',ctypes.c_ulonglong),
        ('total_pagefile',ctypes.c_ulonglong),('available_pagefile',ctypes.c_ulonglong),
        ('total_virtual',ctypes.c_ulonglong),('available_virtual',ctypes.c_ulonglong),
        ('available_extended',ctypes.c_ulonglong)]


def memory():
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError('GlobalMemoryStatusEx failed')
    physical = status.available_physical / 2**30
    commit = status.available_pagefile / 2**30
    return dict(utc=timestamp(),available_physical_GiB=physical,commit_headroom_GiB=commit,
        total_physical_GiB=status.total_physical/2**30,commit_limit_GiB=status.total_pagefile/2**30,
        acceptable=physical>=MIN_PHYSICAL_GIB and commit>=MIN_COMMIT_GIB)


class Halt(RuntimeError):
    pass


class Monitor:
    def __init__(self, sampler=memory):
        self.sampler = sampler
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.thread = None
        self.stopped = False

    def stop(self, reason):
        with self.lock:
            self.stopped = True
            path = OUT/'STOP.json'
            if not path.exists():
                study.store_new(path, dict(utc=timestamp(),reason=reason,
                    automatic_restart_allowed=False,request_slots=len(list((OUT/'calls').glob('*.request.json')))))

    def sample(self, phase):
        try:
            value = self.sampler()
            value['phase'] = phase
            with self.lock:
                with (OUT/'host-monitor.jsonl').open('a',encoding='utf8') as stream:
                    stream.write(json.dumps(value)+'\n')
            if not value['acceptable']:
                self.stop('Memory below preregistered 16 GiB physical or commit-headroom threshold')
        except Exception as exc:
            self.stop('Host monitoring failed: '+type(exc).__name__)
        self.check()

    def check(self):
        if self.stopped or (OUT/'STOP.json').exists():
            raise Halt('Persistent host stop: no further dispatch or automatic restart')

    def loop(self):
        while not self.done.wait(INTERVAL_SECONDS):
            try:
                self.sample('periodic')
            except Halt:
                return

    def start(self):
        self.check()
        self.sample('startup')
        self.thread = threading.Thread(target=self.loop,daemon=True)
        self.thread.start()

    def close(self):
        self.done.set()
        if self.thread:
            self.thread.join(timeout=5)


class GuardedDriver(study.Driver):
    def __init__(self, monitor):
        super().__init__()
        self.monitor = monitor
        self.stderr = None

    def single(self, label, system, user):
        self.monitor.sample('before-request:'+label)
        existing = (OUT/'calls'/(label+'.request.json')).exists()
        try:
            if not existing and self.proc is None:
                study.require_resume()
                self.monitor.check()
                self.stderr = (OUT/'node-stderr.log').open('ab')
                self.proc = subprocess.Popen(['node','engineering_pi.mjs'],cwd=study.HOME,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.stderr,
                    text=True,encoding='utf8')
            self.monitor.check()
            result = super().single(label,system,user)
            response = OUT/'calls'/(label+'.response.json')
            value = study.read(response) if response.exists() else {}
            stderr = (OUT/'node-stderr.log').read_text(encoding='utf8',errors='replace') if (OUT/'node-stderr.log').exists() else ''
            allocation_error = any(token in stderr.lower() for token in
                ('out of memory','allocation failed','failed to allocate','fatal error','clr','bad_alloc',
                 'virtualalloc','outofmemory','not enough memory','cannot allocate memory'))
            if allocation_error or not response.exists() or value.get('hostError') or value.get('transportError') or value.get('stop')=='error':
                self.monitor.stop('Runtime/transport error or missing response; attempted slot retained')
            self.monitor.sample('after-request:'+label)
            return result
        except BaseException as exc:
            if not isinstance(exc,Halt):
                self.monitor.stop('Dispatch halted: '+type(exc).__name__)
            raise

    def close(self):
        super().close()
        if self.stderr is not None:
            self.stderr.close()
            self.stderr = None


def offline_preflight():
    study.preflight()
    before = memory()
    if not before['acceptable']:
        raise Halt('Insufficient memory for offline preflight')
    payload = dict(system='Offline preflight system',user='Offline preflight input')
    probe = subprocess.run(['node','--import','./pi_offline_transport.mjs','engineering_pi.mjs'],
        cwd=study.HOME,input=json.dumps(payload)+'\n',capture_output=True,text=True,encoding='utf8',timeout=60)
    if probe.returncode != 0 or probe.stderr.strip():
        raise RuntimeError('Offline Pi process failed; do not dispatch paid calls')
    result = json.loads(probe.stdout)
    if not (result['httpStatus']==200 and result['calls']==1 and result['stop']=='stop'
            and study.decode(result['output'])['artifact']['amount']==1):
        raise RuntimeError('Offline normal-entry response invalid')
    # Validate the real Python runtime imports under current host conditions, without model calls.
    import consistent_study
    after = memory()
    if not after['acceptable']:
        raise Halt('Insufficient memory after offline preflight')
    evidence = dict(utc=timestamp(),before=before,after=after,normal_entry='engineering_pi.mjs',
        offline_transport='pi_offline_transport.mjs',mock_fetches=1,paid_calls=0,
        real_python_runtime_imported=True,pi_session=result['session'],model=result['sent']['model'],
        max_tokens=result['sent']['max_tokens'],output_verified=True)
    study.store_new(OUT/'pi-host-preflight.json',evidence)
    bindings = {name:study.sha(study.HOME/name) for name in
        ('guarded_continuation_reset100.py','pi_offline_transport.mjs','CONTINUATION_RESET100_RESUME.md')}
    study.store_new(OUT/'resume-manifest.json',dict(plan_sha256=study.sha(OUT/'plan.json'),
        bindings=bindings,preflight_sha256=study.sha(OUT/'pi-host-preflight.json'),
        sampling_interval_seconds=INTERVAL_SECONDS,min_physical_GiB=MIN_PHYSICAL_GIB,
        min_commit_headroom_GiB=MIN_COMMIT_GIB,hard_limit=100,automatic_restart=False))
    print(json.dumps(evidence))


def require_guard_review():
    manifest = study.read(OUT/'resume-manifest.json')
    for name, digest in manifest['bindings'].items():
        if study.sha(study.HOME/name)!=digest:
            raise Halt('Guard binding changed')
    if manifest['plan_sha256']!=study.sha(OUT/'plan.json') or manifest['preflight_sha256']!=study.sha(OUT/'pi-host-preflight.json'):
        raise Halt('Guard evidence changed')
    review = study.read(OUT/'guard-independent-review.json')
    if review.get('passed') is not True or review.get('resume_manifest_sha256')!=study.sha(OUT/'resume-manifest.json'):
        raise Halt('Independent review of actual guarded entry required')
    study.require_resume()
    authorization = study.read(OUT/'resume-authorization.json')
    if authorization.get('resume_manifest_sha256')!=study.sha(OUT/'resume-manifest.json'):
        raise Halt('Authorization must bind operational guard')


def run():
    require_guard_review()
    monitor = Monitor()
    monitor.check()
    lock = OUT/'RUNNING.lock'
    with lock.open('x',encoding='utf8') as stream:
        stream.write('Guarded serial carry/reset100; no automatic restart.\n')
    driver = GuardedDriver(monitor)
    try:
        monitor.start()
        import consistent_study as runtime
        runtime.OUT = OUT
        monitor.sample('after-runtime-import')
        study.execute(study.read(OUT/'plan.json'),study.read(OUT/'source-pack.json'),driver,runtime)
        monitor.sample('completion')
    except BaseException as exc:
        monitor.stop('Run halted: '+type(exc).__name__)
        raise
    finally:
        driver.close()
        monitor.close()
        lock.unlink()


if __name__=='__main__':
    {'preflight':offline_preflight,'run':run}[sys.argv[1]]()
