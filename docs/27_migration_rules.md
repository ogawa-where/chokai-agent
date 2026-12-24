# 移行の運用規則

## 実施する前

- 移行は実験の合間に行います。参加者が操作している間には配備・backendの再起動をしません。
- 追加する移行の目的、対象の表・列、残すデータ、失敗時の回復手順をレビューに書きます。適用済みの移行は書き換えず、新しいrevisionを足します。
- 作業を始める前と、本番に適用する直前に、リポジトリのルートで `make db-backup` を実行します。本番用の指定は既存の運用手順どおり `PROD=1 make db-backup` です。終了コードと出力ファイルを確認し、バックアップを確保してから進めます。定義は `Makefile` の db-backup、運用は [23_operations.md](23_operations.md) を参照します。
- PostgreSQL 16を対象にします。`compose.yaml` のpostgresは `postgres:16` です。新しい版だけの構文を使いません。
- 起動だけでも移行されることを前提に配備します。`backend/app/main.py` のlifespanは `init_db` を呼び、`backend/app/core/startup.py` は `alembic upgrade head` 相当の処理を別スレッドで実行してからReposを作ります。移行の失敗はbackendの起動を止めます。

## 書き方

- 新しい移行は `from __future__ import annotations`、ダブルクォート、`def upgrade() -> None` と `def downgrade() -> None` に統一します。コメントは日本語にします。revision、down_revision、branch_labels、depends_on を明記し、先行revisionを確かめます。
- downgradeで表・列・研究記録を削除しません。データを失わず戻せない変更は、downgradeで理由つきの例外を出して止めます。空のpassで戻ったことにもしません。修正は新しい移行で前に進めます。既存0001〜0004のdowngradeには表・列の削除があるため、これを手本に実行しません。
- 通常のDDLの前には `SET LOCAL lock_timeout = '5s'` を設定します。5秒はこの運用の例であり、公式の推奨値ではありません。ロック待ちで失敗したら、実験を再開する前に原因と適用状態を確認して再試行します。
- SET LOCALは現在のトランザクションの終わりまで有効です。現在の `backend/alembic/env.py` は `transaction_per_migration` を指定せず、複数revisionを同じトランザクションで実行します。後続revisionにも設定が及ぶため、各移行で必要な値を明示します。[PostgreSQL 16のSET](https://www.postgresql.org/docs/16/sql-set.html)を参照します。
- 大きな既存表の索引追加はCONCURRENTLYを使います。トランザクション内では実行できないため、専用revisionの `op.get_context().autocommit_block()` 内に置きます。このブロックに入ると直前のトランザクションは無条件にコミットされます。まとめて全体を巻き戻せると考えず、前後に別の変更を混ぜません。Alembicはこの場合 `transaction_per_migration` を推奨していますが、現在のenv.pyでは未設定です。使用する変更のレビューで実行境界を別途確認します。
- autocommit中はSET LOCALのタイムアウトを引き継げません。必要なlock_timeoutはブロック内で通常のSETにより設定し、finallyでRESETします。失敗後はINVALIDな索引が残っていないか、次の運用作業として確認し、再作成の手順を決めます。IF NOT EXISTSだけで成功扱いにしません。[PostgreSQL 16のCREATE INDEX](https://www.postgresql.org/docs/16/sql-createindex.html)、[Alembicのautocommit_block](https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.migration.MigrationContext.autocommit_block)を参照します。
- CHECKは名前を付け、NOT VALIDで追加してから、別revision・別の適用段階でVALIDATEします（小さい表の現行の 0005 は例外で、下記のとおり 1 本にしています）。NOT VALIDでも新規の書き込みは直ちに検査されます。実験の合間に既存値と全書き込み経路を確認し、許す値の漏れをなくします。増え続けるevents.kindには固定一覧のCHECKを付けません。
- 制約・索引の名前は `backend/app/crud/models.py` の `naming_convention` が決めます（主キー `<表>_pkey`、外部キー `<表>_<列>_fkey`、索引 `ix_<表>_<列>`、一意制約 `uq_<表>_<列>`、CHECK `ck_<表>_<名前>`）。移行は alembic がこの規則を通すので、CHECK・制約名は `op.f("ck_users_role_valid")` のように完全な名前を `op.f()` で包んで渡します（規則が二重に付かないように）。models.py に足した制約・索引は、移行にも同じ名前・同じ条件で足し、`tests/test_schema_migrations.py` に照合を足します。
- 現行の 0005 は CHECK を既存行の検査つきで足します（NOT VALID と VALIDATE に分けていません）。起動時の `upgrade head` は 1 本のトランザクションで流すので、分けても ADD CONSTRAINT が取る強いロックはコミットまで残り、VALIDATE の間も表への読み書きは待たされるためです。表が小さいこと（本番で最大 768 行）と、追加前に実データで違反が 0 件であることを確かめたことが前提です。大きな表や違反の恐れがある制約では、NOT VALID で足す移行だけを先に配備し、別の機会に VALIDATE の移行を配備します（そのときは `transaction_per_migration` を指定するか、別々の `upgrade` として流します）。
- 失敗の仕方（使い捨て PostgreSQL 16 で確認、2026-12-08）: 違反する行があると `check constraint "ck_..." of relation "..." is violated by some row` で `alembic upgrade head` が失敗し、1 本のトランザクションなので 0005 以降が全部巻き戻って DB は 0004 のまま（`alembic_version` も 0004、制約も索引も残らない）。backend は起動しません。ロック待ちが 5 秒を超えると `canceling statement due to lock timeout` で同じように巻き戻ります。
- `audit/idempotency` ブランチ（ローカル）には自前の 0005 があり、これを取り込むと移行の番号が現在の 0005・0006 と重複します。取り込むときに番号と `down_revision` を付け替えます（0006 の索引は、そのブランチの索引移行を取り込んだものです）。
- `DuplicateTurn`（0006 の一意索引 `uq_messages_client_turn` の違反を `add_message` が変換する例外）は、`usecases/turn_prep.py` が `meta.turn_scope`（利用者の id）を書くので到達します。`TurnAlreadySent` に変え、routers の対応表で 409 `turn_already_sent` にします。移行は 0006 のままで、0007 は要りません。
- 列は原則としてNULL可・既定値なしで追加します。必須化する場合は、別段階で既存行を少量ずつ埋め、`CHECK (列 IS NOT NULL) NOT VALID`、VALIDATE、SET NOT NULLの順で進めます。有効なCHECKによってSET NOT NULL時の走査を省けます。CHECKの削除は同じALTER TABLEにまとめません。
- PostgreSQL 16では非揮発の既定値つきの列追加で表全体の書き換えを避けられますが、ロックは必要です。揮発する既定値や型変更は別に検討します。新旧のコードが共存できる形で列を足し、名前変更・型変更・大量の書き換えを一度に行いません。[PostgreSQL 16のALTER TABLE](https://www.postgresql.org/docs/16/sql-altertable.html)を参照します。

## 短い例

以下は新しい移行を書くときの部分例です。現行スキーマに変更を要求するものではありません。通常のDDL、CHECKの検証、索引追加はそれぞれ分けます。

```python
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision等は実際の履歴に合わせて明記します。
def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("messages", sa.Column("research_note", sa.Text(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("研究記録を残すため列を削除しません。修正移行で対応してください")
```

CHECKを使う場合の2段階です。例のrevision番号は実際に採番し、それぞれの適用を分けます。

```python
# 第1段階のupgrade内（SET LOCALの後）です。
op.create_check_constraint(
    "ck_plan_snapshots_proposal_no_positive",
    "plan_snapshots",
    "proposal_no > 0",
    postgresql_not_valid=True,
)
# 第2段階の別revisionのupgrade内（SET LOCALの後）です。
op.execute(
    "ALTER TABLE plan_snapshots "
    "VALIDATE CONSTRAINT ck_plan_snapshots_proposal_no_positive"
)
```

既存表に索引を足す専用revisionのupgrade内の例です。

```python
with op.get_context().autocommit_block():
    op.execute("SET lock_timeout = '5s'")
    try:
        op.create_index(
            "ix_events_conversation_id", "events", ["conversation_id"],
            postgresql_concurrently=True,
        )
    finally:
        op.execute("RESET lock_timeout")
```

## 適用と記録

- 配備前に差分と生成SQLをレビューし、隔離した検証用環境で適用・失敗時の回復を確かめます。本番で初めて試しません。
- 適用はバックアップ後、実験の合間に行い、完了revision、時刻、結果、データへの影響を運用記録に残します。起動失敗時は繰り返し再起動する前に、コミット済みの段階と未完了の段階を確かめます。
- 記録が読めることとbackendの起動を確かめてから実験を再開します。復元は既存データを消す操作なので、自動の巻き戻しとして実行しません。必要な場合は既存の復元手順で対象のバックアップを確認します。
