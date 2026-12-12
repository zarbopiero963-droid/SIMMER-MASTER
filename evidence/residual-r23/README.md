# R23 · Ledger portabile e ripristino in quarantena

[SM-DEC-0011](../../roadmap/UNIVERSAL_PORTABILITY.md), [Issue #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2).
Un solo motore contabile Python: SQLite e PostgreSQL usano le stesse
regole di allocazione e la stessa proiezione delle strategie. Il
backend PostgreSQL accetta una factory autorizzata fornita dall'operatore;
non scopre credenziali né contatta Simmer. Per l'installazione applicativa
la connessione deve essere dedicata al ledger, usando grant di database
espliciti, non una sessione condivisa con altri servizi.

- Su SQLite e PostgreSQL, la credenziale del writer viene verificata nella
  stessa transazione delle prenotazioni. Non c'è takeover automatico.
  Rilascio soltanto a ledger in pausa e senza prenotazioni sospese;
  un token precedente non può riattivare un writer spostato.
- L'immagine portabile conserva valori interi, budget, prenotazioni, job,
  scope del wallet, ricevute, storico del journal e gli stati ambigui.
  Il journal è un archivio distinto: la coppia è adatta a ispezione,
  **non** è un checkpoint atomico fra due store e non attesta un handoff.
- L'importazione PostgreSQL scrive tutte le righe in una transazione solo
  nello schema dedicato vuoto e rilegge l'intero bundle con digest esatto.
  Il target resta in quarantena, non può acquisire un writer, non
  può riabilitare il journal e non può reinviare ordini. La
  ricostruzione SQLite del journal è anch'essa di sola ispezione.
- La CI usa un database PostgreSQL effimero con credenziali fittizie.
  Non è un'installazione esterna, non tocca account, reti o backend di
  produzione e non esegue mutazioni SIM autentiche.

Restano aperte la transizione verificata fra host con prova di esclusione
della sorgente e riconciliazione degli intenti sospesi (F02), il
riutilizzo finanziario solo dopo riconciliazione autorizzata (F03),
la prova di restore operativo su installazione nominata e i gate R21.
Nessun deploy, nessun acquisto e LIVE OFF.

Riferimenti di implementazione:
[lock transazionali PostgreSQL](https://www.postgresql.org/docs/18/explicit-locking.html)
e [servizio CI PostgreSQL](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers).
