# T1 / 58 · Runtime autonomo locale, piano di accettazione

Base `19ab6dc9335ba50d7600f595adfd81376d4dddb4`; #101, #88, #97 e DAG approvato. B1 #156 è integrata e CI post-merge verde. Questa prima tranche è un piano, non un risultato H24.

| Controllo | Evidenza minima richiesta |
|---|---|
| Input ammessi | Snapshot sintetici, mercato e profilo LOCAL/PAPER espliciti. Niente adattatori provider, client MCP, endpoint, credenziali, rete o firma. |
| Identità/versione | Valutare solo strategia/versione con binding e autorizzazione locale espliciti. Bozze e sola conferma B1 non avviano job. Separare account, namespace, strategie e mercati. |
| Tempo e dati | Cutoff esclusivo; rifiuto dati mancanti, futuri, stantii, fuori ordine o senza continuità verificabile. Nessun recupero implicito o fallback. |
| Ripresa | Checkpoint e decisioni persistenti; prova arresto prima/dopo commit e restart. Nessuna riattivazione implicita, nessun invio o conversione automatica del risultato. |
| Protezioni | Kill switch e revoca prima di ammettere nuova attività; le incertezze vanno riconciliate, non reinviate. Verificare retry, scadenze, stop e concorrenza. |
| Separazione | Più strategie sullo stesso esito: quote/posizioni/limiti distinti; non duplicare consumo. Outbox locale deduplicata e tracciabile, non dispatcher. |
| Verdetto | Test offline positivi/negativi, ripetizioni, controlli delle registrazioni, CI e revisione indipendente sullo SHA esatto. Autenticità e H24 restano non certificate. |

Stato: DELIMITATO, IMPLEMENTAZIONE NON AVVIATA IN QUESTO COMMIT. Nessun rilascio o abilitazione. U40, M1, HRM-05 e certificazioni esterne distinte.
