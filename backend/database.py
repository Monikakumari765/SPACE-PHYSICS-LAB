import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR.parent / ".env")
load_dotenv(BACKEND_DIR / ".env")

DATABASE_URL = (
    os.getenv("DATABASE_URL", "").strip()
    or os.getenv("POSTGRES_URL_NON_POOLING", "").strip()
    or os.getenv("POSTGRES_URL", "").strip()
)
if not DATABASE_URL:
    DATABASE_URL = (
        "sqlite:////tmp/aether.db"
        if os.getenv("VERCEL")
        else "sqlite:///./space_physics.db"
    )
elif (
    os.getenv("VERCEL")
    and DATABASE_URL.startswith("sqlite:")
    and not DATABASE_URL.startswith("sqlite:////tmp/")
):
    DATABASE_URL = "sqlite:////tmp/aether.db"
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL.removeprefix("postgres://")
engine_options = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
else:
    # Keep a modest reusable pool for PostgreSQL and other server databases.
    engine_options.update(pool_size=5, max_overflow=10)

engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
