# R19 · Dieci suite HARD permanenti

[SM-DEC-0009](../../roadmap/HARD_MATH_QA.md) · [Dossier R19](../reconciliation-0010/dossier/RESIDUAL_WORK.tsv) ·
[24 HARD_REAL_MCP](../../roadmap/HARD_REAL_MCP.md) · [Registro gap](../../MASTER_GAP_REGISTER_FOLLOWUP.md).

`python audit/r19_hard_suites.py --commit "$(git rev-parse HEAD)" --out /percorso/nuovo`
ripete le suite della tabella con SDK di test installato e fissato; usare le
impostazioni della CI R19. Richiede un checkout esatto e fallisce anche se
un caso selezionato viene saltato. Ogni esecuzione conserva report per suite,
identificativi dei test, log e hash; i test selezionati si sovrappongono a
FAST/HARD/ROOT e non vanno sommati come copertura distinta.

| Suite | Prova offline | Limite da conservare |
| --- | --- | --- |
| HARD_MATHEMATICAL | Oracolo indipendente maximin, controesempio permanente, costi/fee e parziali espliciti | Modelli sintetici e fonti documentali, non condizioni di esecuzione |
| HARD_ADVERSARIAL | Scope MCP, revoca, ricevute isolate, richieste vietate senza invio | Non attesta configurazioni di un host remoto |
| HARD_REGRESSION | Limiti delle letture, anteprima maximin, TIF/batch fixture | Perimetro selezionato; CI esegue anche le suite generali |
| HARD_TIMEOUT | Fasi HTTP locali; DNS, TLS e guasti simulati; SIM mock con esito ambiguo conservato e zero retry | Nessuna rete autentica; WebSocket provider non provato |
| HARD_CONCURRENCY | Prenotazioni multi-agent, una sola richiesta mock, ricevuta deduplicata | Nessuna concorrenza contro provider |
| HARD_RECOVERY | Journal in sola ispezione da backup, crash, lock reale SQLite e ENOSPC iniettato | Non riarmo finanziario, non esaurimento fisico del disco, non riavvio VPS |
| HARD_PROVIDER_PARITY | SDK fissato, rotte REST e client MCP con fixture, unità e scope di test | Parità autentica NOT_RUN; F01/F04–F09 non chiusi |
| HARD_PROPERTY_BASED | Due corpus originali rigenerati e confrontati integralmente, 100.000 casi distinti ciascuno | Nessuna affermazione sull'unione o su tariffe/saldi reali |
| HARD_FUZZING | 2.048 input sintetici, 8 famiglie, seed 102410, digest nel log | Grammatica JSON/media delimitata; nessun obiettivo esterno |
| HARD_STRESS | 256 richieste su 16 intenti, 8 thread, una sola claim per intento; p50/p95/p99 e picco Python | Non è carico MCP remoto, memoria di processo o soak di 24 ore |

I modelli matematici non sono evidenza economica autentica e una risposta
fixture non è una ricevuta. I test associati nel dossier restano da
qualificare voce per voce dove l'adattatore è assente o autorizzato solo
in R21+. I riferimenti storici non sono modificati.
