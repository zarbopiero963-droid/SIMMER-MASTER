# PR05 offline intent journal

This uses a temporary SQLite fixture only; it is not an execution adapter, MCP tool, financial interface or authorization model. There is deliberately no endpoint, network, credential, real data path, retry queue, dispatch function or call into another PR. The fixture directory must be a private temporary directory with prefix `simmer-pr05-fixture-`; names, account, targets and receipts accept only synthetic `fixture-*` tokens.

The immutable per-tenant/account key is bound to the digest of closed, normalized canonical JSON; decimals stay decimal strings. Same-key/same-intent replay returns state without mutation. Same-key changed intent or changed checkpoint evidence fails closed. WAL + FULL synchronous and a single transactional append atomically record each checkpoint.

| Restart checkpoint | Required state |
|---|---|
| T0 after committing the intent digest | INTENT_ONLY_OFFLINE; no dispatch capability |
| T1 after committing an ambiguity marker | RECONCILE_READ_ONLY_NO_RETRY; no invented receipt, no automatic retry |
| T2 after committing a synthetic receipt | RETURN_STORED_FIXTURE_RECEIPT; no duplicate event or replay action |

The CLI uses `os._exit(83)` to abruptly end a child process **after** committing the selected checkpoint, then tests read through a fresh process. This tests process restart, not kernel crash, torn hardware, independent backup/restore or authentic provider reconciliation. The status model never implements read reconciliation itself. PR01–04 acceptance, production adapter, account/tenant isolation, separate release and authentic evidence remain different gates.

Run `python3 -m unittest discover -s tests -p 'pr05_journal_test.py' -v`.
