"""管理画面の利用者一覧と役割変更。"""
import asyncio
from dataclasses import asdict

from app.core.errors import ChokaiError

_role_lock = asyncio.Lock()


class RoleError(ChokaiError):
    def __init__(self, status: int, message: str):
        self.status, self.message = status, message


async def users(repos, me: int):
    return {"users": [asdict(row) for row in await repos.list_admin_users()], "me": me}


async def change_role(repos, actor: int, target: int, role: str):
    # 単一 backend プロセスでの同時降格を直列化する。
    async with _role_lock:
        user = await repos.get_user(target)
        if user is None:
            raise RoleError(404, "利用者が見つかりません")
        if user.role != role:
            if user.role == "admin" and role == "member" and await repos.count_admins() <= 1:
                raise RoleError(409, "管理者が1人もいなくなるため変更できません")
            await repos.set_user_role(target, role)
            await repos.add_event(actor, None, "role_changed", {"target_user_id": target, "from": user.role, "to": role})
        return next(asdict(row) for row in await repos.list_admin_users() if row.id == target)
