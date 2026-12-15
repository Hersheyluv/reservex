"""Declarative base shared by all ORM models.

Importing this module (directly or transitively via app.models) registers
every mapped class on `Base.metadata`, which Alembic's env.py uses for
autogenerate support.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
