"""Small admin helper.  Usage:
  venv/bin/python manage.py set-contact <current-email> [--email NEW] [--phone +919876543210]
Use it to point a demo account at your real inbox/phone so you can receive its OTP."""
import argparse
import sys

from app.database import SessionLocal, ensure_columns, Base, engine
from app.models import User
from app.schemas import normalize_phone


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("set-contact")
    sc.add_argument("email")
    sc.add_argument("--email", dest="new_email")
    sc.add_argument("--phone")
    a = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    ensure_columns()
    db = SessionLocal()
    from app.accounts import find_user
    user = find_user(db, a.email)
    if not user:
        sys.exit(f"No account with email {a.email}")
    if a.new_email:
        if db.query(User).filter(User.email == a.new_email).first():
            sys.exit("That email is already used by another account")
        user.email = a.new_email
    if a.phone:
        user.phone = normalize_phone(a.phone)
    db.commit()
    print(f"Updated: {user.email}  phone={user.phone}")


if __name__ == "__main__":
    main()
