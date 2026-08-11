import argparse
import asyncio
import logging
import sys
from datetime import timedelta

from app.core.config import get_settings
from app.db.session import dispose_engine, session_factory
from app.services.cleanup import cleanup_expired
from app.storage import get_scratch, get_storage, prepare_storage
from app.worker import run_worker


async def _cleanup(dry_run: bool) -> int:
    settings = get_settings()
    storage = get_storage()
    await prepare_storage(storage, get_scratch())
    try:
        async with session_factory() as session:
            report = await cleanup_expired(
                session,
                storage,
                dry_run=dry_run,
                stale_after=timedelta(seconds=settings.stale_job_timeout_seconds),
                retry_delay=timedelta(seconds=settings.job_retry_delay_seconds),
            )
    finally:
        await dispose_engine()

    prefix = "would delete" if dry_run else "deleted"
    print(
        f"{prefix} {report.workspaces_deleted} workspaces, "
        f"{report.files_deleted} files, {report.sessions_deleted} anonymous sessions, "
        f"{report.account_sessions_deleted} account sessions, "
        f"{report.uploads_discarded} abandoned uploads and marked "
        f"{report.jobs_failed} jobs failed, requeued {report.jobs_requeued} and cancelled "
        f"{report.jobs_cancelled}"
    )
    for failure in report.failures:
        print(f"failure: {failure}", file=sys.stderr)
    return 0 if report.ok else 1


async def _worker(once: bool) -> int:
    storage = get_storage()
    await prepare_storage(storage, get_scratch())
    try:
        await run_worker(session_factory, storage, get_settings(), once=once)
    finally:
        await dispose_engine()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mediaflow", description="MediaFlow maintenance commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    cleanup = subparsers.add_parser(
        "cleanup", help="delete expired workspaces, files and anonymous sessions"
    )
    cleanup.add_argument("--dry-run", action="store_true", help="report without deleting anything")
    worker = subparsers.add_parser("worker", help="process durable conversion jobs")
    worker.add_argument("--once", action="store_true", help="stop after the queue becomes empty")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    get_settings()

    if args.command == "cleanup":
        return asyncio.run(_cleanup(args.dry_run))
    if args.command == "worker":
        return asyncio.run(_worker(args.once))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
