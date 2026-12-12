# Owner-private book backup and offline SIM previews

The book archive now supports Python export, additive import and restore into a fresh private directory. This is a local maintenance API, not an MCP or provider write tool. Use existing owner-only POSIX directories (0700); files are 0600. Export takes a consistent SQLite snapshot, verifies schema, rows and links, computes a SHA-256 pin and refuses to overwrite a target. Import verifies the pin and only appends identical or new rows, atomically rejecting conflicts. Restore preserves the verified backup bytes and refuses occupied destinations. The transfer covers the archive database, not the separate evidence JSON or raw provider responses. A SHA pin is not a provider signature.

```python
from simmer_master.sim_catalog_book_archive import SimCatalogBookArchive
from simmer_master.sim_catalog_book_transfer import export_book_archive, import_book_archive, restore_book_archive

source = SimCatalogBookArchive("/owner-private/source", read_only=True)
snapshot = "/owner-private/backup/book.sqlite3"
pin = export_book_archive(source, snapshot)["sha256"]
restore_book_archive(snapshot, "/owner-private/fresh-restore", expected_sha256=pin)
replica = SimCatalogBookArchive("/owner-private/replica")
import_book_archive(replica, snapshot, expected_sha256=pin)
```

Record the trusted SHA pin independently of the snapshot when transferring between environments. Retain the matching owner-private evidence directory separately.

## Observed prototype

On Linux Agent37, with the exact base runtime `3e0af998b6c0f791b7cc6c972741dbc39ddd28ea`, base tree `bd5a3d45b9e94e9d4c65814cb7ac17135a3460b8`, and the transfer module SHA-256 `faf0f76a12ac7b7fe6e53d996a6e547767a048187eab41745bef4d1f40de04f1`, exported the privately held [authentic sample](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/87#issuecomment-7567278901). Source unchanged, backup and restore byte-identical (28,672 B, SHA-256 `08e749a382939bbaff92009206088886d47b7836938a216698c5ff0a832ba4d5`); source, restored and imported rows equal (one receipt, two book observations, two links). Second import added zero rows. No network, provider calls, credentials, raw token export, or release. Not cross-host recovery or continuous backup.

The parallel offline preview suite covers BUY and SELL on both YES and NO and 68 rejected inputs. A preview is non-effectful: no fills, orders or receipts; this is not SIM provider order isolation or a positions lifecycle certification. Five targeted offline tests passed for the two additions. No additional HARD REAL gate is certified.
