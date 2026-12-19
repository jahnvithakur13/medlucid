from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings

# connect_args is only needed for SQLite; harmless to leave conditional
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_columns():
    """create_all() never alters existing tables; add any newly introduced nullable columns (SQLite/Postgres)."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}'))


def backfill_doctor_details():
    """Fill in stored name/specialty/council for doctor accounts that predate storing them (needs the registry up)."""
    from app import nmc
    from app.doctors import manual_mode
    from app.models import User, DoctorProfile
    if manual_mode():
        return  # real mode: details come from the doctor's signup and the admin's review, not a registry
    db = SessionLocal()
    try:
        for user, profile in db.query(User, DoctorProfile).join(DoctorProfile, DoctorProfile.user_id == User.id).all():
            if user.full_name and profile.specialty and profile.council:
                continue
            live = nmc.profile(profile.nmc_registration_number)
            if live:
                user.full_name = user.full_name or live["full_name"]
                profile.specialty = profile.specialty or live["specialty"]
                profile.council = profile.council or live["council"]
        db.commit()
    finally:
        db.close()


def get_db():
    """FastAPI dependency — yields a DB session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
