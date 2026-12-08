"""永続化の口（crud層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

行の dataclass（UserRow・AdminUserRow・SessionRow・ConversationRow・ConversationItemRow・MessageRow・SnapshotRow・
SavedPlanRow・EventRow）と、PostgreSQL 実装（repos_pg.py）・in-memory 実装（repos_memory.py）が共に満たす
Repos の Protocol を定める。全メソッドは async。この層は LLM・上位層を一切知らない（標準ライブラリのみ）。

Protocol・2 実装のメソッドは、users・sessions・preferences・conversations・messages・snapshots・saved plans・
events・settings・実験データの書き出しの順に同じ節で並べる（新しいメソッドも該当の節へ足す）。
"""
from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

# プランの案内として会話に入れる発話の meta["kind"]。usecases/plan_action.py はここから import する
# （層の向きは usecases → crud）。利用者の質問ではないため、取り下げの対象にしない
PLAN_NOTE_KIND = "plan_note"



class DuplicateTurn(Exception):
    """同じ client_turn_id・turn_scope の利用者の発話がすでに保存されている（add_message が出す）。

    usecases/turn_prep.py が TurnAlreadySent（409 turn_already_sent）に変える。docs/27 を参照。
    """


# users.role の取りうる値（DB の CHECK 制約 ck_users_role_valid と同じ）
Role = Literal["admin", "member"]


@dataclass(frozen=True)
class UserRow:
    id: int
    login_id: str
    display_name: str
    lang: str
    created_at: datetime
    role: Role = "member"


@dataclass(frozen=True)
class AdminUserRow:
    id: int
    login_id: str
    display_name: str
    role: Role
    created_at: datetime
    last_active_at: datetime | None
    conversation_count: int


@dataclass(frozen=True)
class SessionRow:
    token: str
    user_id: int
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    is_admin: bool = False


@dataclass(frozen=True)
class ConversationRow:
    id: int
    user_id: int
    started_at: datetime
    last_at: datetime
    title: str
    pinned: bool = False
    title_source: str = "temporary"
    deleted_at: datetime | None = None


@dataclass(frozen=True)
class ConversationItemRow:
    """一覧用。発話のある会話だけ。"""
    id: int
    title: str
    started_at: datetime
    last_at: datetime
    has_plan: bool
    pinned: bool = False


@dataclass(frozen=True)
class MessageRow:
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime
    meta: dict


@dataclass(frozen=True)
class SnapshotRow:
    id: int
    conversation_id: int
    seq: int
    created_at: datetime
    payload: dict
    state: dict
    action: dict | None
    trigger: str
    undo_of: int | None
    proposal_no: int = 1


@dataclass(frozen=True)
class SavedPlanRow:
    id: int
    user_id: int
    conversation_id: int
    snapshot_id: int
    saved_at: datetime
    title: str
    deleted_at: datetime | None
    content_hash: str


@dataclass(frozen=True)
class EventRow:
    """実験データのイベント行（設計書 2026-10-18 §3.3）。"""

    id: int
    user_id: int
    conversation_id: int | None
    kind: str
    data: dict
    created_at: datetime


