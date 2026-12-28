# Requisiti originali senza unità — censimento supplementare

> **Aggiornamento del proprietario, 28/12/2026:** il provider Simmer è ritirato definitivamente anche come opzione. Questo documento conserva il contenuto e gli stati storici; per il nuovo perimetro e il raccordo delle sole voci ritirate consultare il [registro di ritiro N6](SIMMER_RETIREMENT_20261228.md). Nessuna capacità comune è rimossa, nessuna nuova certificazione o autorizzazione operativa; HARD-FINAL sospesa.

25 dicembre 2026 · base `main` `c05428c4036a5ab96620d1919a356f54b3cceaaf` · mandato del proprietario del 25/12.

Censimento documentale: **non aggiunge unità, non modifica il DAG e non attiva nulla**. LIVE OFF, scritture mainnet OFF, budget reale 0 €.
Completa `ROADMAP_AUDIT_78_20261225.md` (PR #224, integrata), che parte dalle unità. Qui si parte dai requisiti.

## 1. Risposta breve

- Voci esaminate: **223**. Coperte da un'unità: **127**. Parzialmente coperte: **80**. Senza unità: **10**. Sospese o non applicabili: **5**. Escluse dal proprietario: **1**.
- «Coperto» significa che un'unità esistente ne risponde, **non** che la funzione sia pronta: delle 127 coperte, solo 21 hanno oggi il software completo.
- Delle voci parziali o mancanti: 27 hanno sede in unità residue, la cui stima è già nella #224, 56 richiedono lavoro **aggiuntivo**, 7 riguardano l'uso con denaro reale.
- Lavoro aggiuntivo consentito: **8 pacchetti, circa 8–18 PR** in teoria.
- Completare le 78 unità così come sono scritte non basta quindi a soddisfare tutti i requisiti originali.

**Regola di classificazione.** Coperto: il criterio di un'unità ne risponde, anche se è ancora da sviluppare. Parziale: un'unità è indicata come sede, ma è chiusa senza la funzione o il suo criterio non la cita. Mancante: nessuna sede trovata nel DAG o nei registri.

## 2. Totali

| Fonte | Totale | Coperti | Parziali | Mancanti | Sospesi o non applicabili | Esclusi |
|---|---:|---:|---:|---:|---:|---:|
| #98 corpo | 38 | 14 | 16 | 7 | 1 | 0 |
| #98 commenti | 4 | 1 | 3 | 0 | 0 | 0 |
| #101 corpo | 10 | 9 | 0 | 0 | 0 | 1 |
| #101 audit R101-01–35 | 35 | 25 | 10 | 0 | 0 | 0 |
| #101 regole RB, scoperta DD, bozze DR | 40 | 22 | 18 | 0 | 0 | 0 |
| #101 casi end-to-end E2E | 20 | 17 | 3 | 0 | 0 | 0 |
| #88 schede PR-01–26 | 26 | 14 | 10 | 0 | 2 | 0 |
| #88 decisioni del proprietario | 4 | 2 | 2 | 0 | 0 | 0 |
| #88 percorsi di prodotto KIT | 13 | 11 | 2 | 0 | 0 | 0 |
| Altre decisioni del proprietario | 14 | 7 | 6 | 0 | 1 | 0 |
| Controllo incrociato #77, #103, #104, #113, #115 | 19 | 5 | 10 | 3 | 1 | 0 |
| **Totale** | **223** | **127** | **80** | **10** | **5** | **1** |

Le voci **non sono funzioni uniche**: lo stesso bisogno compare in più issue (per esempio 98-35 e 77-01, R101-09 e RB09, KIT-MIGRATE e 98-32). I totali misurano la copertura delle fonti, non l'avanzamento. I pacchetti del §5 sono invece senza doppioni.

## 3. Requisiti senza alcuna unità

| ID | Requisito senza unità | Destinazione |
|---|---|---|
| 98-03 | chiamate raw/low-level oltre agli strumenti tipizzati, dove consentite | SUP-01 |
| 98-10 | attivazione LIVE da parte dell'amministratore, senza modificare il codice né reinstallare | LIVE |
| 98-11 | strumenti LIVE supportati disponibili via MCP dopo l'attivazione | LIVE |
| 98-12 | prova completa dell'attivazione LIVE, con fixture dove c'è rischio | LIVE |
| 98-23 | segreti dei provider cifrati a riposo e backup cifrati | SUP-05 |
| 98-35 | Secure MCP Tunnel come seconda modalità di connessione | SUP-07 |
| 98-42 | comando uninstall che non cancelli i dati | SUP-05 |
| 77-04 | compatibilità con Grok | SUP-07 |
| 104-03 | accesso tramite REST e SDK del progetto | SUP-08 |
| 113-05 | certificazione con fondi reali | LIVE |

## 4. Perché non sono emersi prima

1. Il registro delle assegnazioni del 18/12 (`E_REQUIREMENT_PRIMARY_ASSIGNMENT.csv`, 236 righe) contiene le operazioni dei provider, le prove HARD REAL, le schede previsionali V3, le lacune F01–F09 e le liste di #113 e #115. **Non contiene una famiglia per #77, #98, #101, #103, #104 né per le decisioni permanenti della #88.** Il file `.md` collegato lo segnala come «da chiudere».
2. I registri di dettaglio della #101 (R101, RB, DD, DR, E2E) e i percorsi KIT della #88 esistono solo nei commenti. RB13 e RB19 furono assegnati a unità poi chiuse senza quelle funzioni.
3. Alcune unità sono state integrate con un perimetro più stretto del requisito: `U-98-ADMIN` (6 strumenti), `FU-98-B7` (registro, non chiamate), `T1` (fixture), `R101` (schema ristretto).
4. 50 operazioni Simmer non invocabili hanno come responsabile un'unità già integrata. Per 36 (21 GET) manca la chiamata; le altre 14 (5 GET) sono negate per decisione del proprietario.
5. La matrice del 21/12 confronta 99 requisiti su 8 profili di provider; la sua parte KIT copre installazione, segreti, aggiornamenti e recupero. Nessuna delle due copre l'amministrazione granulare né l'attivazione LIVE. Le unità WIRE furono approvate come «predisposizione tecnica disabilitata, non abilitazione».

6. La decisione SM-DEC-0010 del 4/12 chiedeva già un registro unico di tutte le lacune. I registri successivi hanno seguito operazioni e gate, non i requisiti funzionali delle issue.

## 5. Unità e PR supplementari teoriche

### 5.1 Lavoro aggiuntivo, consentito dai vincoli attuali se approvato

| Pacchetto | Contenuto | PR stimate | Limiti | Requisiti |
|---|---|---:|---|---|
| SUP-01 | Operazioni Simmer e SX Bet senza chiamata, schede per operazione, chiamate raw controllate | 1–2 | piano Free, permessi delle chiavi, altre 2 PR solo con un mandato (accesso del proprietario, avvisi e webhook) | 98-02, 98-03, 98-04, 98-39, 88-07, 88-08, 88-17, 88-18, 88-19, DEC-0007, 103-02, 115-01 |
| SUP-02 | Permessi per ogni strumento e categoria, profili personalizzati, parametri configurabili | 2–3 | protezioni e limiti dei provider restano fissi | 98-06, 98-07, 98-08, 88-27 |
| SUP-03 | Condizioni non previste da Q4: evento, orario, punteggio, variazione percentuale, perdita giornaliera e consecutiva, stake percentuale, universo dinamico | 2–3 | solo dati pubblicati dai provider; solo simulazione | R101-04, R101-06, R101-08, R101-09, R101-12, R101-14, R101-20, RB02, RB03, RB04, RB08, RB09, RB10, RB11, RB13, RB17, RB18, RB22, DD05, DD06, DD07, E2E-13, E2E-15, 88-14 |
| SUP-05 | Password locale con reset e protezione da forza bruta, segreti e backup cifrati, disinstallazione | 1–2 | chiavi e fattori di accesso restano al proprietario | 98-21, 98-23, 98-42 |
| SUP-06 | Compose di produzione, Windows e altri hosting | 0–2 | nessun host disponibile; alcuni a pagamento | 98-30, 88-23, 77-02 |
| SUP-07 | Secure MCP Tunnel e Grok | 1–2 | disponibilità e condizioni dei client; accessi del proprietario | 98-35, 77-01, 77-04 |
| SUP-08 | Dati e funzioni via REST e SDK del progetto | 1–2 | risorse della VPS Basic | 103-03, 104-03 |
| SUP-09 | Prove CSRF, request smuggling e SSRF, multi-istanza, rapporto dei limiti esterni, avvio sicuro dell'SDK | 0–2 | la verifica legale non è software | 98-17, 98-25, 98-27, 88-28, DEC-0001e |

Totale: **8 pacchetti, 8–18 PR**. Sono stime di massima, basate sulla dimensione delle PR precedenti. Le PR già stimate nella #224 non sono comprese. La matrice unica `REQUIREMENTS_MATRIX_20261225.md` dà la stima consolidata. Un pacchetto può diventare un'unità nuova o l'estensione di una esistente: decide il proprietario.

### 5.2 Da completare in unità residue, senza PR aggiuntive

Lacune con una sede residua nella #224 o nei registri. Non sono contate nel totale precedente, ma il criterio dell'unità va reso esplicito. `HARD-FINAL` è sospesa (#152): le sue voci non sono lavorabili ora.

| Unità residua | Requisiti da completare lì |
|---|---|
| HRM-05 | 98-22, 98-26, DEC-0011b |
| HARD-FINAL | 98-34, 98-38, 88-20, DEC-0008b, 77-03 |
| Q4 | R101-07, R101-17, RB07, RB12, RB19, 88-11, DEC-0001b, 103-01 |
| PRODUCT-SETUP | 98-18, 98-20, KIT-SECRETS |
| PRODUCT-OPS | 98-41, R101-33, RB21, E2E-20, KIT-BACKUP, DEC-0011, 113-02, 113-03 |

### 5.3 Uso con denaro reale

Requisiti: 98-10, 98-11, 98-12, 98-13, 88-10, 113-04, 113-05. Restano **non assegnati a un'unità esecutiva e non autorizzati**.

Il requisito della #98 è chiaro: l'amministratore deve poter attivare LIVE. Compare anche fra i criteri di accettazione («Pannello e API amministrativa permettono al proprietario di gestire autonomamente profili/scope e l'attivazione LIVE»). La stessa issue vieta l'attivazione durante sviluppo e test, e le decisioni successive hanno approvato solo adattatori spenti. Le due cose sono compatibili, ma **nessuna unità porta all'attivazione**.

**Conflitto documentato.** Il mandato del proprietario chiede di «quantificare le unità e le PR supplementari teoricamente necessarie per la completezza del prodotto». Il coordinamento in #181 (8071264650) chiede stime solo per attività consentite. Come prevede AGENTS.md §0, qui si applica la lettura più prudente: **nessuna stima né scomposizione** per l'uso reale, finché il proprietario non la chiede in modo esplicito.

### 5.4 Solo cambiando piano presso il provider

| Pacchetto | Contenuto | PR stimate | Limiti | Requisiti |
|---|---|---:|---|---|
| SUP-10 | Reactor e Autoresearch | 0–2 | solo con piano Pro/Elite: nessun acquisto autorizzato | 88-15, 88-16 |

### 5.5 Fuori dal conteggio

- #149 e #182 (prodotto commerciale, licenze) e #89 (ricerca commerciale): esclusi dal proprietario.
- Statistiche e indicatori esterni (101-09): esclusi dal proprietario il 21/12.
- ARM64 (98-29): non applicabile finché non viene dichiarato.

## 6. Ordine consigliato, se il proprietario approverà

1. **SUP-03**: senza queste condizioni molte strategie descritte nella #101 non si possono scrivere.
2. **SUP-05**: prima di qualunque pubblicazione permanente.
3. **SUP-02** e **SUP-09**: controllo e sicurezza del prodotto.
4. SUP-01, SUP-08, poi SUP-06 e SUP-07.

Nessuno di questi pacchetti blocca il collaudo PAPER di 24 ore previsto dopo Q4.

## 7. Confronto con il censimento parallelo

Lo stesso giorno un secondo censimento indipendente è stato pubblicato in [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8071334560). Il confronto è stato fatto dopo la prima stesura di questo documento.

| Punto | Esito |
|---|---|
| Attivazione LIVE della #98 fuori dal DAG | concordi |
| Configurabilità universale (88-27): 285 moduli censiti, esaminati da Dot a livello di file, non parametro per parametro | concordi; consegna in #181, 8072028507 |
| Uso con denaro reale | concordi: requisiti mancanti, nessuna stima |
| RB13, RB17, trailing stop, hedging, DD05–DD07, notifiche: deboli o assenti nei criteri | concordi |
| Nuove unità necessarie | concordi: nessuna dimostrata finora. **Divergenti** sul lavoro aggiuntivo, qui stimato in 8 pacchetti; il confronto aggiornato è in `REQUIREMENTS_MATRIX_20261225.md` |

La divergenza dipende dal criterio. Il censimento parallelo considera assegnato un requisito che ha un'unità responsabile e propone di completarlo lì. Questo lo considera parziale se quell'unità è già chiusa senza la funzione, o se il suo criterio non la cita. Per le unità già integrate serve comunque lavoro in più: **la divergenza riguarda dove collocarlo, non le lacune**. Decide il proprietario.

## 8. Precisazioni sull'audit della PR #224

Dalla revisione indipendente R2 (approvabile, sette rilievi non bloccanti):

- `PRODUCT-OPS` segue `PRODUCT-SETUP` e l'installazione permanente richiede un'approvazione separata: non è lavorabile subito. Anche `P2` ha una parte che richiede prove separate.
- Installazione del motore in `PRODUCT-SETUP`, servizio permanente in `PRODUCT-OPS`.
- La contabilità su PostgreSQL (M10) resta un criterio di `MP-LEDGER` e `MP-LEDGER-ATTR`; `PRODUCT-OPS` è solo la sede proposta.
- Trailing stop e hedging: il registro in #88 li assegna per profilo (Toronto `R1 / T1 / Q1`, Simmer `102-C / FU-98-B2 / Q2`, Polymarket PAPER `T1 / Q4`, Kalshi Demo `R104-EXACT-DUTCH / Q3`). Non sono contati come lavoro aggiuntivo; il primo sviluppo avrebbe sede in `Q4`.
- I due provider nello stesso programma chiudono la lacuna di `R103`; non sono un nuovo criterio di `Q4`.
- L'approvazione di `Q4` in tre PR era subordinata a CI verde e revisione indipendente della #224.
- Esecuzione automatica reale e certificazione con fondi reali: l'esecuzione reale resta riservata al titolare (#181, 8071011835).

## 9. Metodo e limiti

- Letti dall'autore: corpo e commenti di #98 e #101, corpo della #88. I 634 commenti della #88 presenti alla raccolta sono stati cercati per parole chiave e letti per intero solo quelli selezionati: **altre omissioni restano possibili**.
- `MASTER_DECISIONI_DEL_PROPRIETARIO.md`: mappate le decisioni con requisiti di prodotto (0001, 0007, 0008, 0009, 0011). La 0010 chiede proprio questa riconciliazione; le 0002–0006 riguardano identità, sequenza e metodo di lavoro.
- Controllo incrociato su #77, #103, #104, #113 e #115: solo i requisiti non già presenti nelle prime tre. Per queste issue il censimento **non è riga per riga**.
- La revisione indipendente ha trovato omissioni ed errori in due versioni precedenti (R1 su `b8ee32e`, R2 su `e0a0c3f`): casi E2E, percorsi KIT, decisioni del proprietario, sedi errate. Sono stati corretti qui.
- Codice verificato con lettura e ricerca testuale su `main`. «Nessun codice» significa nessuna occorrenza trovata, non una prova formale di assenza.
- Le classificazioni e le stime sono un giudizio dell'autore. Nessun test nuovo e nessun contatto con i provider.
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
| 98-07 | profili di permesso personalizzati creati dall'amministratore | parziale | U-98-ADMIN | no | ruoli fissi: owner, admin, auditor, operator; il criterio dell'unità non cita profili personalizzati | nessuno |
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
| 98-20 | comandi rotate-credentials e revoke-client | parziale | PRODUCT-SETUP, HRM-05 | no | nessun comando; KIT-SECRETS e KIT-TLS ne assegnano la gestione | la rotazione tocca chiavi del proprietario |
| 98-21 | password amministratore impostata in locale, con Argon2id, reset sicuro e protezione da forza bruta | parziale | HRM-05, PRODUCT-OPS | no | password e MFA affidate a un server di identità esterno; impostazione locale, reset e forza bruta non sono nei criteri | provata in ambienti temporanei |
| 98-22 | OAuth 2.1 completo: PKCE, audience, scadenza, rinnovo, revoca, logout, MFA | parziale | HRM-05 | parziale | lato risorsa presente; il server di autorizzazione non fa parte del pacchetto | ChatGPT provato sul solo catalogo; Claude no |
| 98-23 | segreti dei provider cifrati a riposo e backup cifrati | mancante | nessuna | no | oggi file privati 0600, non cifrati; KIT-SECRETS (PRODUCT-SETUP) è la sede più vicina ma non cita la cifratura | la chiave di cifratura resta al proprietario |
| 98-24 | ruoli amministratore, operatore e sola lettura; audit append-only | coperto | U-98-ADMIN | sì | «auditor» equivale alla sola lettura | solo locale |
| 98-25 | isolamento multi-tenant e configurazione multi-istanza | parziale | U-98-ADMIN | parziale | scope per account e client; istanze multiple gestite assenti | risorse della VPS Basic |
| 98-26 | protezioni Host/Origin, DNS rebinding, payload, rate limit, DoS | parziale | U-98-INSTALL, HRM-05 | parziale | presenti in `mcp/http.py` | non provate su un servizio pubblico |
| 98-27 | modello delle minacce e prove su CSRF, request smuggling e SSRF | parziale | HARD-FINAL | parziale | tabella delle minacce in `docs/security/financial_boundaries.md`; nessuna prova dedicata su CSRF, request smuggling e SSRF | prove attive solo in ambiente isolato |
| 98-28 | installazione su due distribuzioni Linux x86_64 | coperto | U-98-INSTALL | sì | Ubuntu 24.04 e Debian 12 in CI | nessuna VPS definitiva |
| 98-29 | ARM64, se dichiarato | sospeso o non applicabile | nessuna | no | nessuna CI ARM64 | non applicabile finché ARM64 non è dichiarato |
| 98-30 | profili Docker/Compose e Python equivalenti | parziale | U-98-INSTALL | parziale | Compose esegue solo il replay offline senza rete | serve un host con container |
| 98-31 | avvio automatico, watchdog, riavvio con attesa e arresto pulito | coperto | PRODUCT-OPS | parziale | unità systemd pronta solo per replay e gateway | Agent37 non usa systemd |
| 98-32 | backup, ripristino, aggiornamento, rollback e migrazione fra VPS | coperto | U-98-HOST-RECOVERY, PRODUCT-OPS | parziale | copre configurazione e replay; manca lo stato completo di motore e OAuth | serve una seconda macchina |
| 98-33 | collaudo reale con ChatGPT e Claude | coperto | HRM-05, Q5 | parziale | - | login e MFA del proprietario; pubblicazione protetta |
| 98-34 | collaudo con Codex e altri client compatibili | parziale | HARD-FINAL, Q5 | no | Codex e OpenClaw citati dai gate, nessuna prova fatta | disponibilità dei client |
| 98-35 | Secure MCP Tunnel come seconda modalità di connessione | mancante | nessuna | no | nessun codice | condizioni del client; nessun costo ammesso |
| 98-36 | manuale di installazione, collegamento, sicurezza e matrice endpoint/client | coperto | MC88-MANUAL | parziale | - | dopo HARD-FINAL, oggi sospesa |
| 98-37 | revisione indipendente e prove finali sul candidato | coperto | HARD-FINAL | no | - | #152 sospesa dal proprietario |
| 98-42 | comando uninstall che non cancelli i dati | mancante | nessuna | no | nessun codice e nessuna unità trovati | nessuno |

### #98 commenti

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 98-38 | FU-98-A: conformità di ogni strumento esposto | parziale | FU-98-A, HARD-FINAL | parziale | provati tre profili con fixture; confronto campo per campo non eseguito (88-18) | prove provider separate |
| 98-39 | FU-98-B7: «una scheda per operazione» dopo il registro | parziale | FU-98-B7, SIMMER-IMPORT-WRITE, SIMMER-SETTINGS-WRITE | parziale | registro consegnato; 4 operazioni hanno unità condizionali, 36 restano senza scheda | in parte richiede un piano superiore |
| 98-40 | dati realtime, eventi e salute del collector esposti via MCP | coperto | R103, Q4 | parziale | flussi non collegati al collector comune | - |
| 98-41 | persistenza OAuth e sua migrazione, con backup sigillato di chiavi e segreti | parziale | HRM-05, PRODUCT-OPS | parziale | prova solo in laboratorio; lo stack completo è NOT_RUN | segreti sotto controllo del proprietario |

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
| R101-06 | variazioni di quota nel tempo | parziale | R1 | parziale | l'operatore esiste nel replay; variazione percentuale e finestra sui feed reali no | un vuoto nel feed vale «sconosciuto» |
| R101-07 | bid, ask, spread, liquidità e profondità come condizioni | parziale | R1, Q4 | parziale | spread già disponibile nel replay (`spread_micros`); profondità no | dipende dal feed |
| R101-08 | condizioni pre-match e live | parziale | D1, R1 | no | nessun campo collegato | orario dell'evento ≠ minuto di gioco |
| R101-09 | risultato e minuto di gioco dal provider | parziale | D1, R1 | no | nessuna fonte collegata alle regole | solo dove il provider li pubblica |
| R101-10 | AND, OR, NOT | coperto | R1, Q4 | parziale | presenti in R1, assenti nello schema v1 | - |
| R101-11 | ingressi e uscite automatiche | coperto | Q4 | no | il motore di `main` riceve decisioni già prese | solo simulazione |
| R101-12 | stake fisso e percentuale | parziale | Q4 | parziale | fisso previsto; percentuale senza base definita | - |
| R101-13 | budget indipendente per strategia | coperto | Q4 | parziale | salvato, non applicato | - |
| R101-14 | esposizione e perdita giornaliera | parziale | Q4 | no | esposizione in Q4; perdita giornaliera senza criterio | serve definire giorno e fuso |
| R101-15 | stop-loss e take-profit | coperto | R101-RUNTIME, Q4 | parziale | non dichiarabili nella strategia v1 | - |
| R101-16 | cashout parziale e totale | coperto | R101-RUNTIME, Q4 | parziale | percorso separato | - |
| R101-17 | hedging | parziale | R1, T1, Q1, 102-C, FU-98-B2, Q2, Q4, R104-EXACT-DUTCH, Q3 | no | trailing stop e hedging senza codice; il registro in #88 li assegna per profilo a unità in parte residue, i cui criteri non li citano | servono esiti opponibili e liquidità; nessun automatismo reale |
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
| R101-33 | notifiche automatiche | parziale | PRODUCT-OPS, Q4 | no | recapito non implementato | canale da autorizzare |
| R101-34 | gestione completa via MCP | coperto | M1, Q4, Q5 | parziale | solo bozze e report locali | scritture remote da autorizzare |
| R101-35 | commissioni e P&L netto | coperto | C111-OWNSIM, Q4 | parziale | - | riscontro autentico per provider |

### #101 regole RB, scoperta DD, bozze DR

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| RB01 | provider, ambiente e account autorizzati | coperto | D1, B1 | sì | - | - |
| RB02 | sport, nazione, competizione, squadre | parziale | D1, R1 | parziale | leggibili, non usabili come condizione | tassonomia del provider |
| RB03 | liste di eventi e mercati, esclusioni e TUTTI | parziale | D1, R1, T1 | no | nessuna selezione dinamica | - |
| RB04 | pre-match/live, giorno e fascia oraria | parziale | D1, R1 | no | nessun fuso o ora legale nelle regole | - |
| RB05 | quota minima/massima e miglior prezzo | coperto | R1, Q4 | parziale | - | - |
| RB06 | rialzo, ribasso e attraversamento | coperto | R1, Q4 | parziale | operatori presenti; vedi R101-06 | - |
| RB07 | spread, liquidità, profondità e volume | parziale | R1, Q4 | parziale | spread sì, profondità e volume no | - |
| RB08 | slippage e commissioni massime | parziale | C111-OWNSIM | parziale | calcolati, non limitabili dalla strategia | fee assente ≠ zero |
| RB09 | minuti all'inizio o alla fine, punteggio | parziale | D1, R1 | no | vedi R101-08/09 | nessuna deduzione dalle quote |
| RB10 | durata massima, cadenza, cooldown, persistenza | parziale | R1, T1 | parziale | FOR e cadenza presenti; durata della posizione no | - |
| RB11 | stake fisso o percentuale; budget giornaliero | parziale | Q4 | parziale | vedi R101-12/14 | - |
| RB12 | esposizione per evento, mercato e strategia; massimo operazioni | parziale | Q4 | parziale | esposizione per strategia in Q4; per evento da precisare | - |
| RB13 | perdita massima, obiettivo, perdite consecutive, pausa e ripresa | parziale | R1, T1 | no | nessun codice; le unità assegnate sono chiuse | definire giorno, fuso e ripresa |
| RB14 | AND e comparatori semplici | coperto | R1 | sì | - | - |
| RB15 | OR, NOT, IF/ELSE, BETWEEN, IN, gruppi annidati | coperto | R1 | sì | solo replay finché Q4 non è integrata | - |
| RB16 | CROSS, FOR, ONCE | coperto | R1, Q4 | parziale | persistenti nel replay offline | - |
| RB17 | più regole con priorità, limiti e ripetizione | parziale | R1, M1 | parziale | priorità nel replay; gestione per singola regola no | - |
| RB18 | BUY/SELL, punta/contro, maker/taker, MARKET/LIMIT | parziale | C111-OWNSIM, L1 | parziale | vedi R101-20 | SELL e lay non equivalgono |
| RB19 | cashout e SL/TP; trailing stop e hedging | parziale | R1, T1, Q1, 102-C, FU-98-B2, Q2, Q4, R104-EXACT-DUTCH, Q3 | no | trailing stop e hedging senza codice; il registro in #88 li assegna per profilo a unità in parte residue, i cui criteri non li citano | uno stop non garantisce l'esecuzione |
| RB20 | dutching Kalshi e multiple SX | coperto | R104-EXACT-DUTCH, SX-RFQ, L2 | parziale | - | vedi R101-18/19 |
| RB21 | notifica, sospensione e ripresa | parziale | Q4, PRODUCT-OPS | parziale | - | - |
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

### #101 casi end-to-end E2E

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| E2E-01 | elencare provider, sport, competizioni e mercati | coperto | D1, M1, Q5 | parziale | - | diritti reali di ciascun client |
| E2E-02 | creare una strategia parlando con l'AI | coperto | D1, B1, M1, Q5 | parziale | - | client reali da provare |
| E2E-03 | comporre le regole supportate | coperto | R1, M1, Q5 | parziale | limitato al catalogo attuale | - |
| E2E-04 | salvataggio automatico a ogni modifica accettata | coperto | B1, M1, Q5 | sì | - | - |
| E2E-05 | riprendere da un altro client | coperto | B1, HRM-05, Q5 | parziale | - | ChatGPT ↔ Claude da provare |
| E2E-06 | riepilogo prima della conferma | coperto | B1, M1, Q5 | sì | - | - |
| E2E-07 | salvare senza attivare | coperto | B1, M1, Q5 | sì | - | - |
| E2E-08 | backtest dalla stessa configurazione | coperto | R1, M1, Q5 | parziale | - | - |
| E2E-09 | simulazione PAPER su dati autentici | coperto | T1, Q4, Q5 | parziale | - | - |
| E2E-10 | attivazione separata e autorizzata | coperto | B1, Q4, Q5 | parziale | manca il servizio da attivare | - |
| E2E-11 | chiudere entrambi i client senza fermare il motore | coperto | Q4, Q5 | no | - | collaudo da eseguire |
| E2E-12 | 24 ore autonome con client scollegati | coperto | Q1, Q2, Q3, Q4 | no | - | collaudo da eseguire per ogni profilo |
| E2E-13 | acquisire nuovi eventi e mercati | parziale | D1, R1, T1, Q4 | no | vedi DD06 e DD07 | - |
| E2E-14 | ingressi e uscite automatiche | coperto | Q1, Q2, Q3, Q4 | parziale | - | solo ambienti virtuali e PAPER |
| E2E-15 | applicare tutte le protezioni configurate | parziale | Q1, Q2, Q3, Q4 | parziale | perdita giornaliera e consecutiva assenti | - |
| E2E-16 | strategie simultanee sullo stesso esito | coperto | MP-LEDGER-ATTR, Q4 | parziale | - | - |
| E2E-17 | ripresa dopo riavvio senza duplicati | coperto | R103-RECOVERY, Q4 | parziale | - | - |
| E2E-18 | risultati, storico, saldo, P&L e motivazioni | coperto | T1-PAPER-ATTR, Q4 | parziale | - | - |
| E2E-19 | modificare, sospendere e riattivare | coperto | B1, Q4 | parziale | - | - |
| E2E-20 | notifiche con outbox persistente, nessun duplicato dopo un crash, report al rientro | parziale | PRODUCT-OPS, Q5 | no | recapito non implementato | canale da autorizzare |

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
| 88-11 | dutching e coperture | parziale | C111-OWNSIM, FU-98-B2, R104-EXACT-DUTCH, Q4 | parziale | dutching presente; coperture assenti (R101-17) | - |
| 88-12 | rischio, stop-loss e take-profit | coperto | FU-98-B5+B6, R101-RUNTIME | parziale | - | creazione SIM non stabilita dal provider |
| 88-13 | backtesting | coperto | R101-BACKTEST | sì | - | parità con l'SDK non provata |
| 88-14 | position sizing e controllo preventivo del saldo | parziale | R101 | parziale | esiste un controllo preventivo SIM (`native-preflight.mjs`); nessun dimensionamento (Kelly, EV) | - |
| 88-15 | Reactor | sospeso o non applicabile | R103 | no | nessuno schema; R103 non lo sostituisce | piano Pro/Elite; «nessuna PR a piano invariato» |
| 88-16 | Autoresearch | sospeso o non applicabile | R101-BACKTEST | no | strumenti solo dichiarati | piano Pro/Elite; 403 su Free |
| 88-17 | funzioni avanzate, skill e piani | parziale | C111-AVAIL | parziale | 8 operazioni sulle skill senza chiamata, assegnate a unità chiuse | attribuzioni e compensi del provider |
| 88-18 | parità REST e SDK campo per campo | parziale | FU-98-B7-PROJECTION | parziale | NOT_RUN su 88 operazioni | - |
| 88-19 | gateway MCP universale con tutte le capacità applicabili | parziale | FU-98-B7, FU-98-A | parziale | vedi 98-02 | - |
| 88-20 | compatibilità multi-client e multi-agente | parziale | HRM-05, Q5, HARD-FINAL | parziale | OpenClaw e Codex citati dai gate, nessuna prova | - |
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
| 88-29 | parità fra otto profili (21/12) | coperto | Q1, Q2, Q3, Q4, P2, EX-SX, EX-SM, EX-KA, EX-PO, RC-SX, RC-SM, RC-KA, RC-PO, WIRE-SX, WIRE-SM, WIRE-KA, WIRE-PO | parziale | - | profili reali solo in lettura o disabilitati |
| 88-30 | copia di una strategia fra provider come bozza inattiva | coperto | P1 | parziale | - | - |

### #88 percorsi di prodotto KIT

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| KIT-INSTALL | installazione su VPS pulita con provenienza verificata | coperto | PRODUCT-SETUP, HARD-FINAL | parziale | - | host indipendente non disponibile |
| KIT-HOST | indipendenza da Agent37 e OpenClaw, ripetibilità | coperto | PRODUCT-SETUP, HARD-FINAL | parziale | - | - |
| KIT-GUIDE | primo avvio guidato senza codice | coperto | PRODUCT-SETUP | parziale | - | - |
| KIT-SECRETS | gestione locale e rotazione delle chiavi | parziale | PRODUCT-SETUP, LIVE-GUARD | parziale | il criterio dell'unità non cita la rotazione | le chiavi restano al proprietario |
| KIT-TLS | HTTPS, OAuth, discovery e revoca | coperto | HRM-05, PRODUCT-SETUP | parziale | - | pubblicazione da approvare |
| KIT-CHAT | collegamento di ChatGPT e Claude | coperto | HRM-05, Q5 | parziale | - | accesso e consenso del proprietario |
| KIT-SMOKE | verifica iniziale di servizi e capacità | coperto | PRODUCT-SETUP, M1, Q5 | parziale | - | - |
| KIT-UPDATE | aggiornamenti, avvisi e rollback | coperto | PRODUCT-OPS | parziale | - | - |
| KIT-BACKUP | backup automatici, conservazione e verifica | parziale | PRODUCT-OPS | parziale | programmazione e conservazione non sono nel criterio | - |
| KIT-MIGRATE | migrazione tra VPS con un solo scrittore | coperto | PRODUCT-OPS | parziale | - | serve una seconda macchina |
| KIT-HEALTH | risorse, log e allarmi con soglie | coperto | PRODUCT-OPS | parziale | - | - |
| KIT-RESTART | riavvio, H24 e recupero | coperto | T1, PRODUCT-OPS, Q4 | parziale | - | - |
| KIT-DOC | manuale italiano e passaggio di consegne | coperto | MC88-MANUAL | parziale | - | dopo HARD-FINAL |

### Altre decisioni del proprietario

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| DEC-0001a | SM-DEC-0001: capitale condiviso fra agenti e strategie, prenotazione, nessuna doppia allocazione | coperto | MP-LEDGER, MP-LEDGER-ATTR, Q4 | parziale | prenotazione atomica presente nel registro, non usata da un motore | - |
| DEC-0001b | SM-DEC-0001: limiti di esposizione individuali e globali, P&L per agente | parziale | MP-LEDGER-ATTR, Q4 | parziale | limite globale fra agenti non citato dai criteri | - |
| DEC-0001c | SM-DEC-0001: wallet gestito Simmer condiviso e riconciliazione centralizzata | coperto | 102-C, Q2 | parziale | - | prova autentica solo con un nuovo mandato SIM |
| DEC-0001d | SM-DEC-0001: wallet privati, esterni e dedicati pronti ma disabilitati | sospeso o non applicabile | WAL-SM | no | solo contratti | sospesa dal proprietario |
| DEC-0001e | SM-DEC-0001: compatibilità Free, Pro ed Elite e limiti per ogni funzione | parziale | C111-AVAIL, FU-98-B7 | parziale | vedi 98-17 | piani superiori non acquistati |
| DEC-0007 | SM-DEC-0007: nessuna funzione supportata resta fixture o segnaposto; tracciabilità di ogni voce | parziale | FU-98-B7, FU-98-A | parziale | vedi 98-02 | molte richiedono piano o mandato |
| DEC-0008a | SM-DEC-0008: 24 prove HARD REAL, compresa la latenza p50/p95/p99 | coperto | HARD-FINAL, HRM-05 | parziale | - | #152 sospesa |
| DEC-0008b | SM-DEC-0008: applicazioni Python esterne come client | parziale | HARD-FINAL | no | citate dalla matrice client in `roadmap/HARD_REAL_MCP.md`; nessuna prova | - |
| DEC-0009 | SM-DEC-0009: dieci suite HARD permanenti | coperto | HARD-FINAL | parziale | - | #152 sospesa |
| DEC-0011 | SM-DEC-0011: SQLite/PostgreSQL con migrazione senza perdite e scrittore esclusivo | parziale | MP-LEDGER, U-98-HOST-RECOVERY | parziale | PostgreSQL solo per il libro SIM | - |
| DEC-0011b | SM-DEC-0011: adattatore JavaScript per Sites e plugin privato | parziale | HRM-05 | parziale | sede F09 → HRM-05, il cui criterio non li cita | account e pubblicazione del proprietario |
| 101-11 | #101, 7864761635: esposizione residua se un batch o un dutching riesce solo in parte | coperto | FU-98-B1, FU-98-B2 | parziale | - | nessun rollback presso Simmer |
| 98-43 | #98, 7909818377: DNS indipendente, ripristino completo, passaggio con un solo scrittore | coperto | PRODUCT-OPS, HRM-05 | parziale | - | dominio e seconda macchina |
| 88-31 | #88, 7994906753: condizioni per pubblicare in modo permanente il connettore | coperto | HRM-05, PRODUCT-OPS | parziale | collaudo congiunto da eseguire | MemAvailable ≥ 1,5 GiB, 24 ore continue |

### Controllo incrociato #77, #103, #104, #113, #115

| ID | Requisito | Copertura | Unità | Software oggi | Lacuna | Limitazione |
|---|---|---|---|---|---|---|
| 77-01 | due modalità di connessione: HTTPS autenticato e Secure MCP Tunnel | parziale | HRM-05, PRODUCT-SETUP | parziale | HTTPS autenticato previsto; manca il Tunnel (98-35) | - |
| 77-02 | hosting intercambiabile: VPS Linux/Windows, Render, Railway | parziale | PRODUCT-SETUP | parziale | solo elenco di verifica | alcuni richiedono dischi a pagamento |
| 77-03 | client indipendenti: Codex e OpenClaw | parziale | HARD-FINAL, Q5 | no | vedi 98-34 | - |
| 77-04 | compatibilità con Grok | mancante | nessuna | no | nessuna unità trovata | supporto MCP del client da verificare |
| 103-01 | collector comune con tutti i feed ufficiali | parziale | R103, Q4 | parziale | ogni flusso ha un raccoglitore proprio | - |
| 103-02 | webhook e avvisi Simmer | parziale | FU-98-B7 | no | registrazione e cancellazione senza chiamata | serve un indirizzo pubblico; scrittura sul conto |
| 103-03 | distribuzione dei dati via REST, SDK e dashboard del progetto | parziale | R103 | no | unità chiusa con la sola distribuzione MCP; REST, SDK e dashboard assenti | - |
| 103-04 | collaudo H24 per feed con soglie fissate prima | coperto | Q1, Q3, Q4, PRODUCT-OPS | no | - | da eseguire |
| 104-01 | catalogo, quote, book, storico e WebSocket Kalshi | coperto | R104, R104-WS, P2 | parziale | - | letture private: solo saldo autorizzato |
| 104-02 | ordini, fill e posizioni in Demo | coperto | R104-DEMO | no | nessun adattatore | credenziali Demo e mandato |
| 104-03 | accesso tramite REST e SDK del progetto | mancante | nessuna | no | come 103-03 | - |
| 113-01 | funzionamento senza Simmer (M05) | coperto | MP-SIMMER-OPTIONAL, HARD-FINAL | sì | - | scenario su VPS pulita da eseguire |
| 113-02 | contabilità anche su PostgreSQL (M10) | parziale | MP-LEDGER | parziale | solo per il libro SIM | già rilevato nella #224 |
| 113-03 | dashboard, avvisi, report ed esportazione (M17) | parziale | U-98-ADMIN, R103, PRODUCT-OPS | parziale | dati locali; recapito e interfaccia assenti | - |
| 113-04 | firme, custodia e idoneità documentate per ogni provider, modalità isolate (M18) | parziale | MP-CORE | parziale | solo architettura, come assegnato; una firma separata è una deduzione, non un testo della #113 | mandato separato e verifica legale |
| 113-05 | certificazione con fondi reali | mancante | nessuna | no | QUAL la esclude | denaro reale non autorizzato |
| 115-01 | ogni capacità pubblica SX Bet via MCP | parziale | SX-V3-READ, A1, P2 | parziale | 30 GET Toronto su 38; Mainnet: insieme fisso di letture | permessi della chiave |
| 115-02 | funzioni partner, privacy, wallet e fondi | sospeso o non applicabile | SX-ACCOUNT-EXTRAS, WAL-SX | no | nessun trasporto | sospese dal proprietario |
| 115-03 | ciclo completo degli ordini virtuali Toronto | coperto | L1, SX-TORONTO-CERT, Q1 | parziale | solo giornale offline | sviluppo oggi limitato alla parte non esecutiva |
