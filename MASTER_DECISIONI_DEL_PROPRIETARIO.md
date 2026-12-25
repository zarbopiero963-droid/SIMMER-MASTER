# MASTER DECISIONI DEL PROPRIETARIO

## SM-DEC-0001 · Simmer Pro e wallet gestito

- **Stato:** ACTIVE fino a esplicita revoca del proprietario.
- **Data e provenienza:** 3 dicembre 2026, istruzione diretta di Piero Zarbo nella conversazione di progetto ChatGPT (UTC+01:00).
- **Baseline immutata:** [Roadmap V3.1 congelata](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0078ab90310c6bcb4ac3f9d722b2bad818f95b/MASTER_ROADMAP.md). Questa decisione è un addendum, non riscrive il commit congelato né rimuove capacità.
- **PR interessate:** PR01–PR26; verifiche trasversali Free/Pro/Elite. In particolare PR05–PR10 (idempotenza, ordini, portafoglio, esposizione), PR12 (multi-agent/strategia), PR13 (confine wallet e riscatto reale), PR15–PR18 (gateway, collaudo e operatività), PR19–PR26 (wallet, firma, P&L, settlement, venue e gate finanziari).
- **Tracciabilità:** [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2) · [Roadmap](MASTER_ROADMAP.md) · [Governance](roadmap/GOVERNANCE.md) · [Matrice piani](PLAN_REQUIREMENTS_MATRIX.csv) · [Schede esecutive](roadmap/pr_specs).

### Testo della decisione autorizzata

> SIMMER MASTER — CONFIGURAZIONE OPERATIVA INIZIALE
>
> Mantieni integralmente lo sviluppo delle 26 PR previste dalla roadmap V3.1, senza eliminare alcuna funzionalità.
>
> La configurazione operativa iniziale deve essere compatibile con il piano Simmer Pro da 19 USD/mese.
>
> Wallet
>
> - Utilizzare come configurazione predefinita il wallet gestito direttamente da Simmer.
> - Consentire a più agenti e strategie di utilizzare il wallet Simmer condiviso, nei limiti supportati dal provider.
> - Separare contabilmente operazioni, esposizione, rischio e risultati di ciascun agente.
> - Gestire il capitale condiviso evitando sovrapposizioni, doppie allocazioni e conflitti tra agenti.
> - Implementare integralmente le funzionalità wallet delle PR19–PR26, mantenendo disabilitate quelle relative ai wallet privati e ai wallet dedicati per singolo agente.
> - Rendere queste funzionalità attivabili successivamente tramite configurazione e autorizzazione esplicita, senza riscrivere il software.
>
> Compatibilità operativa
>
> Verificare tutte le funzionalità rispetto ai piani Free, Pro ed Elite, indicando chiaramente quelle disponibili con il piano Pro.
>
> Il software deve supportare SIM e LIVE con il wallet gestito Simmer, senza richiedere obbligatoriamente wallet esterni o dedicati.
>
> La modalità LIVE deve rimanere disabilitata fino alla certificazione finale e alla mia esplicita autorizzazione.
>
> Non acquistare abbonamenti, non effettuare depositi e non utilizzare denaro reale durante lo sviluppo.
>
> Prosegui autonomamente fino alla PR26, senza interrompere il lavoro per questo mandato integrativo.
>
> SIMMER MASTER — MASTER DECISIONE DEL PROPRIETARIO
>
> Configurazione operativa iniziale: Simmer Pro e wallet gestito
>
> Registra integralmente questa decisione nel documento ufficiale MASTER DECISIONI DEL PROPRIETARIO su GitHub, nella MASTER ISSUE e nei riferimenti pertinenti della roadmap V3.1.
>
> Questa decisione è permanente e vincolante fino a mia esplicita revoca.
>
> 1. Sviluppo integrale
>
> - Confermo lo sviluppo completo di tutte le 26 PR.
> - Nessuna funzionalità deve essere eliminata, ridotta o rinviata a una futura roadmap.
> - Le PR19–PR26 devono essere sviluppate integralmente.
>
> 2. Configurazione operativa predefinita
>
> La prima versione operativa di SIMMER MASTER deve utilizzare:
>
> - Piano Simmer Pro da 19 USD/mese.
> - Wallet gestito direttamente da Simmer.
> - Modalità SIM.
> - Modalità LIVE, attivabile esclusivamente dopo certificazione e mia autorizzazione.
> - Più agenti e strategie sul wallet gestito Simmer, nei limiti effettivamente supportati dal provider.
>
> 3. Funzionalità inizialmente disabilitate
>
> Devono essere implementate, collaudate dove possibile in sicurezza, ma disabilitate per impostazione predefinita:
>
> - Wallet privati.
> - Wallet esterni.
> - Wallet dedicati per ogni agente.
> - Gestione autonoma delle chiavi private.
> - Firma autonoma tramite wallet esterni.
> - Funzionalità che richiedono obbligatoriamente il piano Elite.
>
> La futura attivazione deve essere possibile tramite configurazione e autorizzazione esplicita, senza modifiche strutturali al software.
>
> 4. Gestione del capitale condiviso
>
> Implementare:
>
> - Contabilità separata per agente e strategia.
> - Budget personalizzati.
> - Limiti di esposizione individuali e globali.
> - Profitto e perdita per agente.
> - Prenotazione del capitale disponibile.
> - Prevenzione della doppia allocazione.
> - Gestione della concorrenza tra agenti.
> - Riconciliazione centralizzata del wallet Simmer.
>
> La separazione contabile interna non deve essere presentata come separazione effettiva dei fondi in wallet indipendenti.
>
> 5. Compatibilità Simmer Pro
>
> Verificare e documentare per ogni funzionalità:
>
> - Disponibilità Free, Pro ed Elite.
> - Compatibilità SIM e LIVE.
> - Compatibilità con wallet gestito Simmer.
> - Eventuali limitazioni API.
> - Rate limit.
> - Numero di agenti consentiti.
> - Limiti operativi e finanziari.
> - Eventuali dipendenze da wallet esterni o dedicati.
>
> L'obiettivo è ottenere la massima operatività possibile con il solo piano Pro da 19 USD/mese, senza promettere funzionalità non supportate dal provider.
>
> 6. Vincoli permanenti
>
> - Nessun acquisto automatico di abbonamenti.
> - Nessun deposito automatico.
> - Nessun trading reale durante lo sviluppo.
> - LIVE disabilitato fino alla certificazione finale e alla mia esplicita autorizzazione.
> - Nessuna nuova spesa.
> - Nessuna riduzione della roadmap.
> - Nessuna interruzione dello sviluppo autonomo.
>
> 7. Registrazione ufficiale
>
> Assegna a questa decisione un identificativo univoco nel registro MASTER DECISIONI DEL PROPRIETARIO.
>
> Registra:
>
> - Testo integrale della decisione.
> - Data e provenienza dell'autorizzazione.
> - Stato ACTIVE.
> - PR interessate.
> - Requisiti di implementazione.
> - Criteri di collaudo.
> - Riferimenti incrociati alla roadmap V3.1.
>
> Pubblica il commit su GitHub e comunicami il link permanente e lo SHA.
>
> Verifica la conformità delle PR già integrate e correggi eventuali incompatibilità nelle successive PR, senza perdere il lavoro completato.
>
> Continua autonomamente fino alla PR26, senza attendere ulteriori conferme ordinarie.
>
> Questa decisione integra la roadmap V3.1 e prevale sulle precedenti disposizioni incompatibili relative alla configurazione operativa iniziale, senza revocare i vincoli di sicurezza. Appena trascrivi dimmelo ed continua con il lavoro in autonomia

