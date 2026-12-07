"""Bounded, in-process generation jobs.

Single-worker execution is deliberate: the V14 engine materializes input rows and
must not claim safe parallel CPU-heavy processing.  Workers are lost on restart,
while completed artifacts remain under their original session until TTL cleanup.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import psutil


class CancelledGeneration(Exception):
    pass


class ResourceLimitExceeded(Exception):
    pass


@dataclass
class GenerationJob:
    id: str
    session: str
    created: float = field(default_factory=time.time)
    state: str = 'queued'
    stage: str = 'queued'
    processed: int = 0
    total: int = 0
    error: str | None = None
    result: dict | None = None
    completed: float | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    def public(self):
        return {'id':self.id,'status':self.state,'stage':self.stage,'processed':self.processed,
                'total':self.total,'cancel_requested':self.cancel_event.is_set(),
                'error':self.error,'results':self.result, 'created_at':self.created}


class ResourceBudget:
    """Cooperative budget checks; not a hard OS resource sandbox."""
    def __init__(self, job, update):
        self.job=job
        self.update=update
        self.started=time.monotonic()
        self.cpu_started=time.process_time()
        self.max_seconds=max(1,int(os.getenv('MAX_GENERATION_SECONDS','180')))
        self.max_cpu=max(1,int(os.getenv('MAX_GENERATION_CPU_SECONDS','160')))
        self.max_rss=max(64,int(os.getenv('MAX_GENERATION_RSS_MB','2300')))*1024*1024
        self.proc=psutil.Process(os.getpid())

    def check(self, stage='processing', processed=0, total=0):
        self.update(self.job,stage,processed,total)
        if self.job.cancel_event.is_set():
            raise CancelledGeneration('La generación se canceló. No se publicó una nueva base de datos.')
        if time.monotonic()-self.started > self.max_seconds:
            raise ResourceLimitExceeded('La generación superó el tiempo permitido. No se publicó una nueva base de datos.')
        if time.process_time()-self.cpu_started > self.max_cpu:
            raise ResourceLimitExceeded('La generación superó el presupuesto de CPU. No se publicó una nueva base de datos.')
        if self.proc.memory_info().rss > self.max_rss:
            raise ResourceLimitExceeded('La generación superó el límite de memoria del proceso. No se publicó una nueva base de datos.')


class GenerationManager:
    def __init__(self):
        self.lock=threading.RLock()
        self.jobs={}
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='sqlite-generation')

    def _prune(self):
        now=time.time()
        for key,job in list(self.jobs.items()):
            if job.completed is not None and now-job.completed>7200:
                self.jobs.pop(key,None)

    def active(self, session):
        with self.lock:
            return any(j.session==session and j.state in ('queued','running') for j in self.jobs.values())

    def at_capacity(self):
        with self.lock:
            return sum(j.state in ('queued','running') for j in self.jobs.values())>=int(os.getenv('MAX_PENDING_GENERATIONS','3'))

    def status(self, session,job_id):
        with self.lock:
            job=self.jobs.get(job_id)
            if job is None or job.session!=session:return None
            return job.public()

    def update(self,job,stage,processed=0,total=0):
        with self.lock:
            job.stage=stage;job.processed=int(processed);job.total=int(total)

    def submit(self,session,worker):
        with self.lock:
            self._prune()
            if self.active(session):raise ValueError('Ya existe una generación en curso para esta sesión.')
            if sum(j.state in ('queued','running') for j in self.jobs.values())>=int(os.getenv('MAX_PENDING_GENERATIONS','3')):
                raise OverflowError('El servidor alcanzó el máximo de generaciones pendientes. Inténtalo más tarde.')
            job=GenerationJob(id=str(uuid.uuid4()),session=session)
            self.jobs[job.id]=job
            self.pool.submit(self._run,job,worker)
            return job.public()

    def _run(self,job,worker):
        with self.lock:
            job.state='running';job.stage='starting'
        try:
            budget=ResourceBudget(job,self.update)
            budget.check('starting')
            result=worker(budget.check)
            # Once artifacts have been published, report completed regardless
            # of a late cancel request; do not claim a rollback that did not happen.
            with self.lock:
                job.result=result['results'];job.state='completed';job.stage='completed'
        except CancelledGeneration as exc:
            with self.lock:
                job.state='cancelled';job.stage='cancelled';job.error=str(exc)
        except (ResourceLimitExceeded,ValueError) as exc:
            with self.lock:
                job.state='failed';job.stage='failed';job.error=str(exc)
        except Exception:
            # Never include cell contents, SQL or exception details in a public status.
            with self.lock:
                job.state='failed';job.stage='failed';job.error='No se pudo finalizar la generación. Revisa los registros técnicos del servidor.'
        finally:
            with self.lock:job.completed=time.time()

    def cancel(self,session,job_id):
        with self.lock:
            job=self.jobs.get(job_id)
            if job is None or job.session!=session:return None
            if job.state in ('queued','running'):
                job.cancel_event.set()
            return job.public()


jobs=GenerationManager()
