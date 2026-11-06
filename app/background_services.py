"""Separate v0.22 worker and scheduler processes.

Run `python -m app.background_services worker|scheduler`. The API process
never executes scheduled providers when ATLAS_BACKGROUND_MODE=external.
One worker replica is recommended until provider quotas are persisted globally.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import timedelta
import logging
import os
import signal
import uuid

from sqlalchemy import or_, select

from . import job_queue, monitoring, workflows
from .database import SessionLocal
from .models import BackgroundJob, ResearchMonitor, WorkflowRun

LOG = logging.getLogger('atlas.background')


async def _heartbeat(job: dict, stopped: asyncio.Event):
    while not stopped.is_set():
        await asyncio.sleep(10)
        if stopped.is_set():
            break
        with SessionLocal() as db:
            job_queue.service_heartbeat(db, 'worker', job.get('owner', 'atlas-worker'))
            if not job_queue.heartbeat(db, job['id'], job['token']):
                stopped.set()
                return
            if job['kind'] == 'workflow':
                run = db.get(WorkflowRun, job['target_id'])
                if run is None or run.cancel_requested:
                    stopped.set()
                    return


async def execute_job(job: dict):
    stopped = asyncio.Event()
    ticker = asyncio.create_task(_heartbeat(job, stopped))
    try:
        if job['kind'] == 'workflow':
            token = workflows.WORKER_LEASE.set(job['token'])
            try:
                with SessionLocal() as db:
                    row = db.get(WorkflowRun, job['target_id'])
                    if row is None or row.status not in ('queued', 'running'):
                        return 'cancelled' if row and row.status == 'cancelled' else 'completed'
                # The executor stages findings; analyst approval remains a separate API action.
                await workflows._execute_run(job['target_id'], SessionLocal, stopped)
            finally:
                workflows.WORKER_LEASE.reset(token)
            with SessionLocal() as db:
                row = db.get(WorkflowRun, job['target_id'])
                if row and row.status == 'cancelled':
                    return 'cancelled'
            return 'completed'
        if job['kind'] == 'monitor':
            with SessionLocal() as db:
                row = db.get(ResearchMonitor, job['target_id'])
                if row is None or (job['trigger'] == 'scheduled' and (not row.enabled or os.getenv('ATLAS_MONITORING_ENABLED', '0') != '1')):
                    return 'cancelled'
                # When an expired lease is reclaimed, the previous process
                # may have died mid-provider-call. Only the new lease owner
                # may publish a check result.
                if job['attempt'] > 1 and row.status == 'running':
                    row.status = 'error'
                    row.running_since = None
                    db.commit()
            token = monitoring.WORKER_LEASE.set(job['token'])
            try:
                result = await monitoring.run_check(job['target_id'], scheduled=(job['trigger'] == 'scheduled'))
            finally:
                monitoring.WORKER_LEASE.reset(token)
            return 'completed' if result is not None else 'cancelled'
        raise ValueError('Invalid job type')
    finally:
        stopped.set()
        ticker.cancel()
        try:
            await ticker
        except asyncio.CancelledError:
            pass


async def worker(stop: asyncio.Event, *, interval=2):
    LOG.info('Atlas durable worker started')
    instance = uuid.uuid4().hex
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                job_queue.service_heartbeat(db, 'worker', instance)
                job_queue.maintenance(db)
                job = job_queue.claim(db, owner=instance)
            if job:
                try:
                    outcome = await execute_job(job)
                    with SessionLocal() as db:
                        job_queue.finish(db, job['id'], job['token'], status=outcome)
                except Exception:
                    LOG.exception('Background job execution failed (job=%s)', job['id'])
                    with SessionLocal() as db:
                        status = 'failed' if job['attempt'] >= job_queue.MAX_JOB_ATTEMPTS else 'queued'
                        job_queue.finish(db, job['id'], job['token'], status=status,
                                         error='Execution failed; inspect service logs')
                continue
        except Exception:
            LOG.exception('Worker polling failed')
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass


async def scheduler(stop: asyncio.Event, *, interval=60):
    LOG.info('Atlas scheduled monitoring coordinator started')
    instance = uuid.uuid4().hex
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                job_queue.service_heartbeat(db, 'scheduler', instance)
        except Exception:
            LOG.exception('Scheduler heartbeat failed')
        if os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1':
            try:
                with SessionLocal() as db:
                    stale = monitoring.now() - timedelta(minutes=5)
                    rows = db.scalars(select(ResearchMonitor).where(
                        ResearchMonitor.enabled.is_(True),
                        ResearchMonitor.next_due_at <= monitoring.now(),
                        or_(ResearchMonitor.status != 'running',
                            ResearchMonitor.running_since < stale))
                        .order_by(ResearchMonitor.next_due_at).limit(20)).all()
                    for row in rows:
                        job_queue.enqueue(db, project_id=row.project_id,
                                          kind='monitor', target_id=row.id, trigger='scheduled')
                    db.commit()
            except Exception:
                LOG.exception('Scheduler polling failed')
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['worker', 'scheduler'])
    args = parser.parse_args()
    # Standalone worker/scheduler processes must declare their access mode.
    # Silently defaulting to legacy would bypass user-mode job ownership checks.
    if os.getenv('ATLAS_ACCESS_MODE') not in ('legacy', 'users'):
        parser.error('Set ATLAS_ACCESS_MODE=legacy or users for background services')
    logging.basicConfig(level=logging.INFO)
    if SessionLocal.kw['bind'].dialect.name != 'postgresql' and os.getenv('ATLAS_ALLOW_SQLITE_WORKER') != '1':
        parser.error('Durable external services require PostgreSQL (SQLite allowed only for isolated tests)')
    stop = asyncio.Event()
    async def run():
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            try: loop.add_signal_handler(signum, stop.set)
            except NotImplementedError: pass
        await (worker(stop) if args.role == 'worker' else scheduler(stop))
    asyncio.run(run())


if __name__ == '__main__':
    main()
