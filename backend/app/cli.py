"""Management commands.

Usage:
    python -m app.cli create-admin EMAIL PASSWORD
    python -m app.cli seed-demo
"""

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal, engine
from app.models import Role, User
from app.storage import get_storage, wait_for_storage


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


async def seed_demo() -> None:
    from app.demo.seed import DEMO_PASSWORD, seed

    storage = get_storage()
    if not await wait_for_storage(storage, attempts=5):
        sys.exit("Object storage is not reachable")
    async with SessionLocal() as session:
        created = await seed(session, storage)
    await engine.dispose()
    print("Demo data created: " + ", ".join(f"{n} {what}" for what, n in created.items()))
    print(f"Demo customers log in with password: {DEMO_PASSWORD}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="create an admin or promote an existing user")
    admin.add_argument("email")
    admin.add_argument("password")
    sub.add_parser("seed-demo", help="fill the shop with a demo catalog (safe to re-run)")

    args = parser.parse_args()
    if args.command == "create-admin":
        asyncio.run(create_admin(args.email, args.password))
    elif args.command == "seed-demo":
        asyncio.run(seed_demo())


if __name__ == "__main__":
    main()
