# MP-LEDGER · local accounting foundation

SQLite ledger B persists exact integer units with an immutable currency scale per composite
(provider, environment, account, portfolio, currency) identity. An explicit opening
balance initializes an empty identity exactly once. Reserving and releasing do not
change total funds; a release retains its identifier so it cannot be consumed twice.
A write transaction takes its SQLite reserved lock before checking the available balance.

Snapshot A is a portable logical image, independent of SQL row layout. The backup /
migration test exercises A → B → A → restored B and verifies accounts, scales,
available and held units, and released identifiers. Export reads a single transaction;
restore refuses every nonempty target, invalid totals and duplicate entries. Keep the
original store until the restored snapshot matches. No live writer cutover or destructive
migration is part of this phase.

Existing Simmer journals, PAPER, PostgreSQL inspection and strategy books keep their
own formats and are not rewritten or treated as feeds for this ledger. Attribution to
strategies, fills, P&L, and actual settlement remain later units; the provider-neutral
ledger cannot place, cancel, credit or debit provider orders. No runtime binding is added.
