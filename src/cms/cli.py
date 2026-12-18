"""Bootstrap the first admin. There's no default password anywhere:

CMS_ADMIN_PASSWORD=... python -m cms.cli create-admin admin@example.com
"""

import argparse
import asyncio
import getpass
import os

from sqlalchemy import select

from cms.db import make_engine, make_sessionmaker
from cms.models import Role, User
from cms.security import hash_password
from cms.settings import get_settings


async def create_admin(email: str, password: str) -> str:
    engine = make_engine(get_settings().database_url.get_secret_value())
    try:
        async with make_sessionmaker(engine)() as session:
            if await session.scalar(select(User).where(User.email == email.lower())):
                return f"{email} already exists"
            session.add(
                User(email=email.lower(), password_hash=hash_password(password), role=Role.ADMIN)
            )
            await session.commit()
            return f"created admin {email}"
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="cms")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin")
    admin.add_argument("email")
    args = parser.parse_args()

    password = os.environ.get("CMS_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    if len(password) < 12:
        raise SystemExit("password must be at least 12 characters")
    print(asyncio.run(create_admin(args.email, password)))


if __name__ == "__main__":
    main()
