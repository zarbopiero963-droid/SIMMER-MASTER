BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS operations (
 id TEXT PRIMARY KEY NOT NULL,
 scope TEXT NOT NULL,
 request_hash TEXT NOT NULL,
 intent_hash TEXT NOT NULL,
 UNIQUE(scope, request_hash)
);
CREATE TABLE IF NOT EXISTS operation_events (
 id TEXT NOT NULL REFERENCES operations(id),
 seq INTEGER NOT NULL CHECK(seq BETWEEN 0 AND 2),
 state TEXT NOT NULL CHECK(
   (seq=0 AND state='PREPARED') OR (seq=1 AND state='AMBIGUOUS') OR
   (seq=2 AND state IN ('CONFIRMED','REJECTED'))
 ),
 evidence_hash TEXT NOT NULL,
 PRIMARY KEY(id, seq)
) WITHOUT ROWID;
PRAGMA user_version=1;
COMMIT;