### Requisiti attuativi e collaudo

| Area | Requisito e prova |
| --- | --- |
| Profilo iniziale | Pro + wallet gestito come default di progetto; SIM predefinito. Il profilo Pro non è un acquisto né prova di entitlement. Nessuna dipendenza obbligatoria da wallet esterni. |
| Piano e modalità | Per ciascuna capacità registrare Free/Pro/Elite, SIM/LIVE, gestito/esterno/dedicato, costo, quota, agenti, limiti e sorgente datata. Verificare entitlement osservati senza dedurli da un 403; classificare quanto non accertato. |
| Capitale | Una fonte centrale per saldo, prenotazioni ed esposizione; attribuzione per coppia agente/strategia e riconciliazione con ricevute del wallet condiviso. Test con richieste concorrenti sullo stesso saldo: zero doppie allocazioni, zero sforamenti individuali o globali, somma delle partizioni riconciliata con il totale. |
| Recovery | In caso di timeout o esito ambiguo, mantenere la riserva finché l'esito non è riconciliato; riavvio e retry non duplicano riserve, P&L o movimenti. Testare chiusure parziali, rilasci e riconciliazione separata SIM/LIVE. |
| Wallet e autorizzazione | PR19–PR26 integre. Privati/esterni/dedicati, chiavi/firma autonoma e sole capacità Elite: implementazione e prove sicure, default OFF, con attivazione separata lato server e verifica di autorizzazione ed entitlement. L'assenza del piano non è una ragione per omettere il codice o simulare un PASS. |
| LIVE | Supporto progettato per wallet gestito dove confermato dal provider; default OFF e fail-closed. Testare il rifiuto senza attestazione della certificazione finale e senza autorizzazione esplicita del proprietario, anche in caso di override client, configurazione incompleta o cambio account. Nessuna prova con denaro reale durante lo sviluppo. |
| Evidenze | Collaudi software ordinari sul ramo di sviluppo. SIM autentico/OPENCLAW e audit fine ciclo non equivalgono a fixture. Nessun acquisto, pagamento per superare una quota, deposito o distribuzione in produzione. |

