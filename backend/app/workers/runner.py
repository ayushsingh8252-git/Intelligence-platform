"""Durable background worker.

* Claims jobs from Postgres with FOR UPDATE SKIP LOCKED (safe with many workers).
* Heartbeats running jobs; jobs whose worker died are re-queued (investigations resume from agent checkpoints).
* Runs the monitoring scheduler (repeat investigations).
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import sys
from datetime import timedelta

from sqlalchemy import select, text, update

from app.core.config import settings
from app.core.db import SessionLocal, utcnow
from app.models import Investigation, Job, ScheduledJob, WorkerHeartbeat

log = logging.getLogger("worker")
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
STALE_AFTER = timedelta(minutes=3)


async def enqueue(kind: str, ref_id: str, workspace_id: str | None = None, max_attempts: int = 2) -> str:
    async with SessionLocal() as db:
        job = Job(kind=kind, ref_id=ref_id, workspace_id=workspace_id, max_attempts=max_attempts)
        db.add(job)
        await db.commit()
        return job.id


async def _claim() -> Job | None:
    async with SessionLocal() as db:
        row = (await db.execute(text(
            """UPDATE jobs SET status='running', locked_by=:w, locked_at=now(), heartbeat_at=now(), attempts=attempts+1
               WHERE id = (SELECT id FROM jobs WHERE status='queued' AND run_after <= now()
                           ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING id"""), {"w": WORKER_ID})).first()
        await db.commit()
        if not row:
            return None
        return await db.get(Job, row[0])


async def _heartbeat_job(job_id: str, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with SessionLocal() as db:
                await db.execute(update(Job).where(Job.id == job_id).values(heartbeat_at=utcnow()))
                await db.commit()
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=20)
        except asyncio.TimeoutError:
            pass


async def _run_job(job: Job) -> None:
    from app.agents.orchestrator import run_investigation
    from app.reports.service import render_proposal_pdf, render_report_pdf
    from app.visibility.service import run_visibility

    stop = asyncio.Event()
    hb = asyncio.create_task(_heartbeat_job(job.id, stop))
    status, error = "done", None
    try:
        if job.kind == "investigation":
            res = await run_investigation(job.ref_id)
            if res == "failed":
                status, error = "failed", "investigation failed (see events)"
        elif job.kind == "visibility_run":
            await run_visibility(job.ref_id)
        elif job.kind == "report_pdf":
            await render_report_pdf(job.ref_id)
        elif job.kind == "proposal_pdf":
            await render_proposal_pdf(job.ref_id)
        else:
            status, error = "failed", f"unknown job kind {job.kind}"
    except Exception as e:
        log.exception("job %s failed", job.id)
        status, error = "failed", f"{type(e).__name__}: {str(e)[:500]}"
    finally:
        stop.set()
        await hb
        async with SessionLocal() as db:
            await db.execute(update(Job).where(Job.id == job.id).values(status=status, error=error, finished_at=utcnow()))
            await db.commit()


async def _recover_stale() -> None:
    cutoff = utcnow() - STALE_AFTER
    async with SessionLocal() as db:
        stale = (await db.scalars(select(Job).where(Job.status == "running", Job.heartbeat_at < cutoff))).all()
        for j in stale:
            if j.attempts < j.max_attempts:
                j.status, j.locked_by, j.error = "queued", None, "re-queued after worker heartbeat timeout"
                log.warning("re-queued stale job %s", j.id)
            else:
                j.status, j.error, j.finished_at = "failed", "worker heartbeat lost; max attempts reached", utcnow()
                if j.kind == "investigation":
                    await db.execute(update(Investigation).where(Investigation.id == j.ref_id).values(
                        status="failed", error="Worker stopped unexpectedly and retries were exhausted."))
        await db.commit()


async def _scheduler_tick() -> None:
    from app.api.routes.investigations import clone_investigation
    async with SessionLocal() as db:
        due = (await db.scalars(select(ScheduledJob).where(ScheduledJob.active.is_(True), ScheduledJob.next_run_at <= utcnow())
                                .with_for_update(skip_locked=True))).all()
        for sj in due:
            try:
                new_id = await clone_investigation(db, sj.template_investigation_id, schedule_id=sj.id)
                sj.last_run_at, sj.last_investigation_id = utcnow(), new_id
                sj.next_run_at = utcnow() + timedelta(days=sj.interval_days)
                await db.commit()
                await enqueue("investigation", new_id, sj.workspace_id)
                log.info("scheduled investigation %s created from schedule %s", new_id, sj.id)
            except Exception:
                log.exception("schedule %s failed", sj.id)
                await db.rollback()


async def _worker_heartbeat(active: int) -> None:
    async with SessionLocal() as db:
        hb = await db.get(WorkerHeartbeat, WORKER_ID)
        if hb is None:
            db.add(WorkerHeartbeat(worker_id=WORKER_ID, info={"pid": os.getpid(), "concurrency": settings.worker_concurrency}))
        else:
            hb.last_seen = utcnow()
            hb.info = {**(hb.info or {}), "active_jobs": active}
        await db.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log.info("worker %s starting (concurrency %s)", WORKER_ID, settings.worker_concurrency)
    running: set[asyncio.Task] = set()
    tick = 0
    while True:
        try:
            if tick % 15 == 0:
                await _recover_stale()
                await _scheduler_tick()
            await _worker_heartbeat(len(running))
            while len(running) < settings.worker_concurrency:
                job = await _claim()
                if not job:
                    break
                log.info("claimed job %s (%s %s, attempt %s)", job.id, job.kind, job.ref_id, job.attempts)
                t = asyncio.create_task(_run_job(job))
                running.add(t)
                t.add_done_callback(running.discard)
        except Exception:
            log.exception("worker loop error")
        tick += 1
        await asyncio.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())
