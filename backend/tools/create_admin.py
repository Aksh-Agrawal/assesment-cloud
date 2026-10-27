"""One-time operator bootstrap. Password is read without echo, never an argument."""

import argparse
import getpass

from sqlalchemy import select

from backend.app.config import Settings
from backend.app.db.models import AdminUser
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.auth import password_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("--role", choices=["admin", "teacher"], default="admin")
    args = parser.parse_args()
    encoded = password_hash(getpass.getpass("Password (12+ characters): "))
    engine = create_database_engine(Settings.from_environment().database_url)
    with create_session_factory(engine)() as session:
        if session.scalar(
            select(AdminUser.id).where(AdminUser.email == args.email.lower().strip())
        ):
            raise SystemExit("Account already exists")
        session.add(
            AdminUser(email=args.email.lower().strip(), password_hash=encoded, role=args.role)
        )
        session.commit()
    engine.dispose()
    print("Account created")


if __name__ == "__main__":
    main()
