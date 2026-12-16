"""Columnas que en Postgres son de tipo ENUM (event_source, event_severity, alert_status, backup_status;
ver postgres/init/001_schema.sql) y que los servicios manejan como texto.

Con un `String` normal, psycopg manda el valor como VARCHAR y Postgres lo rechaza al insertar o comparar
("column "source" is of type event_source but expression is of type character varying"). Las pruebas con
SQLite no lo detectan. `PgEnumText` agrega `CAST(valor AS <enum>)` en Postgres y en SQLite castea a TEXT,
así que el modelo sigue tratando el valor como `str` y no hay que repetir aquí la lista de valores (que
crece con cada migración: `ALTER TYPE ... ADD VALUE`).
"""

from sqlalchemy import String, cast
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.types import TypeDecorator, UserDefinedType


class _EnumName(UserDefinedType):
    cache_ok = True

    def __init__(self, name: str) -> None:
        self.name = name

    def get_col_spec(self, **kw) -> str:
        return self.name


@compiles(_EnumName, "sqlite")
def _enum_name_sqlite(type_, compiler, **kw) -> str:
    return "TEXT"


class PgEnumText(TypeDecorator):
    """Texto en Python; en Postgres se castea al ENUM `enum_name` al enviarlo."""

    impl = String
    cache_ok = True

    def __init__(self, enum_name: str, length: int | None = None) -> None:
        super().__init__(length)
        self.enum_name = enum_name

    def bind_expression(self, bindvalue):
        return cast(bindvalue, _EnumName(self.enum_name))
