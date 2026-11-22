"""Privileged operator recovery. Never accepts passwords as arguments/environment.

Requires direct database operator access; there is deliberately no public admin API.
Ownership must be independently established before --apply --ownership-verified.
"""

import argparse
import getpass
import json
import os
import sys
import warnings
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.models import (
    StudentAccount,
    StudentPasswordCredential,
    StudentSession,
    StudyProfile,
)
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.password_recovery import replace_password


def intended_account(session, account_id, email):
    account = session.scalar(select(StudentAccount).where(
        StudentAccount.id == account_id, StudentAccount.email == email.strip().lower()
    ).with_for_update().execution_options(populate_existing=True))
    if account is None:
        raise ValueError("Account ID and email must identify the same existing account")
    if account.status != "active" or session.get(StudentPasswordCredential, account.id) is None:
        raise ValueError("Account must be active and have an existing password credential")
    return account


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", type=UUID, required=True)
    parser.add_argument("--email", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--ownership-verified", action="store_true")
    args = parser.parse_args(argv)
    if args.apply and (not args.ownership_verified or not sys.stdin.isatty()):
        parser.error("Apply requires independent ownership verification and an interactive terminal")
    url = os.environ.get("DATABASE_URL")
    if not url:
        parser.error("Set DATABASE_URL securely in the operator environment; no default target is allowed")
    engine = create_database_engine(url)
    try:
        with create_session_factory(engine)() as session:
            account = intended_account(session, args.account_id, args.email)
            summary = {"account_id": str(account.id), "email": account.email, "status": account.status,
                       "credential_present": True,
                       "profiles": session.scalar(select(func.count()).select_from(StudyProfile)
                           .where(StudyProfile.account_id == account.id)),
                       "sessions_and_reset_tokens": session.scalar(select(func.count()).select_from(StudentSession)
                           .where(StudentSession.account_id == account.id))}
            print(json.dumps(summary))
            if args.dry_run:
                session.rollback()
                print("DRY RUN: no records changed")
                return 0
            # Release inspection lock while waiting for human input; reacquire and
            # verify the exact identity before the atomic update.
            session.rollback()
            if input("Type the intended account ID to confirm: ").strip() != str(args.account_id):
                raise ValueError("Confirmation did not match; no records changed")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("New password (12–256 characters): ")
                confirmation = getpass.getpass("Confirm new password: ")
            if password != confirmation:
                raise ValueError("Passwords do not match; no records changed")
            if not 12 <= len(password) <= 256:
                raise ValueError("Password length must be 12–256 characters; no records changed")
            account = intended_account(session, args.account_id, args.email)
            replace_password(session, account, password)
            session.commit()
            print("Password changed; all student sessions and reset tokens revoked. Identity and study data preserved.")
            return 0
    except (ValueError, SQLAlchemyError, HTTPException, getpass.GetPassWarning) as error:
        # Database exceptions can contain URLs/SQL; never print exception text.
        print("Recovery stopped: " + (str(error) if isinstance(error, ValueError)
                                     else "database unavailable or incompatible"), file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
