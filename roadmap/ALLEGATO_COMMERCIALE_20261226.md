# Allegato commerciale separato — punti 12–16

**Archivio storico esclusivamente documentale.** Fonte canonica: [#182, commento 8078718995](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/182#issuecomment-8078718995). Richiamo [#181, commento 8078726538](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/181#issuecomment-8078726538). Il proprietario ha confermato il 26/12/2026 ore 00:32 CET la registrazione permanente separata, non lo sviluppo. Riferimento: [mandato generale 1–11](MANDATO_COMPLETAMENTO_FUNZIONALE_20261225.md).

La trascrizione conserva una proposta storica e non concede autorizzazioni operative, commerciali o finanziarie. Le attività commerciali #89 e #149 restano separate e sospese; #182 è la sede documentale. Non costituisce attestazione di idoneità commerciale, conformità normativa o copertura contrattuale, né modifica i giudizi già registrati nella #182. Nessun gateway o wallet attivato, nessuna implementazione, nessuna spesa, nessuna vendita, nessun pagamento. 20 PR preliminari sono una sola stima ipotetica del progetto gateway separato, non aggiunte alla roadmap SIMMER-MASTER (78 principali, 11 condizionali perseguibili, 8 sospese). 

## Tracciabilità documentale

| Punto | Requisito conservato | Responsabile / stato | Dipendenze ed evidenze |
|---|---|---|---|
| 12 | USDT-PAY-SERVER, BYOK, Rabby Wallet, Polygon, distinzione test/produzione | Sviluppo NON ASSEGNATO; proposta documentata; prove NOT_RUN | #182 allegato 12; nessuna compatibilità o idoneità certificata, indirizzo non configurato. |
| 13 | Architettura e audit iniziale; stima 20 PR preliminari | Sviluppo NON ASSEGNATO; proposta documentata; prove NOT_RUN | #182 allegato 13; compatibilità, licenze, costi e riuso da valutare; nessuna PR applicativa approvata. |
| 14 | Checkout, verifica, licenze, isolamenti e condizioni di distribuzione | Sviluppo NON ASSEGNATO; proposta documentata; prove NOT_RUN | #182 allegato 14; requisiti normativi, fiscali, contrattuali e privacy da verificare separatamente. Nessuna vendita autorizzata. |
| 15 | Separazione progetti, tracciabilità e conteggi | Registrazione documentale soltanto; implementazione NON ASSEGNATA | #182 allegato 15; #89/#149 separate. Nessuna modifica DAG/78 unità. |
| 16 | Autorizzazione attuale e verifica futura | Solo archivio; sviluppo NON AUTORIZZATO; prove NOT_RUN | #182 allegato 16; eventuali future attività richiederebbero separata autorizzazione e verifica di conformità. |

Dot è responsabile della sola archiviazione autorizzata; il titolare resta responsabile di eventuali nuove decisioni. Nessun incarico di sviluppo assegnato a Dot, Claude o altri agenti. Le condizioni e i criteri di prova storici sono conservati nel testo originale; non vengono qui trasformati in un piano esecutivo o in istruzioni da eseguire.

## Testo originale integrale della #182

## Mandato del proprietario · 26 dicembre 2026 · Allegato commerciale, punti 12–16

Integra il [mandato generale, punti 1–11](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8078674578) e il [coordinamento #181](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/181#issuecomment-8078682607). Riferimenti commerciali #89, #149 e #182. **Solo documentazione e pianificazione.** Restano valide le decisioni precedenti su licenze, distribuzione, DNS, aggiornamenti e canali di vendita. Questa proposta non supera eventuali giudizi di non idoneità commerciale.

### 12. USDT-PAY-SERVER e modello di vendita

Obiettivo futuro: vendere licenze di SIMMER-MASTER con account e credenziali API propri di ciascun cliente (BYOK). La variante preferita #182 prevede installazione su PC o VPS compatibile scelto dal cliente. Eventuali offerte SaaS o con hosting gestito restano varianti da valutare separatamente. Il gateway riguarda il pagamento della licenza software, esclusivamente separato da conti, saldi e ordini dei provider.

| Parametro | Configurazione di riferimento |
|---|---|
| Wallet del venditore | Rabby Wallet, indirizzo pubblico configurabile successivamente dalla dashboard amministrativa |
| Rete prevista | Polygon PoS, USDT ERC-20. TRON escluso dalla prima fase |
| Sviluppo e prove future | Polygon Amoy, chain ID 80002, token ERC-20 fittizio che simula USDT, nessun valore reale |
| Produzione | Polygon PoS, chain ID 137, disabilitata |
| Gas | POL. Costi di rete variabili da verificare, nessuna commissione applicativa del gateway |
| Custodia | Accredito diretto all'indirizzo del venditore sotto il suo esclusivo controllo. Nessuna custodia di fondi dei clienti |
| Segreti | Nessuna chiave privata del wallet o seed phrase richiesta, trasmessa o memorizzata dal server |
| Costi | Budget reale 0 €, nessun abbonamento esterno obbligatorio |

### 13. Architettura e audit iniziale

Stack proposto: Python e FastAPI per il gateway, Web3.py per osservare la blockchain, PostgreSQL per fatture, clienti, licenze e transazioni, React per checkout e dashboard amministrativa, Docker per distribuzione portabile tra VPS, HTTPS per le comunicazioni, MCP con OAuth per la gestione autorizzata tramite ChatGPT e Claude.

Il monitoraggio H24 dovrà funzionare autonomamente usando l'indirizzo pubblico, anche a Rabby e client AI chiusi. Prima dello sviluppo valutare BTCPay Server e alternative EVM open source per riutilizzare componenti compatibili. Documentare supporto effettivo Polygon/ERC-20, licenze di riuso e distribuzione, manutenzione, dipendenze, costi e limiti. Nessuna compatibilità presunta. Le **20 PR preliminari** del gateway restano un'ipotesi separata con adattatore Polygon al posto di TRON.

### 14. Checkout, verifica e licenze

1. Il cliente si registra, sceglie prodotto e licenza. Il checkout genera una richiesta di pagamento identificabile con importo, rete, token, destinatario e scadenza.
2. Il cliente trasferisce direttamente al wallet del venditore. Il server osserva la rete senza detenere o trasferire fondi.
3. Il gateway verifica autonomamente rete, contratto del token previsto, destinatario, importo e conferme. Prevedere gestione di riorganizzazioni della catena, ritardi, pagamenti ambigui, duplicati, parziali, scaduti e non riconciliati. Una singola transazione non deve generare licenze multiple. Nessuna attivazione sulla sola dichiarazione del cliente.
4. Dopo conferma e riconciliazione univoca, attivare automaticamente la licenza una sola volta e aggiornare lo stato nel gestionale. In test esclusivamente licenze fittizie.
5. Prevedere licenze mensili, annuali e permanenti configurabili, rinnovi, scadenze, sospensione, revoca, aggiornamenti e dashboard amministrativa. Riconciliare durata e livelli Standard/Unlimited della #182 senza fissare prezzi o condizioni commerciali.
6. Garantire isolamento tra clienti, separazione degli accessi e migrazione tra VPS con conservazione dello storico. Il gateway non riceve le credenziali dei provider dei clienti. L'attivazione di una licenza non attiva LIVE né autorizza operazioni finanziarie.

Prima di qualsiasi commercializzazione verificare requisiti normativi, fiscali, contrattuali, privacy e condizioni dei provider e dei canali di distribuzione. Nessuna vendita autorizzata da questo allegato.

### 15. Separazione e tracciabilità

Progettare repository, roadmap, credenziali e cicli di rilascio indipendenti. Collegare i due prodotti tramite interfacce documentate per licenze e stato dei pagamenti. Gateway riutilizzabile per altri software del proprietario. Quantificare separatamente integrazione commerciale e licenze, eliminando sovrapposizioni con #149 e #182. Non sommare le 20 PR alle stime operative di SIMMER-MASTER.

Conservare le **78 unità**, le condizionali e il DAG invariati. Nessuna nuova unità approvata. Nella documentazione permanente collegare questo allegato ai punti 1–11 come obiettivo commerciale separato. Per ogni requisito registrare fonte, responsabile quando assegnato, stato, dipendenze, eventuali PR, criteri di prova ed evidenze. Stato iniziale dei punti 12–16: proposta documentata, sviluppo non assegnato, prove non eseguite.

### 16. Autorizzazione attuale e verifica futura

Si autorizzano esclusivamente registrazione documentale, riconciliazione e pianificazione architetturale. Nessuna creazione del repository del gateway, implementazione, installazione, servizio, acquisto, collegamento di wallet, pagamento reale o attivazione Mainnet. Indirizzo da configurare in futuro, nessun dato sensibile nei registri.

Solo dopo separata autorizzazione allo sviluppo, verificare su Amoy con token fittizio il percorso checkout → conferma → licenza, i casi negativi, la ripresa dopo riavvio e la portabilità. Prima di ogni merge, revisione indipendente in sessione separata sul commit finale e CI verde, con controllo post-merge. Nessuna autocertificazione. Nessun pagamento reale prima della certificazione e di esplicita autorizzazione successiva.

Lo sviluppo principale già approvato di SIMMER-MASTER prosegue autonomamente, senza attendere Claude né introdurre dipendenze commerciali. Restano validi i punti 1–11, compreso il requisito LIVE storico distinto e non soddisfatto.

**LIVE OFF · MAINNET WRITE OFF · Gateway Mainnet disabilitato · Budget reale 0 €.**
