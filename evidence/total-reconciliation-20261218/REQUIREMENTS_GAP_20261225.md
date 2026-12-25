# Requisiti originali senza unità — censimento supplementare

25 dicembre 2026 · base `main` `c7a0936b1fdf7ab4caed588a8765b3851bb5ad12` · mandato del proprietario del 25/12.

Censimento documentale: **non aggiunge unità, non modifica il DAG e non attiva nulla**. LIVE OFF, scritture mainnet OFF, budget reale 0 €.
Completa `ROADMAP_AUDIT_78_20261225.md` (PR #224), che parte dalle unità. Qui si parte dai requisiti.

## 1. Risposta breve

- Requisiti esaminati: **174**. Coperti da un'unità: **95**. Parzialmente coperti: **48**. Senza unità: **27**. Sospesi o bloccati da limiti esterni: **3**. Escluso dal proprietario: **1**.
- «Coperto» significa che un'unità esistente ne risponde, **non** che la funzione sia pronta: dei 95 coperti, solo 19 hanno oggi il software completo.
- Per colmare le lacune consentite servirebbero in teoria **9 pacchetti, circa 16–25 PR** in più.
- L'uso con denaro reale richiederebbe altri 3 pacchetti, circa 6–14 PR. È una stima teorica, **non una pianificazione**: è vietato dai vincoli attuali.
- Completare le 78 unità non basta quindi a soddisfare tutti i requisiti originali.

## 2. Totali

| Fonte | Totale | Coperti | Parziali | Mancanti | Sospesi o limite esterno | Esclusi |
|---|---:|---:|---:|---:|---:|---:|
| #98 corpo | 37 | 14 | 10 | 13 | 0 | 0 |
| #98 commenti | 4 | 2 | 0 | 2 | 0 | 0 |
| #101 corpo | 10 | 9 | 0 | 0 | 0 | 1 |
| #101 audit R101-01–35 | 35 | 26 | 6 | 3 | 0 | 0 |
| #101 regole RB, scoperta DD, bozze DR | 40 | 23 | 14 | 3 | 0 | 0 |
| #88 schede PR-01–26 | 26 | 14 | 10 | 0 | 2 | 0 |
| #88 decisioni del proprietario | 4 | 2 | 2 | 0 | 0 | 0 |
| Controllo incrociato #77, #103, #104, #113, #115 | 18 | 5 | 6 | 6 | 1 | 0 |
| **Totale** | **174** | **95** | **48** | **27** | **3** | **1** |

Le voci **non sono funzioni uniche**: lo stesso bisogno compare in più issue (per esempio 98-35 e 77-01, R101-09 e RB09). I totali misurano la copertura delle fonti, non l'avanzamento. I pacchetti del §5 sono invece senza doppioni.

## 3. Requisiti senza alcuna unità

| ID | Requisito senza unità | Pacchetto |
|---|---|---|
| 98-03 | chiamate raw/low-level oltre agli strumenti tipizzati, dove consentite | SUP-01 |
| 98-07 | profili di permesso personalizzati creati dall'amministratore | SUP-02 |
| 98-10 | attivazione LIVE da parte dell'amministratore, senza modificare il codice né reinstallare | SUP-L1 |
| 98-11 | strumenti LIVE supportati disponibili via MCP dopo l'attivazione | SUP-L2 |
| 98-12 | prova completa dell'attivazione LIVE, con fixture dove c'è rischio | SUP-L1 |
| 98-20 | comandi rotate-credentials, revoke-client, uninstall | SUP-05 |
| 98-21 | password amministratore impostata in locale, con Argon2id, reset sicuro e protezione da forza bruta | SUP-05 |
| 98-23 | segreti dei provider cifrati a riposo e backup cifrati | SUP-05 |
| 98-25 | isolamento multi-tenant e configurazione multi-istanza | SUP-09 |
| 98-27 | modello delle minacce e prove su CSRF, request smuggling e SSRF | SUP-09 |
| 98-29 | ARM64, se dichiarato | SUP-06 |
| 98-34 | collaudo con Codex e altri client compatibili | SUP-07 |
| 98-35 | Secure MCP Tunnel come seconda modalità di connessione | SUP-07 |
| 98-39 | FU-98-B7: «una scheda per operazione» dopo il registro | SUP-01 |
| 98-41 | persistenza OAuth e sua migrazione, con backup sigillato di chiavi e segreti | SUP-05 |
| R101-08 | condizioni pre-match e live | SUP-03 |
| R101-09 | risultato e minuto di gioco dal provider | SUP-03 |
| R101-17 | hedging | SUP-04 |
| RB04 | pre-match/live, giorno e fascia oraria | SUP-03 |
| RB09 | minuti all'inizio o alla fine, punteggio | SUP-03 |
| RB13 | perdita massima, obiettivo, perdite consecutive, pausa e ripresa | SUP-03 |
| 77-01 | due modalità di connessione: HTTPS autenticato e Secure MCP Tunnel | SUP-07 |
| 77-03 | client indipendenti: Grok, Codex, OpenClaw | SUP-07 |
| 103-03 | distribuzione dei dati via REST, SDK e dashboard del progetto | SUP-08 |
| 104-03 | accesso tramite REST e SDK del progetto | SUP-08 |
| 113-04 | firme, custodia e idoneità documentate per ogni provider, modalità isolate (M18) | SUP-L2 |
| 113-05 | certificazione con fondi reali | SUP-L3 |

## 4. Perché non sono emersi prima

1. Il registro delle assegnazioni del 18/12 (`E_REQUIREMENT_PRIMARY_ASSIGNMENT.csv`, 236 righe) contiene le operazioni dei provider, le prove HARD REAL, le schede previsionali V3 e le liste di #113 e #115. **Non contiene una famiglia per #77, #98, #101, #103, #104 né per le decisioni permanenti della #88.** Il file `.md` collegato lo segnala come «da chiudere».
2. I registri di dettaglio della #101 (R101, RB, DD, DR) esistono solo nei commenti. RB13 e RB19 furono assegnati a unità poi chiuse senza quelle funzioni.
3. Alcune unità sono state integrate con un perimetro più stretto del requisito: `U-98-ADMIN` (6 strumenti), `FU-98-B7` (registro, non chiamate), `T1` (fixture), `R101` (schema ristretto).
4. 36 operazioni Simmer (21 di sola lettura) hanno come responsabile un'unità già integrata, ma restano senza chiamata.
5. La matrice del 21/12 (99 requisiti × 8 profili) copre i provider, non installazione, amministrazione e attivazione. Le unità WIRE furono approvate come «predisposizione tecnica disabilitata, non abilitazione».

## 5. Unità e PR supplementari teoriche

### 5.1 Attività consentite dai vincoli attuali, se approvate

| Pacchetto | Contenuto | PR stimate | Limiti | Requisiti |
|---|---|---:|---|---|
| SUP-01 | Operazioni Simmer e SX Bet senza chiamata, schede per operazione, chiamate raw controllate | 3–4 | piano Free, permessi delle chiavi, scritture sul conto non autorizzate | 98-02, 98-03, 98-04, 98-39, 88-07, 88-08, 88-17, 88-18, 88-19, 103-02, 115-01 |
| SUP-02 | Permessi per ogni strumento e categoria, profili personalizzati, parametri configurabili, pannello | 2–3 | un pannello web richiede pubblicazione protetta | 98-06, 98-07, 98-08, 88-27 |
| SUP-03 | Condizioni complete delle strategie: eventi, tempo, punteggio, spread, limiti giornalieri, stake percentuale, universo dinamico | 3–4 | solo dati pubblicati dai provider; solo simulazione | R101-04, R101-06, R101-07, R101-08, R101-09, R101-12, R101-14, R101-20, RB02, RB03, RB04, RB07, RB08, RB09, RB10, RB11, RB12, RB13, RB17, RB18, RB22, DD05, DD06, DD07, 88-14 |
| SUP-04 | Trailing stop e hedging in simulazione | 1–2 | nessuna garanzia di esecuzione; nessun automatismo reale | R101-17, RB19, 88-11 |
| SUP-05 | Identità locale, segreti e backup cifrati, rotazione, revoca, disinstallazione, migrazione OAuth | 2–3 | chiavi e fattori di accesso restano al proprietario | 98-18, 98-20, 98-21, 98-22, 98-23, 98-41 |
| SUP-06 | ARM64, Compose di produzione, Windows e altri hosting | 1–2 | nessun host disponibile; alcuni a pagamento | 98-29, 98-30, 88-23, 77-02 |
| SUP-07 | Altri client MCP e Secure MCP Tunnel | 1–2 | disponibilità e condizioni dei client; accessi del proprietario | 98-34, 98-35, 88-20, 77-01, 77-03 |
| SUP-08 | Dati via REST, SDK e dashboard; raccoglitore comune; contabilità su PostgreSQL | 2–3 | risorse della VPS Basic | 103-01, 103-03, 104-03, 113-02, 113-03 |
| SUP-09 | Modello delle minacce e prove dedicate, multi-istanza, rapporto dei limiti esterni, avvio sicuro dell'SDK | 1–2 | la verifica legale non è software | 98-17, 98-25, 98-26, 98-27, 88-28 |

Totale: **9 pacchetti, 16–25 PR**. Le stime sono di massima, basate sulla dimensione delle PR precedenti. Un pacchetto può essere assorbito in un'unità residua (Q4, PRODUCT-SETUP, PRODUCT-OPS, HRM-05) solo con l'approvazione del proprietario.

### 5.2 Solo con una decisione nuova sul denaro reale

| Pacchetto | Contenuto | PR stimate | Limiti | Requisiti |
|---|---|---:|---|---|
| SUP-L1 | Interruttore LIVE dell'amministratore, spento, provato solo con fixture | 1–2 | nuovo mandato del proprietario | 98-10, 98-12, 98-13 |
| SUP-L2 | Invio reale per quattro provider, firma separata (dedotta), riscatto | 5–8 | denaro reale, custodia e idoneità legale per ogni servizio | 98-11, 88-10, 113-04 |
| SUP-L3 | Certificazione con fondi reali, una per provider | 0–4 | budget reale 0 €; non eseguibile con i vincoli attuali | 113-05 |

Il requisito della #98 è chiaro: l'amministratore deve poter attivare LIVE. Compare anche fra i criteri di accettazione («Pannello e API amministrativa permettono al proprietario di gestire autonomamente profili/scope e l'attivazione LIVE»). La stessa issue vieta l'attivazione durante sviluppo e test. Le decisioni successive hanno approvato solo adattatori spenti. Le due cose sono compatibili, ma **nessuna unità porta all'attivazione**. SUP-L3 non è sviluppo: sono qualifiche.

### 5.3 Solo cambiando piano presso il provider

| Pacchetto | Contenuto | PR stimate | Limiti | Requisiti |
|---|---|---:|---|---|
| SUP-10 | Reactor e Autoresearch | 0–2 | solo con piano Pro/Elite: nessun acquisto autorizzato | 88-15, 88-16 |

### 5.4 Fuori dal conteggio

- #149 e #182 (prodotto commerciale, licenze) e #89 (ricerca commerciale): esclusi dal proprietario.
- Statistiche e indicatori esterni (101-09): esclusi dal proprietario il 21/12.
- Lacune già rilevate dalla #224 e mandate in Q4, PRODUCT-SETUP, PRODUCT-OPS e HRM-05: non ricontate.

## 6. Ordine consigliato, se il proprietario approverà

1. **SUP-03**: senza queste condizioni molte strategie descritte nella #101 non si possono scrivere.
2. **SUP-05**: prima di qualunque pubblicazione permanente.
3. **SUP-02** e **SUP-09**: controllo e sicurezza del prodotto.
4. SUP-01, SUP-04, SUP-08, poi SUP-06 e SUP-07.

Nessuno di questi pacchetti blocca il collaudo PAPER di 24 ore previsto dopo Q4.

## 7. Confronto con il censimento parallelo

Lo stesso giorno un secondo censimento indipendente è stato pubblicato in [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8071334560). I due lavori non si sono influenzati.

| Punto | Esito |
|---|---|
| Attivazione LIVE della #98 fuori dal DAG | concordi |
| Configurabilità universale (88-27): 285 moduli censiti, nessuno esaminato nel merito | concordi; l'audit di quelle 285 righe è già in corso in una PR documentale separata |
| RB13, RB17, trailing stop, hedging, DD05–DD07, notifiche: deboli o assenti nei criteri | concordi |
| Nuove unità necessarie | **divergenti**: quel censimento indica «zero dimostrate finora», questo stima 9 pacchetti |

La divergenza dipende dal criterio. Il censimento parallelo considera assegnato un requisito che ha un'unità responsabile e propone di completarlo lì. Questo lo considera parziale se l'unità è già chiusa senza la funzione, o se il criterio non lo cita. I pacchetti possono quindi diventare **unità nuove oppure estensioni di unità esistenti**: il lavoro stimato resta, cambia la collocazione. Per unità già integrate (`R1`, `B1`, `T1`, `M1`, `D1`, `U-98-ADMIN`, `FU-98-B7`) serve comunque una PR in più. Decide il proprietario.

## 8. Precisazioni sull'audit della PR #224

Dalla revisione indipendente R2 (approvabile, sette rilievi non bloccanti):

- `PRODUCT-OPS` segue `PRODUCT-SETUP` e l'installazione permanente richiede un'approvazione separata: non è lavorabile subito. Anche `P2` ha una parte che richiede prove separate.
- Installazione del motore in `PRODUCT-SETUP`, servizio permanente in `PRODUCT-OPS`.
- La contabilità su PostgreSQL (M10) resta un criterio di `MP-LEDGER` e `MP-LEDGER-ATTR`; `PRODUCT-OPS` è solo la sede proposta.
- Trailing stop e hedging: il registro in #88 indica `T1 / Q4` per Polymarket PAPER e `R1 / T1 / Q1` per Toronto. Se il proprietario conferma quella sede, SUP-04 vi confluisce.
- I due provider nello stesso programma chiudono la lacuna di `R103`; non sono un nuovo criterio di `Q4`.
- L'approvazione di `Q4` in tre PR era subordinata a CI verde e revisione indipendente della #224.
- Esecuzione automatica reale e certificazione con fondi reali: l'esecuzione reale resta riservata al titolare (#181, 8071011835).

## 9. Metodo e limiti

- Letti integralmente: corpo e commenti di #98 e #101; corpo della #88. Dei 634 commenti della #88 sono stati indicizzati tutti e letti per intero quelli con decisioni o mandati del proprietario individuati dalla ricerca.
- Controllo incrociato su #77, #103, #104, #113 e #115: solo i requisiti non già presenti nelle prime tre. Per queste issue il censimento **non è riga per riga**.
- Codice verificato con lettura e ricerca testuale su `main`. «Nessun codice» significa nessuna occorrenza trovata, non una prova formale di assenza.
- Le classificazioni sono un giudizio dell'autore e richiedono revisione indipendente. Nessun test nuovo e nessun contatto con i provider.
- Copia per macchina: `REQUIREMENTS_GAP_20261225.csv`.

## 10. Censimento completo

### #98 corpo

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 98-01 | un solo gateway MCP per tutte le capacità documentate | coperto | FU-98-B7, D1 | parziale | profili oggi avviati come server distinti | nessuno pubblicato in modo permanente |
| 98-02 | ogni operazione REST/SDK supportata ha uno strumento MCP equivalente | parziale | FU-98-B7, FU-98-B7-PROJECTION | parziale | 36 operazioni Simmer non richiamabili e assegnate a unità già chiuse; 8 GET SX senza strumento | molte richiedono piano o scritture non autorizzate |
| 98-03 | chiamate raw/low-level oltre agli strumenti tipizzati, dove consentite | mancante | nessuna | no | servono limiti a host, metodo e percorso | non devono aggirare i dinieghi finanziari |
| 98-04 | confronto automatico esaustivo REST/SDK/MCP, zero operazioni supportate mancanti | parziale | FU-98-B7 | parziale | il confronto esiste (88 e 131 righe) ma accetta voci mancanti | da ripetere a ogni versione del provider |
| 98-05 | catalogo consultabile, con stato e ragione di ogni indisponibilità | coperto | FU-98-B7, D1 | sì | - | copertura piena solo per i profili collegati |
| 98-06 | abilitare/disabilitare ogni strumento, categoria, account, agente, strategia, venue e modalità da pannello o MCP | parziale | U-98-ADMIN | parziale | concessioni per 6 strumenti; nessuna dimensione «categoria» | solo profilo locale sulla VPS |
| 98-07 | profili di permesso personalizzati creati dall'amministratore | mancante | nessuna | no | ruoli fissi: owner, admin, auditor, operator | nessuno |
| 98-08 | pannello amministrativo | parziale | U-98-ADMIN | parziale | solo comando locale, nessuna interfaccia web | una pagina web richiede pubblicazione protetta |
| 98-09 | modifiche con conferma, audit e revoca immediata | coperto | U-98-ADMIN | sì | - | provato in locale |
| 98-10 | attivazione LIVE da parte dell'amministratore, senza modificare il codice né reinstallare | mancante | nessuna | no | il codice rifiuta la modalità LIVE; WIRE termina disabilitato | decisione del 21/12: WIRE «non abilitazione»; serve un nuovo mandato |
| 98-11 | strumenti LIVE supportati disponibili via MCP dopo l'attivazione | mancante | nessuna | no | nessun percorso di invio reale | denaro reale non autorizzato; idoneità di ciascun servizio |
| 98-12 | prova completa dell'attivazione LIVE, con fixture dove c'è rischio | mancante | nessuna | no | dipende da 98-10 | possibile offline; la parte reale no |
| 98-13 | SIM e LIVE coesistono e restano separati per credenziali, account, venue, portafogli, scope e audit | parziale | LIVE-GUARD | parziale | la separazione esiste; la coesistenza con LIVE attivo non ha criterio | LIVE OFF |
| 98-14 | capacità LIVE censite e adattatori predisposti ma spenti | coperto | EX-SX, EX-SM, EX-KA, EX-PO, WIRE-SX, WIRE-SM, WIRE-KA, WIRE-PO | no | dipendono da LIVE-GUARD e dalle qualifiche virtuali | verificabili solo offline |
| 98-15 | consenso specifico, limiti, revoca e kill switch per la produzione | coperto | LIVE-GUARD | parziale | oggi solo il diniego comune | nessun invio |
| 98-16 | tutte le operazioni SIM supportate: ordini, vendita, batch, posizioni, riconciliazione, regolamento | coperto | 102-C, FU-98-B1, FU-98-B3, FU-98-B4, FU-98-B5+B6 | parziale | LIMIT e cancellazione non sono nativi su SIM | ogni scrittura SIM richiede un nuovo mandato |
| 98-17 | rapporto esplicito di ogni limite esterno: provider, piano, quota, regione, legge | parziale | FU-98-B7 | parziale | limiti sparsi in più documenti; regione e legge non censite | verifica legale non eseguibile dal software |
| 98-18 | installatore guidato con controlli su sistema, risorse, porte, IP, DNS e TLS | parziale | PRODUCT-SETUP | parziale | controlla risorse e porta; DNS/TLS esterni no | la prova esterna richiede pubblicazione |
| 98-19 | comandi install, status, health, logs, update, rollback, backup, restore | coperto | PRODUCT-SETUP, PRODUCT-OPS | parziale | esistono diagnostica, confronto versioni, backup e ripristino della configurazione | installazione permanente non eseguita |
| 98-20 | comandi rotate-credentials, revoke-client, uninstall | mancante | nessuna | no | nessun comando; uninstall non deve cancellare i dati | la rotazione tocca chiavi del proprietario |
| 98-21 | password amministratore impostata in locale, con Argon2id, reset sicuro e protezione da forza bruta | mancante | nessuna | no | affidata a un server di identità esterno (Authelia), mai installato dal prodotto | provata in ambienti temporanei |
| 98-22 | OAuth 2.1 completo: PKCE, audience, scadenza, rinnovo, revoca, logout, MFA | parziale | HRM-05 | parziale | lato risorsa presente; il server di autorizzazione non fa parte del pacchetto | ChatGPT provato sul solo catalogo; Claude no |
| 98-23 | segreti dei provider cifrati a riposo e backup cifrati | mancante | nessuna | no | oggi file privati 0600, non cifrati | la chiave di cifratura resta al proprietario |
| 98-24 | ruoli amministratore, operatore e sola lettura; audit append-only | coperto | U-98-ADMIN | sì | «auditor» equivale alla sola lettura | solo locale |
| 98-25 | isolamento multi-tenant e configurazione multi-istanza | mancante | nessuna | no | scope per proprietario, non istanze multiple gestite | risorse della VPS Basic |
| 98-26 | protezioni Host/Origin, DNS rebinding, payload, rate limit, DoS | parziale | U-98-INSTALL | parziale | presenti in `mcp/http.py` | non provate su un servizio pubblico |
| 98-27 | modello delle minacce e prove su CSRF, request smuggling e SSRF | mancante | nessuna | no | nessun documento o prova dedicata trovati | prove attive solo in ambiente isolato |
| 98-28 | installazione su due distribuzioni Linux x86_64 | coperto | U-98-INSTALL | sì | Ubuntu 24.04 e Debian 12 in CI | nessuna VPS definitiva |
| 98-29 | ARM64, se dichiarato | mancante | nessuna | no | nessuna CI ARM64 | oggi correttamente non dichiarato |
| 98-30 | profili Docker/Compose e Python equivalenti | parziale | U-98-INSTALL | parziale | Compose esegue solo il replay offline senza rete | serve un host con container |
| 98-31 | avvio automatico, watchdog, riavvio con attesa e arresto pulito | coperto | PRODUCT-OPS | parziale | unità systemd pronta solo per replay e gateway | Agent37 non usa systemd |
| 98-32 | backup, ripristino, aggiornamento, rollback e migrazione fra VPS | coperto | U-98-HOST-RECOVERY, PRODUCT-OPS | parziale | copre configurazione e replay; manca lo stato completo di motore e OAuth | serve una seconda macchina |
| 98-33 | collaudo reale con ChatGPT e Claude | coperto | HRM-05, Q5 | parziale | - | login e MFA del proprietario; pubblicazione protetta |
| 98-34 | collaudo con Codex e altri client compatibili | mancante | nessuna | no | Q5 nomina solo ChatGPT e Claude | disponibilità dei client |
| 98-35 | Secure MCP Tunnel come seconda modalità di connessione | mancante | nessuna | no | nessun codice | condizioni del client; nessun costo ammesso |
| 98-36 | manuale di installazione, collegamento, sicurezza e matrice endpoint/client | coperto | MC88-MANUAL | parziale | - | dopo HARD-FINAL, oggi sospesa |
| 98-37 | revisione indipendente e prove finali sul candidato | coperto | HARD-FINAL | no | - | #152 sospesa dal proprietario |

### #98 commenti

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 98-38 | FU-98-A: conformità di ogni strumento esposto | coperto | FU-98-A | sì | - | prove provider separate |
| 98-39 | FU-98-B7: «una scheda per operazione» dopo il registro | mancante | nessuna | no | registro consegnato, schede mai create | in parte richiede un piano superiore |
| 98-40 | dati realtime, eventi e salute del collector esposti via MCP | coperto | R103, Q4 | parziale | flussi non collegati al collector comune | - |
| 98-41 | persistenza OAuth e sua migrazione, con backup sigillato di chiavi e segreti | mancante | nessuna | no | prova solo in laboratorio | segreti sotto controllo del proprietario |

### #101 corpo

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 101-01 | strategie diverse senza modificare il codice | coperto | R101, R1, Q4 | parziale | due linguaggi di condizioni da unificare | - |
| 101-02 | creazione manuale, assistita dall'AI e sperimentale | coperto | M1, Q5 | parziale | la traduzione è del client, non del server | client reali da provare |
| 101-03 | ciclo di vita: crea, leggi, duplica, modifica, valida, confronta, avvia, sospendi, riattiva, archivia, elimina | coperto | R101, B1, Q4 | parziale | lo stato cambia ma non avvia un motore | - |
| 101-04 | strategie concorrenti sullo stesso mercato ed esito, anche identiche | coperto | MP-LEDGER-ATTR, T1-PAPER-ATTR, Q4 | parziale | `PaperRuntime` rifiuta la seconda strategia | dove il provider aggrega le posizioni serve riconciliazione |
| 101-05 | identità per intento; nessun invio dopo un esito incerto | coperto | MP-LEDGER-ATTR | sì | - | il provider può non garantire idempotenza |
| 101-06 | posizioni manuali attribuite e mai vendute da una strategia | coperto | MP-LEDGER-ATTR, Q1 | parziale | modello presente, non collegato a un conto | serve un conto virtuale autentico |
| 101-07 | backtest riproducibili, distinti dai risultati autentici | coperto | R101-BACKTEST, R1 | sì | - | i dati storici reali vanno forniti |
| 101-08 | stop-loss, take-profit, dutching e cashout parziale/totale | coperto | C111-OWNSIM, R101-RUNTIME, Q4 | parziale | componenti presenti, non pilotati da una strategia | - |
| 101-09 | dati statistici come condizione di strategia | escluso dal proprietario | nessuna | no | nessuna fonte statistica | escluso dal proprietario il 21/12: «nessuna statistica o indicatore personalizzato» |
| 101-10 | gestione H24 su VPS, monitoraggio e report | coperto | Q4, PRODUCT-OPS | no | nessun programma avviabile | collaudo ≥24 ore da eseguire |

### #101 audit R101-01–35

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| R101-01 | creazione universale senza codice | coperto | R101, R1 | parziale | schema v1 ristretto | - |
| R101-02 | tre modalità di creazione | coperto | R101, M1 | parziale | - | - |
| R101-03 | interpretazione automatica delle condizioni | coperto | R1, Q4 | parziale | interprete presente, non collegato al motore | - |
| R101-04 | filtri per sport, competizione, evento e mercato | parziale | D1, R1 | parziale | nessun collegamento fra selezione e feed | cataloghi diversi per provider |
| R101-05 | quota minima e massima | coperto | R1, Q4 | parziale | prezzo, probabilità e quota decimale vanno distinti | - |
| R101-06 | variazioni di quota nel tempo | parziale | R1 | parziale | l'operatore esiste nel replay; percentuale e finestra sui feed reali no | un vuoto nel feed vale «sconosciuto» |
| R101-07 | bid, ask, spread, liquidità e profondità come condizioni | parziale | R1, Q4 | parziale | il motore usa prezzi e quantità; spread e profondità non sono campi delle regole | dipende dal feed |
| R101-08 | condizioni pre-match e live | mancante | nessuna | no | nessun campo collegato | orario dell'evento ≠ minuto di gioco |
| R101-09 | risultato e minuto di gioco dal provider | mancante | nessuna | no | nessuna fonte collegata alle regole | solo dove il provider li pubblica |
| R101-10 | AND, OR, NOT | coperto | R1, Q4 | parziale | presenti in R1, assenti nello schema v1 | - |
| R101-11 | ingressi e uscite automatiche | coperto | Q4 | no | il motore di `main` riceve decisioni già prese | solo simulazione |
| R101-12 | stake fisso e percentuale | parziale | Q4 | parziale | fisso previsto; percentuale senza base definita | - |
| R101-13 | budget indipendente per strategia | coperto | Q4 | parziale | salvato, non applicato | - |
| R101-14 | esposizione e perdita giornaliera | parziale | Q4 | no | esposizione in Q4; perdita giornaliera senza criterio | serve definire giorno e fuso |
| R101-15 | stop-loss e take-profit | coperto | R101-RUNTIME, Q4 | parziale | non dichiarabili nella strategia v1 | - |
| R101-16 | cashout parziale e totale | coperto | R101-RUNTIME, Q4 | parziale | percorso separato | - |
| R101-17 | hedging | mancante | nessuna | no | nessun codice | servono esiti opponibili e liquidità; nessun automatismo reale |
| R101-18 | multiple SX Bet | coperto | SX-RFQ, L2 | parziale | solo contratti e fixture | creazione lato scommettitore non documentata |
| R101-19 | dutching Kalshi sui risultati esatti | coperto | R104-EXACT-DUTCH | no | dipende da R104-DEMO | disponibilità in Demo non dimostrata |
| R101-20 | maker, taker e LIMIT | parziale | C111-OWNSIM, SX-V3-ORDER, R104-DEMO | parziale | tipo d'ordine assente dalla strategia | semantiche diverse per provider |
| R101-21 | strategie simultanee sullo stesso esito | coperto | Q4, T1-PAPER-ATTR | parziale | vedi 101-04 | - |
| R101-22 | protezione dai reinvii accidentali | coperto | MP-LEDGER-ATTR, 102-C | parziale | - | da provare per provider |
| R101-23 | contabilità separata per strategia | coperto | T1-PAPER-ATTR, Q4 | parziale | solo retrospettiva su fixture | - |
| R101-24 | backtest dalla stessa configurazione | coperto | R1 | parziale | vale per R1, non per lo schema v1 | - |
| R101-25 | PAPER con dati autentici | coperto | Q4 | parziale | feed letto, nessun fill di strategia | - |
| R101-26 | confronto dei risultati fra strategie | coperto | M1 | parziale | confronto di bozze su nastro sintetico | - |
| R101-27 | scheduler autonomo H24 | coperto | T1, Q4 | parziale | libreria, non servizio | collaudo da eseguire |
| R101-28 | funzionamento senza ChatGPT e Claude | coperto | Q4, HRM-05 | no | - | collaudo da eseguire |
| R101-29 | persistenza e ripresa dopo un arresto | coperto | R103-RECOVERY, Q4 | parziale | provata per componenti | - |
| R101-30 | disconnessione del provider e ripresa | coperto | R103-RECOVERY, Q4 | parziale | raccoglitori separati | - |
| R101-31 | kill switch globale e per strategia | coperto | LIVE-GUARD, Q4 | parziale | interruttori separati per corsia | - |
| R101-32 | monitoraggio e reportistica | coperto | Q4, PRODUCT-OPS | parziale | nessuna vista unica | - |
| R101-33 | notifiche automatiche | coperto | PRODUCT-OPS, Q4 | no | recapito non implementato | canale da autorizzare |
| R101-34 | gestione completa via MCP | coperto | M1, Q4, Q5 | parziale | solo bozze e report locali | scritture remote da autorizzare |
| R101-35 | commissioni e P&L netto | coperto | C111-OWNSIM, Q4 | parziale | - | riscontro autentico per provider |

### #101 regole RB, scoperta DD, bozze DR

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| RB01 | provider, ambiente e account autorizzati | coperto | D1, B1 | sì | - | - |
| RB02 | sport, nazione, competizione, squadre | parziale | D1, R1 | parziale | leggibili, non usabili come condizione | tassonomia del provider |
| RB03 | liste di eventi e mercati, esclusioni e TUTTI | parziale | D1, R1, T1 | no | nessuna selezione dinamica | - |
| RB04 | pre-match/live, giorno e fascia oraria | mancante | nessuna | no | nessun fuso o ora legale nelle regole | - |
| RB05 | quota minima/massima e miglior prezzo | coperto | R1, Q4 | parziale | - | - |
| RB06 | rialzo, ribasso e attraversamento | coperto | R1, Q4 | parziale | operatori presenti; vedi R101-06 | - |
| RB07 | spread, liquidità, profondità e volume | parziale | R1 | parziale | vedi R101-07 | - |
| RB08 | slippage e commissioni massime | parziale | C111-OWNSIM | parziale | calcolati, non limitabili dalla strategia | fee assente ≠ zero |
| RB09 | minuti all'inizio o alla fine, punteggio | mancante | nessuna | no | vedi R101-08/09 | nessuna deduzione dalle quote |
| RB10 | durata massima, cadenza, cooldown, persistenza | parziale | R1, T1 | parziale | FOR e cadenza presenti; durata della posizione no | - |
| RB11 | stake fisso o percentuale; budget giornaliero | parziale | Q4 | parziale | vedi R101-12/14 | - |
| RB12 | esposizione per evento, mercato e strategia; massimo operazioni | parziale | Q4 | parziale | per strategia in Q4; per evento no | - |
| RB13 | perdita massima, obiettivo, perdite consecutive, pausa e ripresa | mancante | nessuna | no | nessun codice | definire giorno, fuso e ripresa |
| RB14 | AND e comparatori semplici | coperto | R1 | sì | - | - |
| RB15 | OR, NOT, IF/ELSE, BETWEEN, IN, gruppi annidati | coperto | R1 | sì | solo replay finché Q4 non è integrata | - |
| RB16 | CROSS, FOR, ONCE | coperto | R1, Q4 | parziale | persistenti nel replay offline | - |
| RB17 | più regole con priorità, limiti e ripetizione | parziale | R1, M1 | parziale | priorità nel replay; gestione per singola regola no | - |
| RB18 | BUY/SELL, punta/contro, maker/taker, MARKET/LIMIT | parziale | C111-OWNSIM, L1 | parziale | vedi R101-20 | SELL e lay non equivalgono |
| RB19 | cashout e SL/TP; trailing stop e hedging | parziale | R1, T1 | no | trailing e hedging senza codice; le unità assegnate sono chiuse | uno stop non garantisce l'esecuzione |
| RB20 | dutching Kalshi e multiple SX | coperto | R104-EXACT-DUTCH, SX-RFQ, L2 | parziale | - | vedi R101-18/19 |
| RB21 | notifica, sospensione e ripresa | coperto | Q4, PRODUCT-OPS | parziale | - | - |
| RB22 | scoperta di regole e parametri; modifica della singola regola | parziale | D1, M1 | parziale | catalogo R1 presente; riordino e interruttore per regola no | - |
| RB23 | motivazione di ogni decisione | coperto | R1, Q4 | parziale | traccia presente nel replay | - |
| DD01 | provider, ambienti, account e limiti effettivi | coperto | D1, M1 | parziale | - | - |
| DD02 | categorie, sport, competizioni, squadre | coperto | D1 | parziale | Toronto completo; altri provider con strumenti propri | - |
| DD03 | eventi, mercati, linee, esiti e risultati esatti | coperto | D1 | parziale | - | disponibilità per provider |
| DD04 | quote, book, limiti e capacità effettive | coperto | D1, C111-AVAIL | parziale | - | - |
| DD05 | percorso guidato dal provider alla conferma | parziale | D1, B1, M1 | parziale | procedura generica, non adattiva al mercato | - |
| DD06 | selezioni multiple e TUTTI, chiusa o dinamica | parziale | D1, R1, B1 | no | assente | - |
| DD07 | nuovi eventi, sospensioni e rinvii seguiti H24 | parziale | T1 | no | T1 è chiusa senza questa funzione | - |
| DD08 | paginazione completa, scadenza e provenienza | coperto | D1 | parziale | - | - |
| DD09 | domande del client su mercati e regole, con rivalidazione | coperto | M1, Q5 | parziale | - | client reali da provare |
| DR01 | bozze persistenti e incomplete | coperto | B1 | sì | - | - |
| DR02 | elenco, ricerca, ripristino, confronto, archivio, rimozione | coperto | B1, M1 | sì | - | - |
| DR03 | ripresa da altro client, dispositivo o VPS | coperto | B1, Q5 | parziale | provata in locale | client reali da provare |
| DR04 | concorrenza e risposta persa | coperto | B1 | sì | - | - |
| DR05 | riepilogo in italiano prima di salvare | coperto | B1, M1 | parziale | - | - |
| DR06 | conferma della revisione esatta | coperto | B1, M1 | sì | - | - |
| DR07 | stati separati: configurazione, simulazione, servizio | coperto | B1, T1, Q4 | parziale | manca il servizio | - |
| DR08 | prove negative obbligatorie | coperto | B1, T1, M1, Q5 | parziale | - | parte con client reali |

### #88 schede PR-01–26

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 88-01 | fonti ufficiali e aggiornamenti | coperto | FU-98-B7 | sì | censimento già concluso (#114) | fonti da ricontrollare nel tempo |
| 88-02 | registro delle funzionalità uniche | coperto | FU-98-B7 | sì | - | - |
| 88-03 | audit del codice e riuso | coperto | FU-98-A | sì | - | - |
| 88-04 | identità, accesso e autorizzazioni | coperto | U-98-ADMIN, HRM-05 | parziale | - | prova remota |
| 88-05 | catalogo universale | coperto | D1, FU-98-B7-PROJECTION | parziale | - | limite di righe del provider |
| 88-06 | prezzi, storico e liquidità | coperto | FU-98-B7-PROJECTION, R103 | parziale | - | - |
| 88-07 | wallet, saldo e portafoglio | parziale | FU-98-B7-PROJECTION, P2 | parziale | WAL sospese; vari GET per agente orfani | letture private da autorizzare |
| 88-08 | posizioni ed esposizione | parziale | FU-98-B7-PROJECTION | parziale | `positions/expiring` e viste per agente non implementate | - |
| 88-09 | ordini e cancellazioni | coperto | 102-C, FU-98-B1, FU-98-B3, FU-98-B4 | parziale | - | nuovo mandato per ogni run |
| 88-10 | chiusura, riscatto e cashout | parziale | 102-C, C111-OWNSIM | parziale | regolamento e riscatto SIM solo come calcolo | riscatto reale negato dal proprietario |
| 88-11 | dutching e coperture | parziale | C111-OWNSIM, FU-98-B2, R104-EXACT-DUTCH | parziale | dutching presente; coperture assenti (R101-17) | - |
| 88-12 | rischio, stop-loss e take-profit | coperto | FU-98-B5+B6, R101-RUNTIME | parziale | - | creazione SIM non stabilita dal provider |
| 88-13 | backtesting | coperto | R101-BACKTEST | sì | - | parità con l'SDK non provata |
| 88-14 | position sizing e controllo preventivo del saldo | parziale | R101 | no | unità chiusa; nessun sizing (Kelly, EV) nel codice | - |
| 88-15 | Reactor | sospeso o limite esterno | R103 | no | nessuno schema; R103 non lo sostituisce | piano Pro/Elite; «nessuna PR a piano invariato» |
| 88-16 | Autoresearch | sospeso o limite esterno | R101-BACKTEST | no | strumenti solo dichiarati | piano Pro/Elite; 403 su Free |
| 88-17 | funzioni avanzate, skill e piani | parziale | C111-AVAIL | parziale | 8 operazioni sulle skill senza chiamata, assegnate a unità chiuse | attribuzioni e compensi del provider |
| 88-18 | parità REST e SDK campo per campo | parziale | FU-98-B7-PROJECTION | parziale | NOT_RUN su 88 operazioni | - |
| 88-19 | gateway MCP universale con tutte le capacità applicabili | parziale | FU-98-B7, FU-98-A | parziale | vedi 98-02 | - |
| 88-20 | compatibilità multi-client e multi-agente | parziale | HRM-05, Q5 | parziale | OpenClaw, Codex e altri senza unità | - |
| 88-21 | isolamento SIM/LIVE | coperto | 102-C, LIVE-GUARD | parziale | - | scritture autentiche non provate |
| 88-22 | persistenza, recovery e H24 | coperto | R103-RECOVERY, PRODUCT-OPS | parziale | - | collaudo da eseguire |
| 88-23 | portabilità Linux, Windows e container | parziale | U-98-HOST-RECOVERY, PRODUCT-SETUP | parziale | Windows: solo replay offline | - |
| 88-24 | 24 prove HARD REAL sul candidato finale | coperto | HARD-FINAL | parziale | - | #152 sospesa |
| 88-25 | audit indipendente finale | coperto | HARD-FINAL | no | - | dopo tutte le unità |
| 88-26 | manuale completo | coperto | MC88-MANUAL | no | - | dopo HARD-FINAL |

### #88 decisioni del proprietario

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 88-27 | configurabilità universale: nessun limite operativo fisso e arbitrario | parziale | U-98-ADMIN | parziale | censimento dei moduli presente; parametri non modificabili dall'amministratore | protezioni e limiti provider esclusi |
| 88-28 | SM-SAFE-SDK-INIT: nessun effetto all'avvio dell'SDK | parziale | HARD-FINAL | parziale | costruttore ordinario evitato; prova dedicata mai registrata | prerequisito di rilascio |
| 88-29 | parità fra otto profili (21/12) | coperto | Q1, Q2, Q3, Q4 | parziale | - | dipende dalle qualifiche |
| 88-30 | copia di una strategia fra provider come bozza inattiva | coperto | P1 | parziale | - | - |

### Controllo incrociato #77, #103, #104, #113, #115

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 77-01 | due modalità di connessione: HTTPS autenticato e Secure MCP Tunnel | mancante | nessuna | no | vedi 98-35 | - |
| 77-02 | hosting intercambiabile: VPS Linux/Windows, Render, Railway | parziale | PRODUCT-SETUP | parziale | solo elenco di verifica | alcuni richiedono dischi a pagamento |
| 77-03 | client indipendenti: Grok, Codex, OpenClaw | mancante | nessuna | no | vedi 98-34 | - |
| 103-01 | collector comune con tutti i feed ufficiali | parziale | R103, Q4 | parziale | ogni flusso ha un raccoglitore proprio | - |
| 103-02 | webhook e avvisi Simmer | parziale | FU-98-B7 | no | registrazione e cancellazione senza chiamata | serve un indirizzo pubblico; scrittura sul conto |
| 103-03 | distribuzione dei dati via REST, SDK e dashboard del progetto | mancante | nessuna | no | solo MCP | - |
| 103-04 | collaudo H24 per feed con soglie fissate prima | coperto | Q1, Q3, Q4, PRODUCT-OPS | no | - | da eseguire |
| 104-01 | catalogo, quote, book, storico e WebSocket Kalshi | coperto | R104, R104-WS, P2 | parziale | - | letture private: solo saldo autorizzato |
| 104-02 | ordini, fill e posizioni in Demo | coperto | R104-DEMO | no | nessun adattatore | credenziali Demo e mandato |
| 104-03 | accesso tramite REST e SDK del progetto | mancante | nessuna | no | come 103-03 | - |
| 113-01 | funzionamento senza Simmer (M05) | coperto | MP-SIMMER-OPTIONAL, HARD-FINAL | sì | - | scenario su VPS pulita da eseguire |
| 113-02 | contabilità anche su PostgreSQL (M10) | parziale | MP-LEDGER | parziale | solo per il libro SIM | già rilevato nella #224 |
| 113-03 | dashboard, avvisi, report ed esportazione (M17) | parziale | U-98-ADMIN, R103 | parziale | dati locali; recapito e interfaccia assenti | - |
| 113-04 | firme, custodia e idoneità documentate per ogni provider, modalità isolate (M18) | mancante | nessuna | no | documentazione parziale; che serva un firmatario separato è una deduzione, non un testo della #113 | mandato separato e verifica legale |
| 113-05 | certificazione con fondi reali | mancante | nessuna | no | QUAL la esclude | denaro reale non autorizzato |
| 115-01 | ogni capacità pubblica SX Bet via MCP | parziale | SX-V3-READ, A1, P2 | parziale | 30 GET Toronto su 38; Mainnet: insieme fisso di letture | permessi della chiave |
| 115-02 | funzioni partner, privacy, wallet e fondi | sospeso o limite esterno | SX-ACCOUNT-EXTRAS, WAL-SX | no | nessun trasporto | sospese dal proprietario |
| 115-03 | ciclo completo degli ordini virtuali Toronto | coperto | L1, SX-TORONTO-CERT, Q1 | parziale | solo giornale offline | sviluppo oggi limitato alla parte non esecutiva |
