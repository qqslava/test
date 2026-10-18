"""Management commands.

Usage:
    python -m app.cli create-admin EMAIL PASSWORD
"""

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal, engine
from app.models import Role, User


async def create_admin(email: str, password: str) -> None:
    email = email.lower()
    if len(password) < 8:
        sys.exit("Password must be at least 8 characters")

    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, hashed_password=hash_password(password), role=Role.ADMIN)
            session.add(user)
            action = "Created"
        else:
            user.role = Role.ADMIN
            user.hashed_password = hash_password(password)
            user.is_active = True
            action = "Promoted"
        await session.commit()
    await engine.dispose()
    print(f"{action} admin: {email}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="create an admin or promote an existing user")
    admin.add_argument("email")
    admin.add_argument("password")

    args = parser.parse_args()
    if args.command == "create-admin":
        asyncio.run(create_admin(args.email, args.password))


if __name__ == "__main__":
    main()
