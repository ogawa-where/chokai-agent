"""既存の会話の題を再生成する。手動の題・削除した会話は変更しない。"""

import argparse
import asyncio
import re

from app.core.settings import get_settings
from app.core.startup import get_repos, init_db
from app.usecases.records.conversation_titles import JAPANESE, retitle


def is_fallback_title(title: str, title_source: str, lang: str) -> bool:
    if title_source == "manual":
        return False
    return bool(
        re.search(r"(?:（[0-9]{1,2}/[0-9]{1,2}）| \([0-9]{1,2}/[0-9]{1,2}\))$", title)
        or (lang == "en" and JAPANESE.search(title))
    )


async def run(dry_run: bool, only_fallback: bool = False) -> None:
    settings = get_settings()
    await init_db(settings)
    repos = get_repos()
    for user in await repos.list_users(None, None, None):
        for conv in await repos.list_conversations(user.id):
            if conv.title_source == "manual" or conv.deleted_at is not None:
                continue
            if only_fallback and not is_fallback_title(conv.title, conv.title_source, user.lang):
                continue
            title = await retitle(repos, user, conv.id, settings, force=True, dry_run=dry_run)
            if title:
                print(f"{conv.id}: {title}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only-fallback", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.dry_run, args.only_fallback))


if __name__ == "__main__":
    main()
