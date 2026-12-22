# T1-PAPER-ATTR/96 — attribuzione contabile multi-strategia

Base `main` 99b053093aceb64fdf46222d0cd4d61b0d2cd196; #157 CI pre/post 2/2 verde. Mandato #88 7948330553, #101 7948331397 e DAG approvato. 37/76 software integrato, 39 residue +19 condizionali prima di questa PR.

## Perimetro e criteri

| Criterio | Stato tranche 1 |
|---|---|
| Due strategie, stesso mercato/esito e posizioni indipendenti | Prova locale su ricevute storiche sintetiche esplicite; FIFO per strategia, nessuna posizione altrui |
| Budget, esposizione, commissioni, contabilità e saldo aggregato | Bilanci di apertura immutabili, cash, basis, commissioni, P&L lordo realizzato e lordo meno tutte le fee; identità contabile per strategia; P&L a mercato ancora sconosciuto, **non zero** |
| Parziali, deduplica e profondità condivisa | Ricevute chiuse con riferimento gruppo, quantità massima e snapshot; concorrenza SQLite, replay idempotente, conflitti negati. Una osservazione per mercato/esito/istante/lato; rinomina snapshot non rinnova capienza |
| Persistenza e riavvio | Riavvio sullo stesso DB; rifiuto modifica budget da storico; checkpoint, crash in transazione e backup/ripristino ancora da collaudare |
| Compatibilità multiprovider/multiambiente | Riusa identità Account/Profile, ammette esclusivamente FIXTURE; non abilita Toronto/SIM/DEMO/LIVE né importazione di dati autentici |
| Riconciliazione posizione aggregata | Comparazione di aggregati storici sintetici espliciti, differenze conservate e nessuna attribuzione inventata. Prove provider autentiche non eseguite |
| Report MCP | STDIO locale separato per account fixture scelto dall'operatore, due soli tool read-only (`fixture_accounting_aggregate`, `fixture_accounting_strategy`). Nessun path o account selezionabile tramite chiamata; DB aperto in modalità di sola lettura, nessun accesso remote/credenziali |
| T1 e connessioni PAPER | Nessun collegamento esecutivo: questo registro **retrospettivo** non genera operazioni da scheduler o da feed; non sostituisce le verifiche di integrazione del motore, M1 o Q1–Q5 |

## Architettura e prove iniziali

`fixture_accounting.py` non usa né modifica `PaperRuntime`, `PaperLedger`, il registro T1 o il ledger MP preesistente. Journal locale atomico e separato, ricalcolo su ricevute storiche sintetiche fornite esplicitamente; non invia, prepara o riesegue ordini. Identità e conti distinti. Nessun movimento finanziario. Un cashout reale o una posizione aggregata del provider non sono dedotti da dati aggregati. L'eventuale scostamento resta non attribuito.

Oracolo locale: alpha 3+3 unità a 42 con due commissioni da 1; beta 4 unità a 42 con fee 1; alpha cede 4 a 50 con fee 2. Alpha cash 944, basis 84, lordo realizzato 32, fee 4; beta cash 831, basis 168, fee 1; cash totale 1775, quantità 6; confronto aggregato coerente e disallineato, non attribuito. Concorrenza 6+6/10, una sola contabilizzazione, nessuna appropriazione altrui. Test reale client MCP STDIO esclusivamente locale e sintetico: tools/list, lettura individuale/aggregata, diniego di scope non previsto e mutazioni, file DB identico.

## Aperture residue prima della revisione finale

Misurazione del P&L a mark con evidenze storiche sintetiche, test crash/restore, controllo di integrità e limite report, copertura condizioni limite e regressioni, verifica separata della compatibilità con posizioni storiche preesistenti (nessuna attribuzione automatica da aggregati), controllo indipendente del candidato finale e CI. Tutte le certificazioni operative e H24 restano separate. Non dichiarare T1 operativa o il requisito generale di integrazione runtime soddisfatto da questa sola tranche. LIVE OFF, MAINNET OFF, budget reale €0.
