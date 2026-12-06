"""入力の上限・形式の共通定数（schemas 層。app.* を import しない）。"""
from __future__ import annotations

INT64_MAX = 2**63 - 1  # DB の bigint の上限。id の le に使う
UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
