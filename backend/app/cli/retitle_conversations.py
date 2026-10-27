"""既存の会話の題を再生成する。手動の題・削除した会話は変更しない。"""
import argparse
import asyncio
from app.core.settings import get_settings
from app.core.startup import get_repos, init_db
from app.usecases.conversation_titles import retitle


async def run(dry_run):
    settings = get_settings()
    await init_db(settings)
    repos = get_repos()
    for user in await repos.list_users(None, None, None):
        for conv in await repos.list_conversations(user.id):
            title = await retitle(repos, user, conv.id, settings, force=True, dry_run=dry_run)
            if title:
                print(f'{conv.id}: {title}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    asyncio.run(run(parser.parse_args().dry_run))


if __name__ == '__main__':
    main()
