# Ritiro del provider Simmer — registro documentale
**Raccordo documentale N6, 28/12/2026.** Base osservata `948f6389a921eccec1a2bb5048a554e8be4430cf`, #263 integrata con CI post-merge 3/3 verde (52309327393/52309327469); #262 integrata su `b31142ccd63d4c58fd12b311cc779f75c71c4868` con CI post 3/3 verde (52304983986/52304983991). Non certifica la funzionalità dei provider mantenuti. Decisione diretta del proprietario: 28/12, registrata in #181 commento 8144659576. Non si autorizzano operazioni finanziarie né nuova implementazione.

## Conservazione e classificazione
Il provider Simmer è ritirato anche come opzione; mantenere nome storico SIMMER-MASTER, cronologia Git, evidenze, dati, account e credenziali, senza cancellazioni esterne. I provider mantenuti sono SX Bet, Kalshi e Polymarket. Preservare tutti i requisiti comuni e le protezioni; la rimozione non costituisce certificazione. LIVE OFF, MAINNET WRITE OFF, budget reale 0 €, HARD-FINAL sospesa.

I cinque documenti CSV storici restano byte-identici. Questo registro è un overlay di **disposizione**, non una riscrittura retroattiva di stato o requisiti. I sei CSV allegati sono indici di riconciliazione (nessuna riassegnazione operativa):
- 19 unità ritirate (14 principali, 5 condizionali); tre principali già integrate storicamente, undici residue; quattro condizionali precedentemente perseguibili, una sospesa.
- 4 archi diretti di dipendenza di 3 unità mantenute: da riconciliare, non da riassegnare automaticamente. HARD-FINAL rimane sospesa.
- 25/223 riferimenti originali, 16/70 capacità citano unità ritirate. Non si eliminano capacità comuni e non si cambia automaticamente il denominatore.
- 75/236 assegnazioni primarie e 47/177 superfici citano owner storici ritirati. La provenienza rimane archiviata, la riassegnazione non è automatica.

L'aritmetica teorica sarebbe 64 unità principali e 14 condizionali, non un nuovo denominatore certificato. Il conteggio PR è separato e soggetto alla riconciliazione Codex. Nessuna sottrazione automatica delle 19 righe dalla stima.

## Evidenze e lacune neutre
- #260 separazione comune; #261 ritiro dei soli profili installer; #262 rimozione provider integrata con CI post verde. N5b #263 rimozione ponte chat integrata, R1 pubblicata 8152525237, CI post verde. Esiti riportati dai rispettivi gate, non certificazione operativa.
- 78 YAML censiti sull'albero 8943d57fe566d66b34b3f08da2b98aac9d30a4b5: 63 riferimenti SDK in workflow con trigger storici; uno in workflow main è una verifica negativa di assenza dell'SDK. Non eliminare la protezione. Non dichiarare 63 workflow attivi o 63 PR; classificazione documentale, non prosecuzione dei workflow.
- Diagnostica RAM e recupero/portabilità sono separati dalla rimozione; la prova iniziale non certifica il lifecycle servizio. Le protezioni dei permessi restano obbligatorie.
- #88/#97 e #181 vanno allineate al nuovo main; non dichiarare soddisfatti requisiti non provati né attivare operazioni dei provider.

Prove: pin dei sei file origine verificati, conteggi e riferimenti ricomputati localmente senza esecuzione applicativa, provider, segreti o VPS. Revisione indipendente e CI di questa tranche documentale obbligatorie prima del merge. Gli esiti runtime e le prove dei tre provider restano distinti e non certificati da N6.
