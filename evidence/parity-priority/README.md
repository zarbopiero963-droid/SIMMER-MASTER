# Prima tranche di parità operativa · SM-DEC-0007

Base is the merged development candidate `b6d7e974c86234917ca43b2b5f2bce6e37c86d8c`.
This review links exact frozen keys to archived source hashes, implementation
symbols, tier/rate documentation and the applicable synthetic test suites.
`REVIEWED_STATIC` means code/documentary review only, not verified account or
provider execution. Rows not selected stay `TO_REVIEW` with no invented status.
See [decision register](../../MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0007--implementazione-basata-sulla-documentazione-ufficiale)
and the [machine-readable review](../../audit/parity/priority-01.json).

Relevant distinctions: market lookup does not prove event exhaustiveness; quote
review does not prove a fill; batch atomicity is not asserted; expiry is composed
from existing position reads; cashout is a guarded SELL composition; the SDK
documents SIM units separately from live wallets. Per-tier quotas are from the
archived [API overview](../../docs_acquired/API_Overview.md); in case of conflict
the narrower documented cap is used and account limits remain unknown.
No credential or provider call in this tranche. Zero authenticated evidence.

La matrice contiene 504 record (21/367 e 21/137 riesaminati staticamente);
462 sono TO_REVIEW. Il CSV completo si rigenera con
`python audit/operational_matrix.py --out OPERATIONAL_MATRIX.csv`.
CI pubblica il CSV con il suo SHA-256 come artefatto del candidato, mentre le
prove di revisione e le regole restano versionate in GitHub senza scadenza.
