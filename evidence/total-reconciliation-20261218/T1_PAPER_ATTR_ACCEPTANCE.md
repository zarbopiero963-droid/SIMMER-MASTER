# T1-PAPER-ATTR/96 — attribuzione contabile multi-strategia

Base `main` 99b053093aceb64fdf46222d0cd4d61b0d2cd196; #157 CI pre/post 2/2 verde. Mandato #88 7948330553, #101 7948331397 e DAG approvato. 37/76 software integrato, 39 residue +19 condizionali prima di questa PR.

## Perimetro e criteri della prima tranche (storico)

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

## Aperture residue della prima tranche (storico; vedi tranche 2)

Misurazione del P&L a mark con evidenze storiche sintetiche, test crash/restore, controllo di integrità e limite report, copertura condizioni limite e regressioni, verifica separata della compatibilità con posizioni storiche preesistenti (nessuna attribuzione automatica da aggregati), controllo indipendente del candidato finale e CI. Tutte le certificazioni operative e H24 restano separate. Non dichiarare T1 operativa o il requisito generale di integrazione runtime soddisfatto da questa sola tranche. LIVE OFF, MAINNET OFF, budget reale €0.

## Tranche 2 — valorizzazione sintetica, durabilità e consultazione completa

Mark immutabili esplicitamente forniti dall'operatore, strettamente successivi all'ultima ricevuta nota; un nuovo storico che raggiunge o supera l'istante di mark lo rende non utilizzabile. Un mark esplicito zero è distinto da un valore mancante. Una nuova fotografia incompleta non recupera implicitamente prezzi da quella precedente. P&L a mercato e unrealized rimangono `null` senza copertura; per posizioni chiuse il netto realizzato è noto. FIFO a prezzi distinti: costo senza fee, fee di acquisto ripartita pro quota per difetto sui lotti ceduti con residuo intero conservato fino all'ultima quota, fee della vendita imputata al realizzato. Lordo/netto realizzato, lordo/netto non realizzato e totale verificano conservazione di fondi e fee; non si tratta di previsioni, segnali o prezzi eseguibili. Oracolo: 3×10 fee5, 3×20 fee2, cessione 4×30 fee3: cash1020, basis40, realizzato lordo70, fee realizzata8, netto62; mark25 su 2 quote: valore50, non realizzato lordo10 e netto8, totale lordo80/netto70.

Manifest SHA-256 atomico sullo scope, budget, ricevute canoniche e mark storici: rileva incoerenza accidentale (non firma o prova contro manipolazione avversaria). Coda cancellata o mark modificato negano report e ulteriori importazioni. DB legacy già presenti senza binding: lettura etichettata LEGACY_UNBOUND, nessuna attestazione retroattiva, riconciliazione NOT_VERIFIABLE e nuovi import negati; riacquisizione indipendente di ricevute necessaria per ricostruire una nuova storia. Non acquisisce né trasforma posizioni preesistenti di provider. Backup SQLite e riapertura preservano report; subprocess termina con `os._exit(73)` nella transazione di import **dopo** scritture e prima di commit, riapertura con stato precedente identico e import esplicito successivo unico. Verificato rollback intero batch in conflitto.

Entrambi i tool MCP locali espongono totali completi e paginazione posizioni, massimo 100 per pagina; cursor con digest del report e offset, legato a scope/vista/strategia, data invariata, restituisce tutte le righe con continuazione esplicita, rifiuta riuso fra viste e dopo mutazione del report. Nessuna credenziale, rete, ordini o attivazione. Aggregate include identificativi delle strategie nello scope. `integrity`, `mark_observed` e `mark_status` distinti da completezza della valorizzazione.

Queste sono prove di contabilità e reporting **esclusivamente retrospettivi su fixture**; non dimostrano corrispondenza a un conto provider/PAPER operativo, esecuzione dell'automazione, integrazione remota o H24. Nessuna inferenza delle posizioni non attribuite: uno scostamento di 7 quote in aggregato rimane scostamento senza ownership. Verifica indipendente dell'intero candidato e CI sullo SHA esatto ancora necessarie. Non considerare la verifica autentica o il collegamento operativo T1 completati; i successivi M1/Q1–Q5 e gate finali mantengono le dipendenze documentate. LIVE OFF, budget €0.

Test mirati locali: 77/77 (14 test del nuovo modulo inclusi due veri client STDIO, 63 regressioni di ledger, attribuzione, replay storico e ciclo/scheduler T1); census riproducibile e diff-check. Consultazione STDIO configurata localmente avviando il modulo `simmer_master.multiprovider.fixture_accounting_stdio` con `--mode FIXTURE`, `--db`, `--fixture-provider`, `--account`, `--portfolio`, `--currency` scelti dall'operatore dell'installazione. Non richiede chiavi provider. Nessuna esposizione di servizio e nessuna nuova configurazione VPS. La lettura non crea file o altera DB; eventuali dati legacy senza binding non attestano un'identità ricostruita. Le condizioni di certificazione del prodotto e l'operatività reale non sono soddisfatte da questi test.

## Revisione indipendente 1 e correzioni

Sul candidato 5008ac60dfea730055073d1ca9308c80f39af430 il revisore separato ha verificato checkout/tree/base e 5 file, 77/77 mirati indipendenti, census/diff, 25 storie casuali deterministiche seed822 (1000 ricevute) con oracolo FIFO unitario separato; **CHANGES REQUIRED** per B1/B2:

- B1: cancellando budget e ricevute ma lasciando il binding, `initialize_history` poteva riattestare un saldo nuovo. Ora un binding/mark/ricevuta orfani negano reinizializzazione; l'inizializzazione identica verifica un binding esistente prima di tornare; nessun ripristino dedotto da dati residui. Test reale cancellazione righe, diniego e digest invariato. La cancellazione integrale di tutte le tracce o la manipolazione avversaria non sono rilevabili da un checksum locale.
- B2: il totale aggregato poteva superare il dominio MAX_UNITS pur avendo singole strategie valide, rendendo non confrontabile il suo stesso report. Ora report individuale e totale e quote aggregate restano nel dominio intero dichiarato del ledger fixture; batch e mark che produrrebbero valori fuori dominio sono negati atomicamente; test all'estremo `MAX_UNITS` e compare del totale rappresentabile. Nessun limite proprietario introdotto su provider (nessun provider usato).

Nuove verifiche mirate e revisione indipendente conclusiva sul candidato corretto obbligatorie. I due rilievi sono stati riprodotti dal revisore separato; il superamento locale non vale come verdetto indipendente. Rimangono fuori dalla certificazione di questa PR autentico, H24, attivazione, provider e lifecycle M1/Q1–Q5.