class Repos(Protocol):
    # --- transaction（まとまった保存） ---
    def transaction(self) -> AbstractAsyncContextManager[Repos]:
        """`async with repos.transaction() as tx:` の中の tx の書き込みを 1 つにまとめる。

        ブロックが例外で終わると、中の書き込みはすべて取り消される（PgRepos は実際のトランザクション、
        MemoryRepos は元の状態へ戻す）。中の個々のメソッドが失敗して呼び出し側が except で握ったとき、
        その 1 回の書き込みだけが取り消され、残りは続けられる（event_log.add_event_quietly が巻き添えにしない）。
        ブロックの中で LLM の呼び出しなど長い待ちをしない（トランザクションが開いたままになる）。
        ブロックの中の並行実行（asyncio.gather）はしない。ブロックの中では必ず tx を使い、外側の repos は使わない。
        """
        ...

    # --- users（利用者） ---
    async def create_user(self, login_id: str, display_name: str, lang: str) -> UserRow:
        """利用者を作って返す。login_id が重複していれば ValueError。"""
        ...

    async def get_user_by_login(self, login_id: str) -> UserRow | None:
        """login_id の利用者を返す。無ければ None。"""
        ...

    async def get_user(self, user_id: int) -> UserRow | None:
        """id の利用者を返す。無ければ None。"""
        ...

    async def set_user_lang(self, user_id: int, lang: str) -> None:
        """利用者の表示言語を変える。id が無ければ KeyError。"""
        ...

    async def set_user_role(self, user_id: int, role: Role) -> None:
        """利用者の role を変える。id が無ければ KeyError。"""
        ...

    async def set_roles_for_login_ids(self, login_ids: list[str], role: Role) -> None:
        """login_ids に当たる利用者すべての role を変える。当たらない login_id は無視する。"""
        ...

    async def count_admins(self) -> int:
        """role が admin の利用者の数を返す。"""
        ...

    async def list_admin_users(self) -> list[AdminUserRow]:
        """管理画面用の利用者一覧を、登録の新しい順（同時刻は id 降順）で返す。最終アクティブと、発話のある会話の数つき。"""
        ...

    # --- sessions（ログインのセッション） ---
    async def create_session(self, token: str, user_id: int, expires_at: datetime, is_admin: bool = False) -> SessionRow:
        """セッションを作って返す（expires_at は呼び出し側が決める）。"""
        ...

    async def get_session(self, token: str) -> SessionRow | None:
        """token のセッションを返す。無ければ None（期限・失効の判定はしない）。"""
        ...

    async def revoke_session(self, token: str, at: datetime) -> None:
        """セッションの revoked_at を at にする。token が無ければ何もしない。"""
        ...

    # --- preferences（嗜好） ---
    async def get_preferences(self, user_id: int) -> dict | None:
        """利用者の嗜好の状態を返す。未保存なら None。"""
        ...

    async def set_preferences(self, user_id: int, state: dict) -> None:
        """利用者の嗜好の状態を上書きする（未保存なら作る）。"""
        ...

    async def lock_preferences(self, user_id: int) -> None:
        """利用者の行を SELECT ... FOR NO KEY UPDATE でトランザクションの終わりまでロックする（嗜好を読んでから書く処理の先頭で呼ぶ。別の保存と順番に通す）。トランザクションの外では何も保持しない。無い id は何もしない。"""
        ...

    # --- conversations（会話） ---
    async def create_conversation(self, user_id: int, title: str) -> ConversationRow:
        """空の会話を作って返す（started_at と last_at は作成時刻）。"""
        ...

    async def get_conversation(self, conversation_id: int) -> ConversationRow | None:
        """id の会話を返す（削除済みも含む）。無ければ None。"""
        ...

    async def latest_conversation(self, user_id: int) -> ConversationRow | None:
        """利用者の削除していない会話のうち last_at が最も新しいもの（同時刻は id が大きいもの）。無ければ None。"""
        ...

    async def list_conversations(self, user_id: int) -> list[ConversationRow]:
        """利用者の会話を、削除済みも含めて id 昇順で返す。"""
        ...

    async def list_conversation_items(self, user_id: int, limit: int = 50) -> list[ConversationItemRow]:
        """一覧用。発話のある削除していない会話を、固定・last_at・id の新しい順に limit 件返す。has_plan は payload.status が ok のスナップショットがあるか。"""
        ...

    async def update_conversation(self, conversation_id: int, **values: Any) -> None:
        """削除していない会話の列を values で更新する。expected_source（title_source の候補の並び）を渡したときは、現在の title_source がその中のときだけ更新する。条件に合わなければ何もしない。"""
        ...

    async def lock_conversation(self, conversation_id: int) -> None:
        """会話の行をトランザクションの終わりまでロックする（同じ会話への同時の書き込みを順番に通す。履歴を読んでから書く処理の先頭で呼ぶ）。トランザクションの外では何も保持しない。無い id は何もしない。"""
        ...

    async def restore_conversation(self, conversation_id: int) -> None:
        """会話の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        ...

    async def touch_conversation(self, conversation_id: int, at: datetime) -> None:
        """会話の last_at を at にする。id が無ければ KeyError。"""
        ...

    # --- messages（発話） ---
    async def add_message(
        self, conversation_id: int, role: str, content: str, meta: dict
    ) -> MessageRow:
        """発話を追加して返す（meta は複製して保存する）。利用者の発話で meta の turn_scope と client_turn_id が両方あり、同じ組の発話がすでにあれば DuplicateTurn。会話が無ければ ForeignKeyViolation 相当の ValueError。"""
        ...

    async def find_message_by_client_turn_id(self, user_id: int, client_turn_id: str) -> MessageRow | None:
        """利用者の会話の発話のうち meta.client_turn_id が一致する最も古いものを返す。無ければ None。"""
        ...

    async def find_sent_turn(self, turn_scope: str, client_turn_id: str) -> MessageRow | None:
        """二重送信の判定用：利用者の発話で meta.turn_scope と meta.client_turn_id が一致するものを返す。無ければ None。

        一意索引 uq_messages_client_turn と同じ条件（turn_scope を書いていない旧い行は対象外）。取消の検索には
        旧い行も引ける find_message_by_client_turn_id を使う。
        """
        ...

    async def delete_unanswered_user_message(self, conversation_id: int, message_id: int) -> bool:
        """会話の最後の 1 件が message_id の user 発話（plan_note 以外）なら消して True、そうでなければ何もせず False。"""
        ...

    async def list_messages(self, conversation_id: int) -> list[MessageRow]:
        """会話の発話を id 昇順で返す。"""
        ...

    # --- snapshots（プランの履歴） ---
    async def add_snapshot(
        self,
        conversation_id: int,
        payload: dict,
        state: dict,
        action: dict | None,
        trigger: str,
        undo_of: int | None,
    ) -> SnapshotRow:
        """スナップショットを追加して返す。seq は同じ会話の前の最大+1、proposal_no は payload の proposal_no（無ければ 1）。"""
        ...

    async def latest_snapshot(self, conversation_id: int) -> SnapshotRow | None:
        """会話の seq が最大のスナップショットを返す。無ければ None。"""
        ...

    async def list_snapshots(self, conversation_id: int) -> list[SnapshotRow]:
        """会話のスナップショットを seq 昇順で返す。"""
        ...

    async def get_snapshot(self, snapshot_id: int) -> SnapshotRow | None:
        """id のスナップショットを返す。無ければ None。"""
        ...

    # --- saved plans（登録したプラン） ---
    async def save_plan(
        self, user_id: int, conversation_id: int, snapshot_id: int, title: str, content_hash: str
    ) -> SavedPlanRow:
        """プランを登録して返す。同じ利用者・同じ content_hash の削除していない登録があれば ValueError。"""
        ...

    async def find_saved_by_hash(self, user_id: int, content_hash: str) -> SavedPlanRow | None:
        """利用者の削除していない登録のうち content_hash が一致するものを返す。無ければ None。"""
        ...

    async def list_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の削除していない登録を、saved_at 降順（同時刻は id 降順）で返す。"""
        ...

    async def get_saved(self, saved_id: int) -> SavedPlanRow | None:
        """id の登録を返す（削除済みも含む）。無ければ None。"""
        ...

    async def delete_saved(self, saved_id: int, at: datetime) -> None:
        """登録を論理削除する（deleted_at を at に）。id が無ければ何もしない。"""
        ...

    async def restore_saved(self, saved_id: int) -> None:
        """登録の削除を取り消す（deleted_at を None に）。id が無ければ KeyError。"""
        ...

    async def rename_saved(self, saved_id: int, title: str) -> None:
        """登録の題を変える。id が無ければ KeyError。"""
        ...

    # --- events（実験のイベント） ---
    async def add_event(
        self, user_id: int, conversation_id: int | None, kind: str, data: dict
    ) -> None:
        """実験のイベントを 1 行足す（時刻は書き込み時）。"""
        ...

    # --- settings（アプリ設定） ---
    async def get_setting(self, key: str) -> dict | None:
        """key のアプリ設定（dict）を返す。未設定なら None。"""
        ...

    async def set_setting(self, key: str, value: dict) -> None:
        """key のアプリ設定を上書きする（未設定なら作る）。"""
        ...

    # --- 実験データの書き出し ---
    async def list_users(
        self, since: datetime | None, until: datetime | None, login_ids: list[str] | None
    ) -> list[UserRow]:
        """作成日時 since 以上 until 未満・ログインIDで絞り、作成日時昇順（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_events(self, user_id: int) -> list[EventRow]:
        """利用者のイベントを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_user_snapshots(self, user_id: int) -> list[SnapshotRow]:
        """利用者の全会話のスナップショットを id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...

    async def list_user_saved(self, user_id: int) -> list[SavedPlanRow]:
        """利用者の登録を削除済みも含め id 昇順で返す（設計書 2026-10-18 §3.3）。"""
        ...
