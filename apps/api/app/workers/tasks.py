"""Background jobs. Synchronous: Celery workers do not run the API's event loop."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select

from app import storage
from app.config import get_settings
from app.db.models import AccountJob, AuditLog, ClientOperation, NutritionGoal, User
from app.db.session import sync_session
from app.workers import export
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


def export_prefix(user_id: UUID) -> str:
    return f"exports/{user_id}/"


@celery_app.task(name="forge.export_user_data")  # type: ignore[untyped-decorator]
def export_user_data(job_id: str) -> str:
    """Write the user's data as JSON to object storage and mark the job done."""
    with sync_session() as session:
        job = session.get(AccountJob, UUID(job_id))
        if job is None or job.kind != "export" or job.status not in ("queued", "running"):
            return "skipped"
        job.status = "running"
        session.commit()
        try:
            document = export.build_export(session, job.user_id)
            key = f"{export_prefix(job.user_id)}{job.id}.json"
            storage.put_object(key, export.to_json(document), "application/json")
        except Exception:
            log.exception("export job failed")
            session.rollback()
            job.status = "failed"
            job.completed_at = datetime.now(UTC)
            session.commit()
            return "failed"
        job.status = "done"
        job.result_object_key = key
        job.completed_at = datetime.now(UTC)
        session.add(
            AuditLog(
                user_id=job.user_id,
                action="export.completed",
                resource_type="account_job",
                resource_id=job.id,
            )
        )
        session.commit()
        return "done"


@celery_app.task(name="forge.purge_deleted_accounts")  # type: ignore[untyped-decorator]
def purge_deleted_accounts(now_iso: str | None = None) -> int:
    """Permanently remove accounts whose deletion grace period has ended.

    Deleting the user row cascades to everything the user owns. Audit rows are kept with
    the user reference removed. `now_iso` exists so the grace period can be tested.
    """
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    cutoff = now - timedelta(days=get_settings().account_deletion_grace_days)
    purged = 0
    with sync_session() as session:
        due = session.execute(
            select(User.id).where(User.deleted_at.is_not(None), User.deleted_at <= cutoff)
        ).scalars()
        for user_id in list(due):
            storage.delete_prefix(export_prefix(user_id))
            session.add(AuditLog(user_id=None, action="account.purged"))
            session.execute(delete(User).where(User.id == user_id))
            session.commit()
            purged += 1
    return purged


@celery_app.task(name="forge.prune_client_operations")  # type: ignore[untyped-decorator]
def prune_client_operations(now_iso: str | None = None) -> int:
    """Forget operations older than 30 days: a phone's queue never holds one that old."""
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    with sync_session() as session:
        result = session.execute(
            delete(ClientOperation).where(ClientOperation.created_at < now - timedelta(days=30))
        )
        session.commit()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def _maintenance_for_all() -> int:
    """One pass over users with an active goal. Each user is evaluated in their own session so
    one failure does not stop the rest."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.modules.nutrition.targets import latest_maintenance
    from app.science import get_science_defaults

    cfg = get_science_defaults()
    # A fresh engine: asyncio.run gives every run a new event loop, and pools are loop-bound.
    engine = create_async_engine(
        get_settings().database_url, connect_args={"options": "-c timezone=UTC"}
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    done = 0
    try:
        async with factory() as session:
            users = (
                await session.execute(
                    select(NutritionGoal.user_id)
                    .join(User, User.id == NutritionGoal.user_id)
                    .where(NutritionGoal.status == "active", User.deleted_at.is_(None))
                )
            ).scalars()
            user_ids = list(users)
        for user_id in user_ids:
            async with factory() as session:
                try:
                    await latest_maintenance(session, user_id, cfg)
                    done += 1
                except Exception:
                    log.exception("maintenance evaluation failed")
    finally:
        await engine.dispose()
    return done


@celery_app.task(name="forge.weekly_maintenance")  # type: ignore[untyped-decorator]
def weekly_maintenance() -> int:
    """Re-estimate maintenance for every active goal whose estimate is stale. A change is only
    proposed; it applies by itself only for users who turned auto-adjust on (plan decision 5)."""
    return asyncio.run(_maintenance_for_all())
