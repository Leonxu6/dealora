
import sqlite3

from dealora.store import Store


def test_v4_to_v5_makes_stage_nullable_and_preserves_data(tmp_path):
    db_path = tmp_path / "dealora.db"

    # 1. Create a simulated v4 database.
    db = sqlite3.connect(db_path)
    db.execute("""
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            website TEXT,
            industry TEXT,
            location TEXT,
            stage TEXT NOT NULL DEFAULT 'new',
            fit TEXT,
            need TEXT,
            evidence TEXT,
            source TEXT,
            contact_name TEXT,
            contact_role TEXT,
            contact_email TEXT,
            contact_source TEXT,
            contact_attempts INTEGER NOT NULL DEFAULT 0,
            do_not_contact INTEGER NOT NULL DEFAULT 0,
            last_intent TEXT,
            close_reason TEXT,
            next_action TEXT,
            next_action_at TEXT,
            notes_path TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE company_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL REFERENCES companies(id),
            ts TEXT NOT NULL,
            kind TEXT NOT NULL,
            detail TEXT
        )
    """)

    db.execute(
        "INSERT INTO meta(key, value) VALUES ('schema_version', '4')"
    )
    db.execute("""
        INSERT INTO companies (id, slug, name, stage, created_at, updated_at)
        VALUES (1, 'acme-ltd', 'Acme Ltd', 'researched', '2026-01-01', '2026-01-01')
    """)
    db.execute("""
        INSERT INTO company_events (company_id, ts, kind, detail)
        VALUES (1, '2026-01-01', 'added', '{"name": "Acme Ltd"}')
    """)
    db.commit()
    db.close()

    # 2. Initialize Store: this should run the migration.
    store = Store(db_path)

    # 3. Check that stage now allows NULL.
    with store.connect() as db:
        columns = db.execute("PRAGMA table_info(companies)").fetchall()
        stage = next(col for col in columns if col["name"] == "stage")
        assert stage["notnull"] == 0

        # 4. Check that existing company data survived.
        company = db.execute(
            "SELECT * FROM companies WHERE id = 1"
        ).fetchone()
        assert company["name"] == "Acme Ltd"
        assert company["stage"] == "researched"

        # 5. Check that the related event survived.
        event = db.execute(
            "SELECT * FROM company_events WHERE company_id = 1"
        ).fetchone()
        assert event is not None
        assert event["kind"] == "added"

        # 6. Check that NULL can actually be stored.
        db.execute("UPDATE companies SET stage = NULL WHERE id = 1")
        saved = db.execute(
            "SELECT stage FROM companies WHERE id = 1"
        ).fetchone()
        assert saved["stage"] is None

        # 7. Check schema version.
        version = db.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        assert version["value"] == "5"