**Riferimenti provider:** [FAQ Simmer](https://docs.simmer.markets/faq) e [API overview](https://docs.simmer.markets/api/overview). La FAQ documenta Pro a 19 USD/mese con 10 agenti e cita wallet per agente nel livello Elite; non prova portata e permessi effettivi del wallet gestito per uno specifico account/venue. Separazione contabile interna ≠ segregazione dei fondi. Non trasferire al profilo iniziale dati, quote o capacità di una venue non verificata.

### Verifica di compatibilità iniziale delle PR già integrate

Verifica documentale e statica sul [ramo di sviluppo a PR08](https://github.com/zarbopiero963-droid/SIMMER-MASTER/tree/f2409df43247651882333a31856d48571b29b5d4); non è un collaudo con un account Pro.

| PR | Riscontro | Azione prevista |
| --- | --- | --- |
| PR01–PR04 | Baseline e integrazioni di lettura non richiedono wallet esterni; non provano quota, permessi o capacità di un account Pro. | Conservare i controlli; aggiungere l'evidenza distinta per piano e modalità lungo le PR pertinenti e nel collaudo finale. |
| PR05 | Il journal separa scope e idempotenza, ma **non** prenota un saldo centrale tra agenti. Uno scope locale non è un wallet separato. | Riutilizzare il journal; introdurre un ledger comune con riserva transazionale e concorrenza verificata in PR10/12/19–22. |
| PR06 | Il percorso ordini è SIM-only e la rete di scrittura non è attivabile via CLI. Il permesso corrente di un singolo intento non è un gestore multi-agent. | Preservare il limite durante lo sviluppo; applicare prenotazione e riconciliazione centralizzate prima di ogni percorso condiviso, senza rendere obbligatorio un wallet esterno. |
| PR07 | Portafoglio e cashout sono circoscritti a SIM; letture aggregate senza contratto di proprietà/credenziale osservato restano bloccate. | Non usare totali aggregati per attribuire fondi o P&L a singoli agenti. PR12/19–23 aggiungono attribuzione, ripartizione e riconciliazione, con scope provider espliciti. |
| PR08 | Correct Score e Dutching sono anteprime locali senza invio. La spesa stimata non è un impegno di capitale. | Riservare il budget solo in un percorso esplicitamente autorizzato; riconciliare ogni gamba e non inferire atomicità o riuso del saldo dopo timeout. |

**Conclusione:** nessun obbligo precedente di usare wallet privati/dedicati è stato rilevato nei flussi integrati. Il profilo Pro con budget condiviso gestito non è ancora implementato né certificato. Le lacune sopra rimangono condizioni di accettazione delle successive PR e del collaudo finale; non riducono le 26 PR e non cambiano la sequenza.

## Registro delle decisioni operative precedenti

Le autorizzazioni originali sono messaggi diretti del proprietario Piero Zarbo nella conversazione di progetto ChatGPT del 3 dicembre 2026 (UTC+01:00). Sotto sono identificati i messaggi con titolo e citazione; non si pubblicano link a conversazioni private, identificativi interni o dati di account. I riferimenti GitHub sono riscontri pubblici, non un sostituto dell'autorizzazione originale.

### SM-DEC-0002 · Identità GitHub noreply obbligatoria

**SUPERSEDED da SM-DEC-0003.** Origine: messaggi del proprietario «SIMMER MASTER — CHIUSURA V3.1», punto 3, e «Prosegui autonomamente con lo sviluppo di SIMMER MASTER», che chiede di preservare l’identità noreply. L'obbligo riguardava i nuovi commit e non autorizzava riscritture. Era annotato nel corpo storico della [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2).

### SM-DEC-0003 · Revoca del vincolo noreply

**ACTIVE.** Origine: «SIMMER MASTER — SEMPLIFICAZIONE OPERATIVA DEFINITIVA»: «Revoco il requisito obbligatorio dell'identità GitHub noreply.» Si può pubblicare tramite il connettore GitHub autorizzato. La revoca non autorizza a esporre email personali, chiavi o credenziali, né a riscrivere la cronologia.

### SM-DEC-0004 · Sviluppo autonomo sequenziale

**ACTIVE.** Origine: «SIMMER MASTER — SVILUPPO SEQUENZIALE AUTONOMO»: «Da questo momento lavora su una sola PR alla volta, rispettando l'ordine e le dipendenze della roadmap V3.1.» L’avvio dello sviluppo era stato autorizzato nel precedente messaggio «SIMMER MASTER — AVVIO SVILUPPO», a partire da PR02. Il parallelismo delle ondate resta storico e non operativo. Nessuna conferma ordinaria tra PR; mantenere staging ed evidenze, non aprire PR di sviluppo parallele. I collaudi esterni per PR del mandato sequenziale sono superati limitatamente da SM-DEC-0005.

### SM-DEC-0005 · Integrazione di sviluppo e certificazione esterna finale

**ACTIVE.** Origine: «SIMMER MASTER — NUOVO MANDATO OPERATIVO DEFINITIVO»: «Revoco il precedente obbligo di attendere Atlas, l'audit indipendente e la certificazione esterna prima di avanzare con ogni singola PR.» Le PR PR02–PR26 si integrano soltanto su `develop/simmer-v31` con i necessari controlli software e CI verdi per lo SHA. Il collaudo con OpenClaw/Atlas, l’audit indipendente e la certificazione esterna integrale sono **DEFERRED** fino a PR26; nessuna fixture vale come prova autentica. Produzione e LIVE restano disabilitati; nessuna spesa. [Attuazione iniziale su GitHub](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7388126481).

### SM-DEC-0006 · MASTER ISSUE come stato operativo corrente

**ACTIVE.** Origine: «SIMMER MASTER — ALLINEAMENTO MASTER ISSUE», punti 1–12. La [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2) espone in testa il mandato vigente, i collegamenti alla baseline V3.1 congelata e una checklist delle 26 schede con stato distinto per sviluppo, integrazione e certificazione. Aggiornare dopo ogni merge verificato; conservare i mandati superati come storico. Nessuna riduzione della roadmap, nessuna pausa e nessun cambio al profilo SM-DEC-0001.

## SM-DEC-0007 · Implementazione basata sulla documentazione ufficiale

- **Stato:** ACTIVE.
- **Data e provenienza:** 4 dicembre 2026 (UTC+01:00), mandato diretto del proprietario Piero Zarbo nella conversazione di progetto ChatGPT, «SIMMER MASTER — MANDATO AGGIUNTIVO: IMPLEMENTAZIONE BASATA SULLA DOCUMENTAZIONE UFFICIALE».
- **Validità:** permanente fino a revoca esplicita. Integra SM-DEC-0001, SM-DEC-0004, SM-DEC-0005 e SM-DEC-0006 senza cambiare la baseline V3.1 congelata.
- **Perimetro:** tutte le 26 schede e il codice PR02–PR26; review retroattiva di tutte le PR integrate e correzioni prima della certificazione finale. GitHub resta l'unico archivio ufficiale del progetto: nessuna dipendenza da Google Drive, nessun trasferimento richiesto a Drive.

### 1. Consultazione obbligatoria

Prima di implementare **ogni funzionalità**, leggere integralmente la documentazione ufficiale pertinente già archiviata in SIMMER MASTER: documentazione Simmer, OpenAPI e REST API; documentazione e codice sorgente ufficiale SDK Python; documentazione e codice sorgente ufficiale MCP disponibile; wallet e autenticazione; piani Free, Pro ed Elite; esempi ufficiali di richieste e risposte; mercati, ordini, posizioni, rischio e settlement. La roadmap interna non sostituisce le fonti originali. Collegare per ogni capacità il riferimento puntuale alla copia archiviata e, quando disponibile, alla fonte ufficiale.

### 2. Integrazione effettiva

Per ogni funzionalità tecnicamente supportata da Simmer, implementare il collegamento effettivo, rispettando endpoint ufficiali, metodi HTTP, parametri obbligatori e facoltativi, schemi di richiesta e risposta, autenticazione e autorizzazioni, rate limit, errori, idempotenza, unità e precisione, compatibilità SIM/LIVE e wallet gestito Simmer. Le fixture sono prove sintetiche, non sostituti permanenti di integrazioni autentiche. L'esistenza dell'adattatore non implica che la capacità sia abilitata sull'account o abbia superato un collaudo autentico. Nessuna autorizzazione a eseguire operazioni finanziarie reali; conservare i blocchi di configurazione e runtime.

### 3. Revisione retroattiva

Riesaminare ogni PR integrata confrontando il codice effettivo con le fonti ufficiali: funzionalità solo fixture, endpoint scollegati, parametri mancanti, risposte statiche, placeholder, funzionalità parziali, blocchi di autorizzazione, divergenze REST/SDK/MCP e capacità documentate non implementate. Registrare ogni lacuna e la correzione pianificata prima della certificazione finale, distinguendo osservazioni verificabili da ipotesi o audit ancora da fare.

### 4. Priorità funzionali

BUY e SELL YES/NO, stake personalizzati, Correct Score, Dutching, cashout parziale e totale, stop-loss e take-profit, ordini singoli e multipli, batch, posizioni, WebSocket ed eventi, strategie personalizzate H24, multi-agent e multi-strategy, capitale condiviso e contabilità individuale, wallet gestito Simmer e compatibilità documentata con il profilo Pro da 19 USD/mese, senza assumere entitlement.

### 5. Matrice di tracciabilità obbligatoria

Per **tutte le 367 voci censite e tutti i 137 contratti MCP progettati**, registrare: fonte ufficiale e riferimento; endpoint o metodo SDK; file, funzione o classe responsabile; tool MCP se applicabile; stato di implementazione; compatibilità Free/Pro/Elite, SIM/LIVE e wallet; test sintetico, test autentico, evidenza verificabile e limitazioni. Rendere esplicita la corrispondenza tra voci e contratti senza sommare duplicati come capacità indipendenti. Usare **IMPLEMENTED_PROVIDER**, **IMPLEMENTED_LOCAL**, **FIXTURE_ONLY**, **PARTIAL**, **BLOCKED_AUTHORIZATION**, **BLOCKED_PLAN**, **BLOCKED_PROVIDER_CONTRACT**, **NOT_SUPPORTED**, **NOT_IMPLEMENTED**, **VERIFIED_AUTHENTIC**. Tenere separati stato del codice e verifica; nessun PASS generico. Non assegnare VERIFIED_AUTHENTIC senza la relativa prova sul commit appropriato.

### 6. Documentazione insufficiente

Se le fonti archiviate sono incomplete, ambigue o obsolete, consultare le fonti ufficiali Simmer aggiornate. Archiviare su GitHub le nuove fonti o i relativi riferimenti consentiti dalla licenza, con data, versione, URL e SHA-256; preservare gli originali. Non inventare endpoint, parametri, risposte o funzionalità. Registrare divergenze e limiti osservati senza dedurre il supporto effettivo del conto.

### 7. Condizioni di completamento

Il semplice merge delle 26 PR non costituisce completamento funzionale. Risolvere prima della certificazione finale tutte le lacune tecnicamente risolvibili: nessuna funzionalità supportata deve restare esclusivamente fixture o placeholder. Documentare le limitazioni effettive del provider con evidenze ufficiali. Il collaudo esterno finale rimane dopo PR26 e non va dichiarato superato da prove sintetiche.

### 8. Vincoli permanenti

Nessuna riduzione della roadmap; sviluppo integrale autonomo delle 26 PR senza interruzioni ordinarie. Profilo iniziale Simmer Pro (19 USD/mese documentati) con wallet gestito predefinito; wallet privati e dedicati implementati ma inizialmente disabilitati. SIM predefinito, LIVE OFF, nessun denaro reale, nessun deposito, nessuna nuova spesa o upgrade, nessun caricamento di credenziali e nessuna promozione prima dei gate e delle autorizzazioni applicabili. Pubblicare decisione e stato operativo nella [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2), con evidenze e commit verificabili.


## SM-DEC-0008 · MCP remoto e integrazione ChatGPT

**Stato: ACTIVE.** Decisione del proprietario del 4 dicembre 2026 (Europe/Rome), dalla conversazione privata ChatGPT sul progetto. Permanente fino a revoca esplicita; integra SM-DEC-0001, SM-DEC-0005 e SM-DEC-0007. Non autorizza in questo momento accesso a VPS/account, endpoint pubblici, nuovi segreti, upgrade, spese o transazioni reali.

[Criteri di accettazione e casi HRM-01–HRM-24](roadmap/HARD_REAL_MCP.md). I 24 casi sono inizialmente tutti NOT_RUN. La PR26 apre il consolidamento; la certificazione non scatta dal solo merge.

### 1. Obiettivo operativo

SIMMER MASTER dovrà essere installabile sulla VPS Atlas/PrimeClaws e utilizzabile direttamente da ChatGPT tramite MCP remoto, senza necessità di interagire con la chat OpenClaw.

Il software dovrà funzionare autonomamente H24 anche quando ChatGPT è chiuso.

### 2. Compatibilità dei client

Prevedere e verificare la compatibilità con:

- ChatGPT.
- OpenClaw.
- Claude.
- Codex.
- Client MCP standard.
- Applicazioni Python esterne.

Verificare la documentazione ufficiale aggiornata, i piani richiesti e le limitazioni effettive di ciascun client.

### 3. Infrastruttura MCP

Implementare e completare:

- MCP STDIO.
- MCP Streamable HTTP remoto.
- HTTPS e certificati TLS.
- Autenticazione sicura compatibile con i client.
- OAuth dove richiesto.
- Autorizzazioni granulari per strumento.
- Separazione READ, SIM e LIVE.
- Revoca degli accessi.
- Protezione delle credenziali.
- Gestione delle connessioni concorrenti.
- Rate limiting.
- Logging e audit trail.
- Persistenza e recovery automatico.
- Avvio automatico dopo riavvio VPS.
- Aggiornamento controllato da GitHub e rollback.

Non esporre pubblicamente endpoint privi di autenticazione.

### 4. HARD REAL TEST

Aggiungere una suite permanente HARD_REAL_MCP, distinta dai test sintetici e dalle fixture.

Collaudare realmente:

1. Installazione del software su Atlas.
2. Avvio del server MCP remoto.
3. Connessione HTTPS da un client esterno.
4. Autenticazione e autorizzazioni.
5. Collegamento autentico da ChatGPT, se supportato dal piano disponibile.
6. Collegamento autentico da OpenClaw.
7. Discovery degli strumenti MCP.
8. Invocazione effettiva degli strumenti autorizzati.
9. Letture autentiche dal provider Simmer.
10. Parità MCP, REST API e SDK Python.
11. Operazioni SIM autentiche, previa autorizzazione specifica.
12. Accessi concorrenti da client differenti.
13. Prevenzione delle operazioni duplicate.
14. Isolamento tra agenti e strategie.
15. Interruzione improvvisa del processo.
16. Riavvio e ripristino automatico.
17. Revoca delle autorizzazioni durante una sessione.
18. Disconnessione e riconnessione dei client.
19. Funzionamento autonomo senza ChatGPT connesso.
20. Collaudo continuativo H24 per almeno 24 ore.
21. Aggiornamento software e rollback.
22. Misurazione latenza p50, p95 e p99.
23. Misurazione CPU, RAM e stabilità.
24. Verifica dell'impossibilità di effettuare trading LIVE non autorizzato.

### 5. Criteri di certificazione

Ogni test deve riportare:

- Commit SHA esatto.
- Client e versione.
- Ambiente di esecuzione.
- Risultato atteso ed effettivo.
- Evidenza verificabile.
- Provenienza autentica o sintetica.
- Latenza.
- Stato PASS, FAIL, BLOCKED, NOT_SUPPORTED oppure NOT_RUN.

Nessuna fixture può sostituire un HARD REAL TEST.

Un collegamento MCP simulato non costituisce certificazione del collegamento autentico a ChatGPT.

### 6. Portabilità

Non rendere SIMMER MASTER dipendente esclusivamente da Atlas.

Garantire la possibilità di installazione su Linux, Windows, Docker, VPS e infrastrutture cloud compatibili.

Atlas rappresenta il primo ambiente operativo da collaudare.

### 7. Sequenza operativa

Prosegui autonomamente con PR23–PR26.

Integra questo nuovo requisito nella successiva fase di consolidamento funzionale e nella certificazione finale.

Non alterare la baseline storica congelata: aggiungi un'estensione tracciabile della roadmap e dei relativi criteri di accettazione.

Non dichiarare SIMMER MASTER definitivamente certificato finché i test autentici applicabili non sono superati.

Mantieni tutti i mandati precedenti, incluso SM-DEC-0007.

Nessuna nuova spesa, nessun acquisto di abbonamenti, nessuna esposizione pubblica non autorizzata, nessuna operazione con denaro reale.

LIVE OFF.

## SM-DEC-0009 · Certificazione matematica e test avversariali

**Stato: ACTIVE.** Decisione del proprietario del 4 dicembre 2026 (Europe/Rome), dalla conversazione privata ChatGPT sul progetto. Permanente fino a revoca esplicita. Tutti i mandati precedenti restano validi, incluse SM-DEC-0007 e SM-DEC-0008.

[Criteri di accettazione delle dieci suite HARD](roadmap/HARD_MATH_QA.md). Nuovi gate: NOT_RUN. Le suite dovranno essere implementate, eseguite e collegate a GitHub Actions e HARD_REAL_MCP nel consolidamento; la registrazione non equivale a completamento.

### 1. Suite permanenti

Implementare e mantenere:

- HARD_MATHEMATICAL
- HARD_ADVERSARIAL
- HARD_REGRESSION
- HARD_TIMEOUT
- HARD_CONCURRENCY
- HARD_RECOVERY
- HARD_PROVIDER_PARITY
- HARD_PROPERTY_BASED
- HARD_FUZZING
- HARD_STRESS

Distinguere sempre test sintetici, test matematici indipendenti e test autentici del provider.

### 2. Certificazione matematica Dutching

Verificare:

- Dutching da 2 fino al massimo numero di risultati supportati.
- Correct Score.
- Profitto netto equo.
- Stake personalizzati.
- Budget fisso.
- Commissioni di acquisto.
- Commissioni di vendita.
- Commissioni sul profitto, dove applicabili.
- Commissioni specifiche per mercato e venue.
- Costi fissi e variabili.
- Eventuali commissioni minime.
- Arrotondamenti degli stake e delle shares.
- Stake minimo e massimo.
- Precisione numerica.
- Slippage.
- Liquidità disponibile.
- Variazione dei prezzi.
- Risultati non coperti.
- Mercati non mutuamente esclusivi.
- Mercati non esaustivi.
- Annullamenti e rimborsi.
- Esecuzione parziale.
- Fallimento di una o più posizioni.
- Ricalcolo dopo esecuzione parziale.
- Profitto e perdita netti per ogni possibile esito.

Non assumere commissioni universali. Ricavare le formule dalla documentazione ufficiale e verificare la corrispondenza con le risposte autentiche del provider.

Non dichiarare profitto garantito quando esistono esiti non coperti, costi incerti o posizioni non eseguite.

### 3. Test matematici delle altre funzionalità

Verificare integralmente:

- BUY e SELL.
- Conversione quote, probabilità e shares.
- P&L realizzato e non realizzato.
- Cashout parziale e totale.
- Stop-loss.
- Take-profit.
- Esposizione complessiva.
- Capitale disponibile e riservato.
- Contabilità multi-agent e multi-strategy.
- Settlement.
- Rimborsi.
- Reward.
- Commissioni.
- Riconciliazione del saldo.
- Prevenzione del doppio conteggio.

Utilizzare un verificatore matematico indipendente dall'implementazione applicativa, con risultati attesi calcolati separatamente.

### 4. Test avversariali

Verificare:

- Input malformati.
- Valori negativi, nulli, NaN e infiniti.
- Overflow e perdita di precisione.
- Risposte provider incomplete o contraddittorie.
- Quote obsolete.
- Identificativi duplicati.
- Eventi fuori sequenza.
- Timestamp errati.
- Replay delle richieste.
- Race condition.
- Accessi concorrenti.
- Credenziali revocate.
- Scope non autorizzati.
- Manipolazione delle ricevute.
- Prompt injection attraverso dati esterni.
- Tentativi di aggiramento del blocco LIVE.

### 5. Timeout e resilienza

Collaudare:

- Timeout di connessione, lettura e scrittura.
- DNS non disponibile.
- Errori TLS.
- HTTP 429 e rate limiting.
- HTTP 500, 502, 503 e 504.
- Disconnessione WebSocket.
- Perdita della risposta dopo una richiesta.
- Esito di esecuzione ambiguo.
- Retry controllati.
- Backoff.
- Circuit breaker.
- Arresto forzato.
- Riavvio VPS.
- Database bloccato.
- Spazio disco esaurito.
- Recovery da checkpoint.
- Assenza di duplicazioni dopo recovery.

Non ripetere automaticamente operazioni con esito finanziario ambiguo senza riconciliazione.

### 6. Property-based testing e fuzzing

Generare almeno 100.000 combinazioni matematiche sintetiche riproducibili per Dutching e contabilità, con seed registrati.

Verificare invarianti matematiche, casi limite e distribuzioni casuali.

Conservare ogni controesempio trovato come test permanente di regressione.

### 7. Certificazione

Per ogni test registrare:

- Identificativo.
- Commit SHA.
- Input.
- Formula applicata.
- Risultato atteso.
- Risultato effettivo.
- Errore numerico.
- Tolleranza giustificata.
- Evidenza.
- Provenienza.
- Stato PASS, FAIL, BLOCKED, NOT_SUPPORTED o NOT_RUN.

Non utilizzare fixture come sostituti della certificazione autentica.

Integrare le suite nelle GitHub Actions e nella certificazione finale HARD_REAL_MCP.

Proseguire autonomamente con PR24–PR26 e completare questo mandato durante il consolidamento funzionale.

Nessuna nuova spesa, nessuna operazione con denaro reale. Eventuali operazioni SIM autentiche richiedono autorizzazione specifica.

LIVE OFF.

## SM-DEC-0010 · Riconciliazione integrale e roadmap definitiva residua

**Stato: ACTIVE.** Decisione del proprietario Piero Zarbo, autorizzata nella
conversazione diretta ChatGPT del 4 dicembre 2026 (Europe/Rome). Permanente
fino a revoca esplicita; mantiene integralmente validi i mandati precedenti.
La precedente stima di 8–12 PR è provvisoria e non limita il perimetro.
Completare #36 secondo i criteri già stabiliti. Da quel momento, nessuna
ulteriore PR funzionale prima di completare, pubblicare e comunicare questa
riconciliazione e la roadmap residua. Non modificare la baseline storica.

### 1. Riconciliazione integrale del codice

Analizzare il 100% del repository aggiornato su uno SHA esatto: 25 PR
software iniziali, tutti i consolidamenti, moduli Python, adattatori REST,
SDK e MCP, contratti/schemi/registri runtime, collegamenti, test e CI,
servizi/scheduler/infrastruttura, dipendenze/configurazioni, anomalie Atlas
e decisioni permanenti. Verificare che ogni componente sia effettivamente
collegato, raggiungibile, utilizzabile e correttamente integrato; la mera
presenza di codice non basta.

### 2. Riconciliazione completa dell'inventario

Completare 367/367 voci, 137/137 contratti canonici, tutti i supplementari
e tutti gli strumenti runtime effettivamente esposti. Per singola voce
indicare funzionalità prevista, fonte ufficiale, file/classe/funzione,
collegamenti REST/SDK/MCP, stato reale, Free/Pro/Elite documentati,
SIM/LIVE, wallet gestito/privato/dedicato, test presenti e mancanti,
lacune, dipendenze, limiti provider, intervento e PR futura assegnata.
Matrice operativa e baseline storica rimangono separate.

### 3. Classificazione obbligatoria

Usare IMPLEMENTED_PROVIDER, IMPLEMENTED_LOCAL, FIXTURE_ONLY, PARTIAL,
NOT_IMPLEMENTED, BLOCKED_AUTHORIZATION, BLOCKED_PLAN,
BLOCKED_PROVIDER_CONTRACT, NOT_SUPPORTED, VERIFIED_AUTHENTIC secondo
evidenze. Non equiparare fixture, file, schema o test sintetico alla
completezza. Per NOT_SUPPORTED citare evidenze ufficiali; non inventare
endpoint, capacità, commissioni o modalità.

### 4. Riconciliazione funzionale completa

Verificare, senza limitarsi alla lista: BUY/SELL YES e NO e stake, Correct
Score e Dutching/maximin, commissioni/arrotondamenti/slippage/liquidità e
limiti, cashout totale e parziale, SL/TP, entrate e uscite automatiche,
ordini singoli e multipli, batch, eseguiti parziali e ricalcolo, settlement
e rimborsi, prezzi/eventi/polling/WebSocket, strategie automatiche,
multi-agent/multi-strategy, contabilità condivisa e separazione dei capitali,
saldi/esposizioni/riserve/P&L, wallet gestiti/privati/dedicati,
sicurezza/autorizzazioni/revoche, persistenza/idempotenza/recovery,
MCP STDIO/Streamable HTTP, accesso ChatGPT/OpenClaw e altri client, H24,
Linux/Windows/Docker/VPS/cloud. Per ciascuna distinguere codice,
integrazione, infrastruttura e certificazione.

### 5. Riconciliazione integrale dei test

Inventariare FAST, HARD software, integration, regression, REST, SDK, MCP,
security; HARD_MATHEMATICAL, HARD_ADVERSARIAL, HARD_REGRESSION,
HARD_TIMEOUT, HARD_CONCURRENCY, HARD_RECOVERY, HARD_PROVIDER_PARITY,
HARD_PROPERTY_BASED, HARD_FUZZING, HARD_STRESS; tutti i 24 HARD_REAL_MCP,
esecuzione autonoma di almeno 24 ore consecutive e audit indipendente finale.
Verificare copertura effettiva oltre al conteggio esecuzioni; distinguere
duplicati, mancanti, incompleti, skip, non applicabili e fixture. Riprodurre
i corpus storici preservandoli e aggiungere corpus sul motore definitivo,
con oracoli separati, controesempi permanenti e prove riproducibili.

### 6. Registro completo delle lacune

Unificare tutte le lacune e le otto segnalazioni Atlas V32, con ID, descrizione,
gravità, priorità, funzionalità/contratti/moduli, dipendenze, correzione, test,
criterio oggettivo di chiusura, blocchi esterni e PR assegnata. Non escludere
lacune risolvibili per rispettare una stima precedente.

### 7. Roadmap definitiva delle PR residue

Solo dopo il riesame integrale, incluse tutte le voci canoniche,
supplementari e runtime, determinare numero e sequenza delle PR senza tetto.
Per ciascuna: numero progressivo, titolo, obiettivo, funzionalità, lacune,
inventario e contratti interessati, moduli, dipendenze, test nuovi e da
rieseguire, collaudi autentici, accettazione, evidenze, autorizzazioni.
Includere PR soltanto di test, sicurezza, integrazione, infrastruttura,
recovery e certificazione dove necessarie.

### 8. Documentazione permanente GitHub

Pubblicare e mantenere `MASTER_RECONCILIATION_REPORT.md`,
`MASTER_OPERATIONAL_MATRIX.csv`, `MASTER_GAP_REGISTER.csv`,
`MASTER_TEST_COVERAGE.csv`, `MASTER_REMAINING_PR_ROADMAP.md`,
`MASTER_CERTIFICATION_MATRIX.csv` o estensioni equivalenti senza
duplicazioni incoerenti. Collegare MASTER ISSUE #2 e questo registro.
Ogni documento indica SHA esatto, evidenze e stato verificabile.

### 9. Rapporto prima di riprendere PR funzionali

Comunicare conteggi delle funzionalità complete, parziali, mancanti,
fixture, bloccate e non supportate, lacune risolvibili, test implementati e
mancanti, stato delle dieci HARD e 24 HARD_REAL_MCP, numero e sequenza
completa delle PR e criteri finali. Nessuna percentuale senza denominatore
verificabile.

### 10. Autorizzazione operativa e vincoli

Dopo pubblicazione e rapporto, proseguire autonomamente una PR alla volta,
senza conferma ordinaria. Conservare autorizzazioni specifiche per operazioni
SIM autentiche, installazioni esterne, esposizione remota e ogni nuovo
permesso o risorsa. Nessun rilascio, nuova spesa, deposito o denaro reale.
LIVE OFF. Obiettivo: zero lacune tecnicamente risolvibili e limitazioni
esterne tutte documentate, non un numero prestabilito di PR.

## SM-DEC-0011 · Completamento e portabilità universale

Stato: **ACTIVE**. Fonte: mandato del proprietario del 5 dicembre 2026,
[MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7434501709).
La sequenza prosegue oltre R21 senza tetto. Un solo motore e ledger Python,
adattatore JS per Sites/preparazione plugin privato, profili client e hosting
intercambiabili, SQLite/PostgreSQL con migrazione lossless e writer esclusivo.
Far riferimento al [piano operativo](roadmap/UNIVERSAL_PORTABILITY.md), senza
allentare autorizzazioni, riscrivere baseline o promuovere prove locali.
Nessuna spesa, esposizione o deployment esterno; LIVE OFF e HRM-05 aperto.

## Riferimento documentale · mandato generale del 25 dicembre 2026

Il [registro permanente degli 11 punti](roadmap/MANDATO_COMPLETAMENTO_FUNZIONALE_20261225.md)
conserva il mandato integrale del proprietario, l'indice dei requisiti con
rinvio alla matrice canonica #226, stati, evidenze e prove residue, e il
collegamento al DAG approvato. Fonte: [#88, mandato originale](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8078674578).
È un archivio documentale, non una nuova unità o una modifica delle 78
unità approvate. Nessuna certificazione implicita; requisito LIVE storico
non soddisfatto, LIVE OFF, MAINNET WRITE OFF e budget reale €0.
