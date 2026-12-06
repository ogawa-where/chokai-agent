# 移行の運用規則

## 実施する前

- 移行は実験の合間に行います。参加者が操作している間には配備・backendの再起動をしません。
- 追加する移行の目的、対象の表・列、残すデータ、失敗時の回復手順をレビューに書きます。適用済みの移行は書き換えず、新しいrevisionを足します。
- 作業を始める前と、本番に適用する直前に、リポジトリのルートで `make db-backup` を実行します。本番用の指定は既存の運用手順どおり `PROD=1 make db-backup` です。終了コードと出力ファイルを確認し、バックアップを確保してから進めます。定義は `Makefile` の db-backup、運用は [23_operations.md](23_operations.md) を参照します。
- PostgreSQL 16を対象にします。`compose.yaml` のpostgresは `postgres:16` です。新しい版だけの構文を使いません。
- 起動だけでも移行されることを前提に配備します。`backend/app/main.py` のlifespanは `init_db` を呼び、`backend/app/core/startup.py` は `alembic upgrade head` 相当の処理を別スレッドで実行してからReposを作ります。移行の失敗はbackendの起動を止めます。

## 書き方

- 新しい移行は `from __future__ import annotations`、ダブルクォート、`def upgrade() -> None` と `def downgrade() -> None` に統一します。コメントは日本語にします。revision、down_revision、branch_labels、depends_on を明記し、先行revisionを確かめます。
- downgradeで表・列・研究記録を削除しません。データを失わず戻せない変更は、downgradeで理由つきの例外を出して止めます。空のpassで戻ったことにもしません。修正は新しい移行で前に進めます。既存0001〜0004のdowngradeには削除があるため、これを手本に実行しません。
- 通常のDDLの前には `SET LOCAL lock_timeout = '5s'` を設定します。5秒はこの運用の例であり、公式の推奨値ではありません。ロック待ちで失敗したら、実験を再開する前に原因と適用状態を確認して再試行します。
- SET LOCALは現在のトランザクションの終わりまで有効です。現在の `backend/alembic/env.py` は `transaction_per_migration` を指定せず、複数revisionを同じトランザクションで実行します。後続revisionにも設定が及ぶため、各移行で必要な値を明示します。[PostgreSQL 16のSET](https://www.postgresql.org/docs/16/sql-set.html)を参照します。
- 大きな既存表の索引追加はCONCURRENTLYを使います。トランザクション内では実行できないため、専用revisionの `op.get_context().autocommit_block()` 内に置きます。このブロックに入ると直前のトランザクションは無条件にコミットされます。まとめて全体を巻き戻せると考えず、前後に別の変更を混ぜません。Alembicはこの場合 `transaction_per_migration` を推奨していますが、現在のenv.pyでは未設定です。使用する変更のレビューで実行境界を別途確認します。
- autocommit中はSET LOCALのタイムアウトを引き継げません。必要なlock_timeoutはブロック内で通常のSETにより設定し、finallyでRESETします。失敗後はINVALIDな索引が残っていないか、次の運用作業として確認し、再作成の手順を決めます。IF NOT EXISTSだけで成功扱いにしません。[PostgreSQL 16のCREATE INDEX](https://www.postgresql.org/docs/16/sql-createindex.html)、[Alembicのautocommit_block](https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.migration.MigrationContext.autocommit_block)を参照します。
- CHECKは名前を付け、NOT VALIDで追加してから、別revision・別の適用段階でVALIDATEします。NOT VALIDでも新規の書き込みは直ちに検査されます。実験の合間に既存値と全書き込み経路を確認し、許す値の漏れをなくします。増え続けるevents.kindには固定一覧のCHECKを付けません。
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
