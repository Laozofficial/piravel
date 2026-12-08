"""Database layer. The ORM, schema builder and migration runner arrive with piravel-orm.
Until then this module holds the classes a fresh project refers to."""

from piravel.database.seeder import Seeder

__all__ = ["Seeder"]
