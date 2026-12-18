from sqlalchemy import text

from app.db import engine
from app.models import Base

APPEND_ONLY_DDL = [
    """
    CREATE OR REPLACE FUNCTION forbid_history_change() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'История действий только дополняется: % запрещён', TG_OP;
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS tour_request_history_append_only ON tour_request_history",
    """
    CREATE TRIGGER tour_request_history_append_only
    BEFORE UPDATE OR DELETE ON tour_request_history
    FOR EACH ROW EXECUTE FUNCTION forbid_history_change()
    """,
]


def main() -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for ddl in APPEND_ONLY_DDL:
            conn.execute(text(ddl))
    print("Схема БД создана: " + ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
