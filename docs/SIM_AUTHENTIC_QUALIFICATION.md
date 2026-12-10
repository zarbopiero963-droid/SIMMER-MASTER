# R33 · Qualifica del DEMO SIM via MCP

Perimetro: HRM-11/13 e schede PR-09/10/19/21 della [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88). La #87 è integrata su develop: non ha attestato scritture autentiche né modificato la pausa.

1. Qualificare le condizioni di scrittura esplicita `venue=sim` con l'agente e il bearer già autorizzati. Se la pausa non ammette SIM o non esiste una prova ufficiale di eccezione, la prova dispositiva resta bloccata. Non mutare la pausa, non introdurre fallback o requisiti di acquisto.
2. Verificare che un esito ambiguo non venga ritentato. Riconciliare solo un ordine con legame certo a mercato, esito, agente, record del registro Simmer e intento locale; risultati mancanti o indisponibili non valgono come zero.
3. Una volta qualificato il percorso, eseguire BUY YES/NO e SELL parziale/totale su un campione dinamico, solo $SIM entro saldo e limiti effettivi. Per ogni caso conservare risposte, saldo iniziale/finale, importo e quantità, posizione, commissioni e P&L, identificativo e voce del registro. Conservare valori sensibili in privato e pubblicare evidenze redatte.
4. Registrare SHA, CI e revisione indipendente. Dichiarare esecuzione autentica soltanto con ricevuta del provider e riconciliazione verificata. Alla partenza della PR: zero scritture SIM, LIVE OFF, nessun nuovo HARD REAL.
