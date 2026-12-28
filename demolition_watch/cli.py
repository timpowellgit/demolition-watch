"""Command line entry point.

    python3 -m demolition_watch db init
    python3 -m demolition_watch ingest              # cached snapshot if taken today
    python3 -m demolition_watch ingest --refresh    # download again
    python3 -m demolition_watch stats
"""

from __future__ import annotations

import argparse
import sys

from demolition_watch import config, config_check, db
from demolition_watch.detection import engine
from demolition_watch.detection.evaluate import evaluate
from demolition_watch.ingest import runner
from demolition_watch.notify import service as notify_service
from demolition_watch.sources import catalog, municipalities

TABLES = (
    "property",
    "property_address",
    "application",
    "property_link",
    "rental_building",
    "permit",
    "demolition_approval",
    "source_snapshot",
    "ingestion_run",
    "ingestion_error",
)


def command_db_init() -> int:
    conn = db.connect("owner")
    try:
        applied = db.migrate(conn)
    finally:
        conn.close()
    print("applied migrations:", applied or "none (already up to date)")
    return 0


def command_ingest(args: argparse.Namespace) -> int:
    sources = [args.only] if args.only else None
    if args.only and args.only not in catalog.DATASETS:
        print(f"unknown source {args.only!r}; choose from {', '.join(catalog.DATASET_ORDER)}")
        return 2
    print(f"database: {_masked_database_url(config.APP_DATABASE_URL)}")
    results = runner.run(
        sources,
        refresh=args.refresh,
        reuse_unchanged=args.reuse_unchanged,
        force=args.force,
    )
    failed = [result for result in results if result.status not in ("succeeded", "skipped")]
    return 1 if failed else 0


def command_stats() -> int:
    conn = db.connect("app")
    try:
        with conn.cursor() as cursor:
            for table in TABLES:
                cursor.execute(f"select count(*) from {table}")
                print(f"{table:<24} {cursor.fetchone()[0]:>8}")
            cursor.execute(
                "select source, status, rows_read, rows_written, finished_at "
                "from ingestion_run order by id desc limit 8"
            )
            print("\nrecent runs")
            for row in cursor.fetchall():
                print("  ", row)
            cursor.execute("select count(*) from ingestion_error")
            print(f"\nrow errors recorded: {cursor.fetchone()[0]}")
    finally:
        conn.close()
    return 0


def command_assess(args: argparse.Namespace) -> int:
    conn = db.connect("app")
    try:
        result = engine.assess(conn, limit=args.limit)
    finally:
        conn.close()
    print(f"applications assessed: {result['applications']}")
    print(f"assessments written:   {result['written']}")
    print(f"superseded:            {result['superseded']}")
    print(f"by evidence level:     {result['by_level']}")
    return 0


def command_candidates(args: argparse.Namespace) -> int:
    conn = db.connect("app")
    try:
        rows = engine.candidate_queue(conn, limit=args.limit, min_level=args.min_level)
    finally:
        conn.close()
    for row in rows:
        print(
            f"L{row['evidence_level']}  {row['address'] or '?':<34} "
            f"{row['application_number']:<22} {row['submitted_at'] or ''}"
        )
        print(f"     {row['reason']}")
    print(f"\n{len(rows)} candidates")
    return 0


def command_evaluate() -> int:
    conn = db.connect("app")
    try:
        result = evaluate(conn)
    finally:
        conn.close()
    print(f"approved demolitions:            {result['approvals']}")
    print(f"recall, evidence as of approval: {result['recall_as_of_approval']:.1%}")
    print(f"recall, today's data:            {result['recall_current_data']:.1%}")
    print(f"only detectable with later data: {result['only_detectable_with_later_data']}")
    return 0


def command_ingest_city(args: argparse.Namespace) -> int:
    if args.city not in municipalities.CITIES:
        print(f"unknown city {args.city!r}; choose from {', '.join(sorted(municipalities.CITIES))}")
        return 2
    result = runner.run_city(args.city)
    return 0 if result.status == "succeeded" else 1


def command_check(args: argparse.Namespace) -> int:
    issues = config_check.problems()
    print(config_check.describe())
    if issues:
        print("\nconfiguration problems:")
        for issue in issues:
            print(f"  - {issue}")
        return 2

    conn = db.connect("app")
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "select max(finished_at) from ingestion_run where status in ('succeeded', 'skipped')"
            )
            finished = cursor.fetchone()[0]
    finally:
        conn.close()

    if finished is None:
        print("\nno successful ingestion has ever run")
        return 1

    import datetime

    age = datetime.datetime.now(datetime.UTC) - finished
    hours = age.total_seconds() / 3600
    print(f"\nlast successful ingestion: {finished.isoformat()} ({hours:.1f} h ago)")
    if hours > args.max_age_hours:
        print(f"stale: older than {args.max_age_hours:g} hours")
        return 1
    print("fresh")
    return 0


def command_notify(args: argparse.Namespace) -> int:
    if not config.EMAIL_ENABLED:
        print("email is disabled; no notifications will be sent")
        return 0
    conn = db.connect("app")
    try:
        created = notify_service.dispatch(conn, send=not args.dry_run)
    finally:
        conn.close()
    for item in created:
        print(f"{item['kind']:<20} {item['to']:<30} {item['subject']}")
    print(f"{len(created)} notification(s){' (dry run, nothing sent)' if args.dry_run else ''}")
    return 0


