"""Restoring an inspection bundle does not re-arm its journal or any writer."""
from hashlib import sha256

from simmer_master.risk.policy import RiskRefusal
from simmer_master.risk.postgres_book import _tx
from simmer_master.storage.portable_accounting import TABLES, _bytes, read_tables, validate


def _registered_relations(db):
    return db.execute("""SELECT c.relname FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n
                        ON c.relnamespace=n.oid WHERE n.nspname='simmer_ledger'
                        AND c.relkind IN ('r','p','v','m','f','S')""").fetchall()


def restore_postgres_inspection(connect,raw,digest,*,ledger,journal_scope):
    """Import all logical records transactionally into an empty dedicated schema."""
    image=validate(raw,digest,ledger=ledger,journal_scope=journal_scope)
    with _tx(connect,bootstrap=True) as db:
        if _registered_relations(db):
            raise RiskRefusal("Portable restore needs an empty dedicated PostgreSQL schema")
        db.execute("""CREATE TABLE migration_quarantine(id INTEGER PRIMARY KEY CHECK(id=1),
                   ledger TEXT NOT NULL,digest TEXT NOT NULL,journal TEXT NOT NULL,journal_digest TEXT NOT NULL)""")
        db.execute("INSERT INTO migration_quarantine VALUES(1,?,?,?,?)",
                   (ledger,digest,image["journal"],image["journal_sha256"]))
        for table,spec in TABLES.items():
            db.execute(f"CREATE TABLE {table} ({spec.ddl})")
            placeholders=",".join("?" for _ in spec.columns)
            with db.conn.cursor() as cursor:
                cursor.executemany(f"INSERT INTO {table} VALUES({placeholders.replace('?', '%s')})",
                                   image["accounting"][table])
        actual,dest_digest=_export(db,ledger=ledger,journal_scope=journal_scope)
        if actual!=raw or dest_digest!=digest:
            raise RiskRefusal("Portable accounting row read-back diverged")
    return digest


def _export(db,*,ledger,journal_scope):
    record=db.execute("SELECT ledger,digest,journal,journal_digest FROM migration_quarantine WHERE id=1").fetchone()
    if record is None or record[0]!=ledger:
        raise RiskRefusal("No matching PostgreSQL inspection bundle")
    from .portable_accounting import FORMAT
    data=_bytes({"format":FORMAT,"ledger":ledger,"accounting":read_tables(db),
                 "journal":record[2],"journal_sha256":record[3],"atomic_handoff":False})
    digest=sha256(data).hexdigest()
    if digest!=record[1]:
        raise RiskRefusal("Portable PostgreSQL inspection changed")
    validate(data,digest,ledger=ledger,journal_scope=journal_scope)
    return data,digest


def export_postgres_inspection(connect,*,ledger,journal_scope):
    with _tx(connect,readonly=True) as db:
        return _export(db,ledger=ledger,journal_scope=journal_scope)
