"""CLI の書き出しを検証する"""

import csv
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.exc import OperationalError

from app.cli.export_experiment import main, parse_args, run, write_csv
from app.crud.repos_memory import MemoryRepos
from app.usecases.records.experiment_export import EVENT_COLUMNS, PARTICIPANT_COLUMNS, PLAN_COLUMNS, TURN_COLUMNS
from tests.db.export_fixture import repos, seeded


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.asyncio
async def test_writes_five_files_with_bom_and_jst(tmp_path, repos, seeded):
    out = tmp_path / "new"
    now = datetime(2026, 11, 4, tzinfo=ZoneInfo("Asia/Tokyo"))
    assert await run(parse_args(["--out", str(out)]), repos, now=now) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "events.csv",
        "participants.csv",
        "plans.csv",
        "summary.md",
        "turns.csv",
        "value_plans.csv",
    ]
    for name in ("participants", "turns", "plans", "events"):
        assert (out / f"{name}.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    rows = read_rows(out / "participants.csv")
    assert [r["login_id"] for r in rows] == ["EXPA0001", "EXPB0002", "EXPC0003"]
    assert rows[0]["registered_at"] == "2026-11-03 10:00:00"
    assert rows[0]["proposed_ids"] == "ACT-1;ACT-2;ACT-3"
    assert rows[2]["turns_to_first_plan"] == ""
    assert "display_name" not in rows[0]
    assert {r["plan"] for r in read_rows(out / "turns.csv")} == {"true", "false", ""}
    assert {r["saved"] for r in read_rows(out / "plans.csv")} == {"true", "false"}
    assert "2026-11-04 00:00:00 JST" in (out / "summary.md").read_text()


@pytest.mark.asyncio
async def test_multiline_and_comma_text_survives_csv(tmp_path, repos):
    user = await repos.create_user("TEST0001", "名前", "ja")
    conv = await repos.create_conversation(user.id, "旅")
    text = 'a,b\n"c";d'
    await repos.add_message(conv.id, "user", text, {})
    assert await run(parse_args(["--out", str(tmp_path)]), repos) == 0
    assert read_rows(tmp_path / "turns.csv")[0]["user_text"] == text


@pytest.mark.asyncio
async def test_empty_db_gives_headers_only(tmp_path):
    assert await run(parse_args(["--out", str(tmp_path)]), MemoryRepos()) == 0
    for name, columns in (
        ("participants", PARTICIPANT_COLUMNS),
        ("turns", TURN_COLUMNS),
        ("plans", PLAN_COLUMNS),
        ("events", EVENT_COLUMNS),
    ):
        with (tmp_path / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
            assert list(csv.reader(f)) == [list(columns)]
    assert "参加者: 0" in (tmp_path / "summary.md").read_text()


@pytest.mark.asyncio
async def test_with_names_and_filters(tmp_path, repos, seeded):
    args = parse_args(
        [
            "--out",
            str(tmp_path),
            "--with-names",
            "--ids",
            " , EXPC0003, ,",
            "--since",
            "2026-11-03",
            "--until",
            "2026-11-03",
        ]
    )
    assert await run(args, repos) == 0
    rows = read_rows(tmp_path / "participants.csv")
    assert list(rows[0])[:2] == ["login_id", "display_name"]
    assert rows[0]["login_id"] == "EXPC0003" and rows[0]["display_name"] == "C"
    summary = (tmp_path / "summary.md").read_text()
    assert "2026-11-03" in summary and "EXPC0003" in summary
    assert await run(parse_args(["--out", str(tmp_path), "--since", "2026-11-04"]), repos) == 0
    assert read_rows(tmp_path / "participants.csv") == []


@pytest.mark.asyncio
async def test_jst_date_boundaries(tmp_path):
    class RecordingRepos(MemoryRepos):
        async def list_users(self, since=None, until=None, ids=None):
            assert since == datetime(2026, 11, 3, tzinfo=ZoneInfo("Asia/Tokyo"))
            assert until == datetime(2026, 11, 4, tzinfo=ZoneInfo("Asia/Tokyo"))
            assert ids == ["A", "B"]
            return []

    assert (
        await run(
            parse_args(["--out", str(tmp_path), "--since", "2026-11-03", "--until", "2026-11-03", "--ids", " A, , B,"]),
            RecordingRepos(),
        )
        == 0
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [OSError("offline"), OperationalError("select", {}, Exception("offline"))])
async def test_db_unreachable_exits_2(tmp_path, capsys, error):
    class BrokenRepos(MemoryRepos):
        async def list_users(self, *args, **kwargs):
            raise error

    assert await run(parse_args(["--out", str(tmp_path)]), BrokenRepos()) == 2
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("DB に届きません: ")


def test_write_csv_values(tmp_path):
    path = tmp_path / "values.csv"
    write_csv(path, ["yes", "no", "missing"], [{"yes": True, "no": False, "missing": None, "extra": 1}])
    assert read_rows(path) == [{"yes": "true", "no": "false", "missing": ""}]


def test_main_initializes_before_loading(tmp_path, monkeypatch):
    from app.cli import export_experiment as cli

    calls = []
    settings = object()
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    async def init(value):
        assert value is settings
        calls.append("init")

    def get():
        assert calls == ["init"]
        calls.append("repos")
        return MemoryRepos()

    monkeypatch.setattr(cli, "init_db", init)
    monkeypatch.setattr(cli, "get_repos", get)
    assert main(["--out", str(tmp_path)]) == 0
    assert calls == ["init", "repos"]


def test_main_db_failure(tmp_path, monkeypatch, capsys):
    from app.cli import export_experiment as cli

    async def init(settings):
        raise OSError("offline")

    monkeypatch.setattr(cli, "init_db", init)
    assert main(["--out", str(tmp_path)]) == 2
    assert capsys.readouterr().err == "DB に届きません: offline\n"


@pytest.mark.parametrize("argv", [[], ["--out", "x", "--since", "bad"], ["--out", "x", "--until", "2026-02-30"]])
def test_invalid_arguments(argv):
    with pytest.raises(SystemExit) as exc:
        parse_args(argv)
    assert exc.value.code == 2


@pytest.mark.asyncio
async def test_unknown_ids_warn_once(tmp_path, repos, seeded, capsys):
    """未知の受付番号を一行で知らせる"""
    args = parse_args(["--out", str(tmp_path), "--ids", "NOPE,EXPA0001,MISSING"])
    assert await run(args, repos) == 0
    assert capsys.readouterr().err == "見つからないログイン ID: NOPE, MISSING\n"
    assert [r["login_id"] for r in read_rows(tmp_path / "participants.csv")] == ["EXPA0001"]


def test_out_existing_file_is_argument_error(tmp_path, capsys):
    """ファイルの出力先を引数エラーにする"""
    out = tmp_path / "file"
    out.write_text("keep")
    with pytest.raises(SystemExit) as exc:
        parse_args(["--out", str(out)])
    assert exc.value.code == 2
    assert capsys.readouterr().err.splitlines()[-1].endswith("--out はディレクトリを指定してください")
    assert out.read_text() == "keep"


def test_reversed_dates_are_argument_error(tmp_path, capsys):
    """登録日の逆転を引数エラーにする"""
    with pytest.raises(SystemExit) as exc:
        parse_args(["--out", str(tmp_path), "--since", "2026-11-05", "--until", "2026-11-01"])
    assert exc.value.code == 2
    assert capsys.readouterr().err.splitlines()[-1].endswith("--since は --until 以前を指定してください")