def command_admin_password() -> int:
    import getpass

    from demolition_watch.web.session import hash_password

    password = getpass.getpass("New operator password: ")
    if len(password) < 12:
        print("Use at least 12 characters.")
        return 2
    if password != getpass.getpass("Repeat: "):
        print("Passwords did not match.")
        return 2
    print("\nSet this in the environment:\n")
    print(f"DW_ADMIN_PASSWORD_HASH='{hash_password(password)}'")
    return 0


def command_serve(args: argparse.Namespace) -> int:
    import uvicorn

    issues = config_check.problems()
    print(config_check.describe())
    if issues:
        print("\nrefusing to start:")
        for issue in issues:
            print(f"  - {issue}")
        return 2
    print(f"serving on http://{args.host}:{args.port}")
    uvicorn.run(
        "demolition_watch.web.app:app",
        host=args.host,
        port=args.port,
        log_level="info",
    )
    return 0


def _masked_database_url(url: str) -> str:
    if "@" in url and "//" in url:
        scheme, rest = url.split("//", 1)
        credentials, host = rest.split("@", 1)
        user = credentials.split(":", 1)[0]
        return f"{scheme}//{user}:***@{host}"
    return url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="demolition_watch")
    subparsers = parser.add_subparsers(dest="command", required=True)

    db_parser = subparsers.add_parser("db", help="database administration")
    db_parser.add_argument("action", choices=("init", "status"))

    ingest_parser = subparsers.add_parser("ingest", help="fetch and load public data")
    ingest_parser.add_argument("--refresh", action="store_true", help="download again")
    ingest_parser.add_argument("--reuse-unchanged", action="store_true",
                               help="reuse an error-free import when bytes and loader code are unchanged")
    ingest_parser.add_argument("--force", action="store_true",
                               help="download even when the City feed version is unchanged")
    ingest_parser.add_argument("--only", help="ingest a single source")

    assess_parser = subparsers.add_parser("assess", help="recompute candidate assessments")
    assess_parser.add_argument("--limit", type=int, help="only the first N applications")

    candidates_parser = subparsers.add_parser("candidates", help="ranked review queue")
    candidates_parser.add_argument("--limit", type=int, default=25)
    candidates_parser.add_argument("--min-level", type=int, default=2, choices=(1, 2, 3))

    subparsers.add_parser(
        "evaluate", help="temporal-leakage audit against the approved register"
    )

    city_parser = subparsers.add_parser(
        "ingest-city", help="ingest another municipality's development applications"
    )
    city_parser.add_argument("--city", required=True, help=", ".join(sorted(municipalities.CITIES)))

    check_parser = subparsers.add_parser(
        "check", help="validate configuration and data freshness"
    )
    check_parser.add_argument("--max-age-hours", type=float, default=36.0)

    notify_parser = subparsers.add_parser(
        "notify", help="send pending subscriber notifications"
    )
    notify_parser.add_argument("--dry-run", action="store_true")

    subparsers.add_parser(
        "admin-password", help="print a hash for DW_ADMIN_PASSWORD_HASH"
    )

    serve_parser = subparsers.add_parser("serve", help="run the public website")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)

    subparsers.add_parser("stats", help="row counts and recent runs")
    salvage_parser = subparsers.add_parser("salvage-refresh", help="refresh the public demolition permit snapshot")
    salvage_parser.add_argument("--skip-if-current", action="store_true",
                                help="skip writing when all-city permit records match the live snapshot")

    export_parser = subparsers.add_parser("export", help="build the free public static release")
    export_parser.add_argument("--output", default="dist")
    export_parser.add_argument("--since", help="only properties with an application on or after this date")
    export_parser.add_argument(
        "--allow-stale-sources",
        action="store_true",
        help="publish from the last successful import even if a newer run failed",
    )
    export_parser.add_argument("--max-age-hours", type=float, default=36)
    export_parser.add_argument("--limit", type=int, help="local preview only: limit property pages")

    args = parser.parse_args(argv)
    if args.command == "salvage-refresh":
        from demolition_watch import salvage

        snapshot = salvage.refresh(skip_if_current=args.skip_if_current)
        if snapshot is None:
            print("The current City permit dataset version is already live")
        else:
            print(f"Salvage snapshot: {len(snapshot['records'])} recent demolition permit records")
        return 0
    if args.command == "export":
        import json
        import pathlib
        from demolition_watch.web.export import export_site

        try:
            result = export_site(
                pathlib.Path(args.output),
                max_age_hours=args.max_age_hours,
                limit=args.limit,
                since=args.since,
                allow_stale=args.allow_stale_sources,
            )
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "db":
        return command_db_init() if args.action == "init" else command_stats()
    if args.command == "ingest":
        return command_ingest(args)
    if args.command == "assess":
        return command_assess(args)
    if args.command == "candidates":
        return command_candidates(args)
    if args.command == "evaluate":
        return command_evaluate()
    if args.command == "serve":
        return command_serve(args)
    if args.command == "admin-password":
        return command_admin_password()
    if args.command == "notify":
        return command_notify(args)
    if args.command == "check":
        return command_check(args)
    if args.command == "ingest-city":
        return command_ingest_city(args)
    return command_stats()


if __name__ == "__main__":
    sys.exit(main())
