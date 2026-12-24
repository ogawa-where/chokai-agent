"""実験記録の引数解釈と書き出し（設計書 2026-10-18 §3.1/§3.3）。"""
from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.exc import DBAPIError

from app.core.settings import get_settings
from app.core.startup import Repos, get_repos, init_db
from app.usecases import experiment_export as export

JST = ZoneInfo("Asia/Tokyo")
# 書き出しは人が動かす CLI なので、DB まわりの失敗は種類を問わず 1 行のエラーにする（API の DB_ERRORS より広い）
DB_ERRORS = (DBAPIError, OSError)


def parse_args(argv: list[str]) -> argparse.Namespace:
    """JST の登録日と出力先を受け取る（設計書 2026-10-18 §3.1）。"""
    parser = argparse.ArgumentParser(description="実験の記録を CSV に書き出す")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--since", type=date.fromisoformat)
    parser.add_argument("--until", type=date.fromisoformat)
    parser.add_argument("--ids")
    parser.add_argument("--with-names", action="store_true")
    args = parser.parse_args(argv)
    if args.until == date.max:
        parser.error("--until は 9999-12-30 以前を指定してください")
    if args.out.exists() and not args.out.is_dir():
        parser.error('--out はディレクトリを指定してください')
    if args.since and args.until and args.since > args.until:
        parser.error('--since は --until 以前を指定してください')
    return args


def safe_csv_cell(value: object) -> object:
    """表計算で数式になる文字列だけを無害化する。"""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\n", "\r")):
        return "'" + value
    return value


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, object]]) -> None:
    """BOM・改行を保ち、真偽値と空値を整える（設計書 2026-10-18 §3.1/§3.3）。"""
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: ("true" if value else "false") if isinstance(value, bool)
                else "" if value is None else safe_csv_cell(value)
                for key, value in row.items()
            })


def _db_error(error: Exception) -> int:
    """DB の失敗を必ず1行にする（設計書 2026-10-18 §3.1）。"""
    print("DB に届きません: " + " ".join(str(error).splitlines()), file=sys.stderr)
    return 2


async def run(args: argparse.Namespace, repos: Repos, *, now: datetime | None = None) -> int:
    """参加者を読み、空でも5ファイルを書く（設計書 2026-10-18 §3.1/§3.3）。"""
    since = datetime.combine(args.since, time.min, JST) if args.since else None
    until = datetime.combine(args.until + timedelta(days=1), time.min, JST) if args.until else None
    ids = [item.strip() for item in args.ids.split(",") if item.strip()] if args.ids is not None else None
    try:
        participants = await export.load_participants(repos, since, until, ids)
    except DB_ERRORS as error:
        return _db_error(error)
    if ids is not None:
        found = {d.user.login_id for d in participants}
        missing = list(dict.fromkeys(item for item in ids if item not in found))
        if missing:
            print('見つからないログイン ID: ' + ', '.join(missing), file=sys.stderr)
    args.out.mkdir(parents=True, exist_ok=True)
    rows = [export.participant_row(d, args.with_names) for d in participants]
    write_csv(args.out / "participants.csv", export.participant_columns(args.with_names), rows)
    for filename, columns, build in (
        ("turns.csv", export.TURN_COLUMNS, export.turn_rows),
        ("plans.csv", export.PLAN_COLUMNS, export.plan_rows),
        ("events.csv", export.EVENT_COLUMNS, export.event_rows),
        ("value_plans.csv", export.VALUE_PLAN_COLUMNS, export.value_plan_rows),
    ):
        write_csv(args.out / filename, columns, (row for d in participants for row in build(d)))
    filters = {}
    for name in ("since", "until", "ids"):
        value = getattr(args, name)
        if value is not None:
            filters[name] = str(value)
    if args.with_names:
        filters["with_names"] = "true"
    (args.out / "summary.md").write_text(
        export.summary_markdown(rows, generated_at=now or datetime.now(JST), filters=filters),
        encoding="utf-8-sig",
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """設定と DB を初期化して実行する（設計書 2026-10-18 §3.1/§3.3）。"""
    args = parse_args(argv if argv is not None else sys.argv[1:])

    async def execute() -> int:
        try:
            settings = get_settings()
            await init_db(settings)
            repos = get_repos()
        except DB_ERRORS as error:
            return _db_error(error)
        return await run(args, repos)

    return asyncio.run(execute())


if __name__ == "__main__":
    raise SystemExit(main())
