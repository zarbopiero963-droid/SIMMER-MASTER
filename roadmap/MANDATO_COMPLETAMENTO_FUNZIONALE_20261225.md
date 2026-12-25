# Registro permanente del mandato di completamento funzionale del 25 dicembre 2026

**Fonte originale:** messaggio del proprietario del 25 dicembre 2026, ore 22:32 CET; [trascrizione integrale #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8078674578) e [indice di tracciabilità](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8078721731). Richiami [#97](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97#issuecomment-8078682215), [#181](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/181#issuecomment-8078682607).

**Natura:** archivio documentale e indice, non un nuovo DAG, non un'estensione di perimetro, non un'autorizzazione finanziaria. Il [DAG approvato](../evidence/total-reconciliation-20261218/E_EXECUTION_DAG_APPROVED.csv) resta autorevole; le decisioni precedenti del proprietario restano preservate. 78 principali: 42 integrate software, 35 residue e 1 sospesa. 11 condizionali perseguibili e 8 sospese. La modalità LIVE è un requisito storico non soddisfatto, distinto dalla simulazione locale fittizia, senza un piano di implementazione reale. LIVE OFF, MAINNET WRITE OFF, budget reale €0. Nessuna spesa, ordine, firma transazionale, movimento di fondi, nuova esposizione o modifica infrastrutturale autorizzata da questo archivio.

## Indice delle responsabilità e tracciabilità

- **Responsabile temporaneo di coordinamento:** Dot, solo per attività consentite e già autorizzate. Claude non assegnato durante la sua indisponibilità; eventuale subentro registrato nella #181. Per ogni riga, implementatore e revisore indipendente vengono registrati nella relativa PR; non attribuire lavoro a chi non lo ha preso in carico.
- **Titolare:** decisioni nuove, credenziali/MFA/client che richiedono presenza, costi e autorizzazioni sensibili. Nessuna conferma ordinaria ripetuta; le limitazioni esterne o operative rimangono BLOCKED/NOT_RUN.
- **Stato per capacità e prova richiesta:** leggere la riga Cxx della [matrice canonica #226, fotografia esatta 7ea2738](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/7ea273b8c9a6d23512df846a99d5f00743b7f7d1/evidence/total-reconciliation-20261218/REQUIREMENTS_MATRIX_20261225.csv), le colonne `sede`, `unita_citate`, `stato_software`, `prova_necessaria`, `lacune`, `voci_originali`, `fonti`. Il [registro dei 223 riferimenti originali](../evidence/total-reconciliation-20261218/REQUIREMENTS_GAP_20261225.csv) preserva fonti, stato storico e corrispondenze. Non duplicare mantenendo due matrici divergenti. Le sedi «da decidere» rimangono tali, con unità citate solo come riferimento.
- **Stati sulla fotografia #226:** 4 software SÌ (C02,C33,C46,C67), 7 NO applicabili (C05,C06,C13,C25,C28,C29,C42), 55 PARZIALE applicabili. 66 applicabili su 70 capacità distinte. C38 sospesa, C39 limite esterno, C61 esclusa dal proprietario, C64 storico LIVE non soddisfatto (fuori denominatore applicabile). Non promuovere a certificazione operativa sulla base del solo stato software. Per ogni requisito della tabella, le righe Cxx indicano stato, responsabilità funzionale, prova e lacune; la colonna evidenze indica PR/saggi effettivamente disponibili o prova residua.
- **Fotografia operativa:** base `46e103230b97ead697cfea70da518fb940f3471e`, #232 CI pre 5/5 e post 3/3 [verificate](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/232#issuecomment-8078992371); nessuna promozione di unità.
- **Evidenze:** [#224](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/224), [#226](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/226), [#227](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/227), [#228](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/228), [#229](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/229), [#230](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/230), [#231](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/231), [#232](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/232). #230 è fotografia documentale di 291 moduli/620 candidati (294 statici, 326 classificati non verificati); non è certificazione runtime. I registri [moduli](../evidence/total-reconciliation-20261218/MODULE_SEMANTIC_CURRENT_20261225.csv), [parametri](../evidence/total-reconciliation-20261218/MODULE_PARAMETER_REVIEW_20261225.csv) e [classi ristrette](../evidence/total-reconciliation-20261218/MODULE_RESTRICTED_TYPE_CLASSIFICATION_20261225.csv) conservano il dettaglio per riga. Stati ed evidenze future si aggiornano nei registri canonici con SHA, ambito, prova, risultato e revisione, non mediante una seconda roadmap.

| Punto / requisiti mappati | Capacità e unità esistenti (stato di base nella matrice) | PR/evidenze e prova residua |
|---|---|---|
| 1 Creazione manuale/assistita, AND/OR/NOT | C43 Q4, C44 Q5, C46 B1; R1/M1/R101 | #155–159, #227–229 software/fixture; confronto deterministico stesso input/regola, percorso guidato e client reali ancora NOT_RUN. |
| 1 Condizioni multiple d'ingresso/uscita | C43,C55,C70 Q4; R1/R101-RUNTIME | #227–229 software parziale; regressione locale fittizia delle regole combinate, non prova operativa. |
| 1 Filtri sport/competizione/evento/mercato; tempo, quote, variazione, spread, liquidità | C34 P2, C47–50 Q4 (C48–50 SUP-03 non nuova unità) | #154,#180,#197/#200 campioni di lettura; #227–229 fixture. Verifica di freschezza, assenza/UNKNOWN, no fonte statistica esterna. |
| 1 Concorrenza, stesso mercato/esito e contabilità separata | C54,C65 Q4; MP-LEDGER-ATTR/T1-PAPER-ATTR | #157/#190 e #227–229 componenti sintetici; isolamento/conservazione contabile locale e concorrenza da qualificare. |
| 1 Duplicazioni, budget individuali/globali, esposizione/perdita | C51,C52,C53,C57,C65 Q4; C52/53 SUP-03 storico non nuova unità | #227–229 componenti; verificare limiti, recupero e assenza duplicazioni in fixture indipendenti. H24 NOT_RUN. |
| 1 Stop loss, take profit, trailing stop, hedging, cashout totale/parziale | C55,C56 Q4; C111-OWNSIM/R101-RUNTIME | #227–229 solo porzioni software; prove locali fittizie, nessun invio o certificazione reale. |
| 1 Persistenza, crash/recovery, scheduler H24 | C45,C57,C58 Q4, C16 PRODUCT-OPS | #228–229 integrati; 24h autonome software NOT_RUN. |
| 1 Backtesting, confronto performance, PAPER con dati autentici dove consentito, fee e P&L netto | C60 Q5, C59,C48 Q4; R101-BACKTEST | Software replay, #227–229 fixture; #197/#200 letture pubbliche indipendenti. Non dedurre risultati operativi da letture/fixture; prove comparative locali fittizie. |
| 1/5 Portabilità delle strategie (storico complementare) | C40 P1 | #169 bozza inattiva, nessun privilegio ereditato; parità provider residuale. |
| 2 Toronto, Mainnet, Simmer, Kalshi Demo/Production, Polymarket diretto | C34 P2,C35 Q4,C36 R104-DEMO,C37 SX-TORONTO-CERT,C41 HARD-FINAL,C32 102-C storico,C33 MP-SIMMER-OPTIONAL | Otto profili nel DAG, non equivalenti; evidenze read-only #113/#181 distinte dalle operazioni storiche non autorizzate; HARD-FINAL sospesa #152. |
| 2 Auth, permessi, credenziali, separazione ambienti | C01 sede da decidere (U-98-ADMIN), C04 HRM-05,C07 PRODUCT-SETUP,C08 PRODUCT-OPS/HARD-FINAL,C11 LIVE-GUARD,C10 PRODUCT-OPS/HARD-FINAL | #166–174 security/compat, #201/#225 letture e isolamento campioni, #231 file privati. Scope effettivo per profilo NOT_VERIFIED; prove difensive dedicate non attestate; zero scritture. |
| 2 Catalogo, quote/book, REST/WS, commissioni, paginazione | C34 P2,C35 Q4,C27 sede da decidere,C47–48 Q4 | #154/#180 Toronto software, #197/#200 27 strumenti pubblici su due revisioni, 4/4 parità a campione, non completezza globale; distinguere REST/WS e fee. |
| 2 Saldo, posizioni, storico read-only | C68 sede da decidere (P2/FU-98-B7-PROJECTION), C27 P2 citata | Simmer #201 2/2 private summary REST/MCP, linked values NULL; SX Mainnet REST 8/8, Kalshi REST balance HTTP200, Polymarket public owner-scoped positions; private MCP parità/completezza restano parziali [#113](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-8077498247). |
| 2 Riconnessione, sincronizzazione, anomalie, compatibilità PAPER, blocco scritture | C35,C57,C59 Q4,C11 LIVE-GUARD,C31 PRODUCT-OPS/HARD-FINAL | #228–229 software e difese fixture; zero scritture reali; prove offline separate da read-only autentico, nessuna automazione provider. |
| 2 Nativo/simulato/non supportato/permessi/non verificabile; no finanza reale | C27,C30 PRODUCT-OPS/HARD-FINAL,C38 sospesa,C39 limite esterno,C41 HARD-FINAL,C42 storico non implementato,C64 storico NOT SATISFIED | #226 classificazione, #113 campioni; nessun piano per operazioni reali, nessuna spesa. |
| 3 Disponibilità, parametri, permessi, risultati, differenze REST/SDK/MCP, test, limiti Free, mancanti/negate | C27 sede da decidere (P2/FU-98-B7 ecc.),C25 sede da decidere/R103,C26 HARD-FINAL,C30 PRODUCT-OPS/HARD-FINAL,C67 FU-98-B7 | #226 registro, #197/#200/#201 autentico campioni; confronti campo-per-campo di sole letture ammissibili. |
| 3 36 operazioni Simmer non richiamabili e 14 negate | C27,C69 (C111-AVAIL),C28/C29 sede da decidere,C68 | #226 §4 e registro separato, 36 =20+13+3 (21 GET/15 altri); 14 mantenere DENY; nessun aggiramento, nessuna estensione. |
| 4 Avvio/arresto, risultati simulazioni, errori/disconnessioni, limiti, posizioni prive di protezione, anomalie contabili, dinieghi, kill switch, H24, report | C18,C16 PRODUCT-OPS,C45/C53/C57/C58 Q4,C11 LIVE-GUARD | #227–229 log/monitor componenti; recapito effettivo, dedup crash, stato persistente e report NOT_RUN; solo canali autorizzati. C29 webhook provider separato e non autorizzato. |
| 5 Linux pulita/Windows/installazione riproducibile, configurazione guidata | C12,C14,C15 PRODUCT-SETUP (HARD-FINAL sospesa),C63 MC88-MANUAL | #163/#174/#214/#219/#222 fixture/pacchetto; #232 integrata, 10/10 e 5/5 mutation, R1 positiva, CI pre 5/5 e post 3/3 confermate. VPS pulita/Windows ACL effettive NOT_RUN. |
| 5 Avvio automatico; backup, restore, migrazione, configurazioni/strategie/storico, DB, aggiornamento/rollback | C16,C17,C19 PRODUCT-OPS,U-98-HOST-RECOVERY | [7/7 campione installato inattivo](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8077657827) senza credenziali/servizio. A→B→A storico fixture; auth persistence storico [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8078044064), migrazione stato completo/H24 NOT_RUN. |
| 5 Credenziali, istanze duplicate, disinstallazione sicura, indipendenza Agent37/Composio | C05/C06/C07 PRODUCT-SETUP,C08 PRODUCT-OPS/HARD-FINAL,C13 PRODUCT-SETUP (SUP-05),C15,C63; C33 MP-SIMMER-OPTIONAL non equivale a hosting indipendente | #231 protezione file POSIX 18 scenari/5 mutations; cifratura/rotazione/ripristino vero NON certificati; disinstallazione NO; hosting clean VPS/Windows/dipendenze C15/C63. Composio specifico non mappato letteralmente → documentare senza nuova unità. |
| 6 ChatGPT e Claude autentici, auth/scope/revoca/segreti | C22 Q5,C04/C09 HRM-05,C01/C02 U-98-ADMIN,C06/C07 PRODUCT-SETUP,C20 HRM-05,C21 PRODUCT-OPS,C23/C24/C66 limiti client | ChatGPT catalogo Toronto pilot PASS temporaneo; #166–174 lab, OAuth/MFA storico; Claude/refresh strumenti/account remoto/H24 NOT_RUN separati. |
| 6 VPS differenti, configurazioni/strategie PAPER, monitor/report, indipendenza AI | C15/C17,C43–46,C58 Q4,C18 PRODUCT-OPS,C22 Q5 | #169 bozza inattiva, #227–229 componenti locali, backup 7/7; prove client autentiche/24h autonome NOT_RUN, owner interviene per login/MFA/presupposti sensibili. |
| 7 291 moduli/620 parametri: scopo, categoria, tipo/unità, origine, configurabilità, validazione, persistenza, accessibilità, effetto, test, unità | C03 sede da decidere (U-98-ADMIN, SUP-02),C62 HARD-FINAL,C67 FU-98-B7 | #230: 291/620, 294 statici +326 classificati NOT_VERIFIED; runtime NOT_RUN per tutti. #231 census aggiornato e #232 integrata con tre righe; nessuna promozione. Rinvio alle righe CSV per parametro, non inventare valori/esporre segreti. |
| 7 Impostazioni utente/admin/costanti/sensibili/invarianti/protezioni; non esporre; aggiornare censimento | C03,C01,C06,C07,C11,C62 | #230 classificazione; protezioni immutabili, hash/census delta solo dopo source; prove funzionali nel perimetro consentito, classi ristrette NON_VERIFICATE. |
| 8 LIVE amministratore/deterministico, regole definite dal proprietario, distinzione PAPER/LIVE, mancanze/limiti/dipendenze e copertura | C64 storico senza sede operativa,C42 NO e C41 parziale,C11 difesa,C58 PAPER | [#181](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/181#issuecomment-8076848974) e #226 C64: requisito storico non soddisfatto, fuori implementazione/qualifica reale; nessun piano operativo o promessa. Nessuna attivazione, ordine o fondi. |
| 9 VPS H24 autonoma, AI/MCP chiusi, determinismo, continuità, recupero, limiti, contabilità, duplicazioni, isolamento scritture | C58,C57,C51,C53,C54,C65 Q4,C16/C18 PRODUCT-OPS,C11 LIVE-GUARD,C62 HARD-FINAL | #227–229 software/fixture; [baseline passiva](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8077982887) in corso NON equivale a H24 motore/carico; collaudo autonomo simulato isolato NOT_RUN, evidenza indipendente necessaria. |
| 10 78 unità/11 perseguibili/8 sospese, 223 riferimenti/70 capacità/26 schede e issue #88/#97/#98/#101/#181 | Governance trasversale, #224/#226/#230,C62,C67,C61 ESCLUSA statistiche/indicatori esterni | 42 integrate software/35 residue/1 sospesa; stima storica provvisoria 41/47/62, 8 etichette riassorbite ≠ 8 PR in meno; minimo/pianificato/massimo solo dopo eliminazione sovrapposizioni/prove. Nessuna nuova unità; Dot continua consentito, Claude in attesa quota. |
| 11 main/una PR/revisione separata/no autocertificazione/regressioni+mutation/CI pre e post/evidenze/checkpoint/zero costo/no rimozioni | Governance AGENTS §4,4.1,18,20 e C62 | #229–231 pre/post 3/3 e revisioni indipendenti; #232 R1 0B/2N, CI pre 5/5 verde, merge 46e1032 e post 3/3 confermato. Blocchi registrati, niente conferme ordinarie; preservare storico e sicurezza. |

## Mandato originale (trascrizione integrale, archivio storico)

# SIMMER-MASTER — MANDATO GENERALE DI COMPLETAMENTO FUNZIONALE

Autorizzo la prosecuzione autonoma e continuativa delle attività già approvate, senza attendere il ritorno di Claude.

L'obiettivo è completare il prodotto originale SIMMER-MASTER, non semplicemente raggiungere 78/78 unità della roadmap.

## 1. Motore universale delle strategie

Verifica e completa, nel perimetro autorizzato:

- Creazione manuale e assistita delle strategie.
- Configurazione delle condizioni AND, OR e NOT.
- Condizioni multiple di ingresso e uscita.
- Filtri per sport, competizione, evento e mercato.
- Condizioni temporali, quote, variazioni, spread e liquidità.
- Gestione contemporanea di più strategie.
- Strategie sullo stesso mercato e sullo stesso esito.
- Contabilità separata per strategia.
- Protezione dalle duplicazioni.
- Budget individuali e globali.
- Limiti di esposizione e perdita.
- Stop loss.
- Take profit.
- Trailing stop.
- Hedging.
- Cashout totale e parziale.
- Persistenza e recupero dopo crash.
- Scheduler autonomo H24.
- Backtesting e confronto delle performance.
- Simulazione PAPER con dati autentici, dove consentito.
- Calcolo delle commissioni e del P&L netto.

Non considerare una funzionalità completa soltanto perché esiste un modulo o una funzione nel codice. Verifica l'effettiva integrazione nel motore PAPER.

## 2. Integrazione completa dei provider

Riconcilia e completa le funzionalità autorizzate di:

- SX Bet Toronto.
- SX Bet Mainnet.
- Simmer.
- Kalshi Demo.
- Kalshi Production.
- Polymarket diretto.

Per ciascun ambiente verifica:

- Autenticazione e autorizzazioni.
- Catalogo dei mercati.
- Quote e order book.
- Feed REST e WebSocket.
- Saldi, posizioni e storico, in sola lettura.
- Commissioni.
- Paginazione e completezza dei dati.
- Riconnessioni e sincronizzazione.
- Gestione delle anomalie.
- Compatibilità con il simulatore PAPER.
- Protezione delle credenziali.
- Separazione degli ambienti.
- Isolamento delle scritture finanziarie.

Distingui le funzionalità native del provider da quelle simulate localmente, non supportate, soggette ad autorizzazione o non verificabili.

Non effettuare operazioni finanziarie reali.

## 3. Parità REST, SDK e MCP

Completa la matrice di corrispondenza delle interfacce.

Per ogni operazione documenta:

- Disponibilità effettiva.
- Parametri supportati.
- Permessi richiesti.
- Risultati restituiti.
- Differenze tra REST, SDK e MCP.
- Copertura dei test.
- Eventuali limitazioni del piano gratuito.
- Operazioni mancanti, negate o non supportate.

Approfondisci le 36 operazioni Simmer non richiamabili e mantieni separate le 14 operazioni esplicitamente negate.

Non aggirare restrizioni, autorizzazioni o limiti commerciali.

## 4. Sistema completo di notifiche

Completa, nelle unità già previste, il sistema di notifiche e monitoraggio per:

- Avvio e arresto delle strategie.
- Risultati delle simulazioni.
- Errori e disconnessioni.
- Raggiungimento dei limiti configurati.
- Posizioni prive di protezione.
- Anomalie contabili.
- Dinieghi dei provider.
- Interventi del kill switch.
- Stato del servizio H24.
- Report periodici.

Verifica la consegna effettiva degli avvisi attraverso i canali autorizzati, senza dipendenze commerciali obbligatorie.

## 5. Installazione e migrazione universale

Completa e certifica:

- Installazione su VPS Linux pulita.
- Compatibilità Windows prevista.
- Installazione documentata e riproducibile.
- Configurazione guidata.
- Avvio automatico del servizio.
- Backup e ripristino.
- Migrazione tra VPS differenti.
- Conservazione di configurazioni, strategie e storico.
- Persistenza del database.
- Protezione delle credenziali.
- Prevenzione delle istanze duplicate.
- Aggiornamento e rollback.
- Disinstallazione sicura.
- Indipendenza da Agent37 e Composio come requisiti obbligatori.

Il software deve essere portabile e utilizzabile senza abbonamenti aggiuntivi obbligatori.

## 6. MCP universale e collegamento autentico

Completa il server MCP previsto dal progetto.

Verifica:

- Collegamento autentico ChatGPT.
- Collegamento autentico Claude.
- Autenticazione e autorizzazioni.
- Permessi granulari.
- Revoca degli accessi.
- Protezione dei segreti.
- Compatibilità con VPS differenti.
- Gestione delle configurazioni e delle strategie PAPER.
- Monitoraggio e report.
- Indipendenza del motore dai client AI.

Se una verifica richiede un mio intervento, registra il prerequisito e continua le altre attività indipendenti.

## 7. Audit integrale dei 291 moduli e 620 parametri

Il punto di partenza attuale è:

- 291 moduli censiti.
- 620 parametri candidati.
- 294 analizzati staticamente.
- 326 classificati ma non verificati funzionalmente.

Completa l'audit funzionale nel perimetro consentito.

Per ciascun parametro determina:

- Scopo.
- Categoria.
- Tipo e unità di misura.
- Origine del valore.
- Configurabilità prevista.
- Validazione.
- Persistenza.
- Accessibilità attraverso le interfacce autorizzate.
- Effetto sul comportamento del software.
- Copertura dei test.
- Eventuale unità responsabile del completamento.

Distingui rigorosamente:

- Impostazioni modificabili dall'utente.
- Configurazioni amministrative.
- Costanti tecniche.
- Parametri sensibili.
- Invarianti di sicurezza.
- Protezioni obbligatorie non modificabili.

Non rendere configurabili protezioni che devono rimanere obbligatorie.

Non esporre segreti o dettagli riservati.

L'analisi statica non equivale alla verifica funzionale.

Aggiorna il censimento ogni volta che vengono aggiunti o modificati moduli.

## 8. Requisito originale LIVE

Mantieni integralmente documentato il requisito originale della modalità LIVE attivabile dall'amministratore.

Ribadisco che il prodotto richiesto è un software deterministico, non un agente AI che prende decisioni finanziarie.

Le strategie, le condizioni, i limiti e l'attivazione sono definiti dall'utente.

Documenta separatamente:

- Architettura PAPER.
- Requisiti originali LIVE.
- Funzionalità mancanti.
- Limitazioni tecniche.
- Limitazioni operative degli agenti.
- Dipendenze e prerequisiti.
- Eventuali requisiti non coperti dalle 78 unità.

Non dichiarare soddisfatta la modalità LIVE attraverso il solo completamento del PAPER.

Questo mandato non autorizza l'attivazione LIVE, l'invio di ordini reali o l'utilizzo di fondi.

## 9. Certificazione operativa H24

Completa i prerequisiti del collaudo Q4 e procedi con le verifiche PAPER autorizzate.

Il collaudo deve dimostrare:

- Funzionamento autonomo sulla VPS.
- ChatGPT, Claude e MCP scollegati.
- Applicazione deterministica delle strategie definite dall'utente.
- Continuità del servizio.
- Recupero dopo guasti e riavvii.
- Rispetto dei limiti.
- Coerenza contabile.
- Assenza di duplicazioni.
- Isolamento delle scritture finanziarie.

Non dichiarare Q4 certificata senza evidenze verificabili.

## 10. Riconciliazione e prosecuzione autonoma

Riconcilia tutte queste attività con:

- Le 78 unità ufficiali.
- Le unità condizionali.
- I 223 riferimenti originali.
- Le 70 capacità distinte.
- Le 26 schede MASTER CONTROL.
- Le issue #88, #97, #98, #101 e #181.

Aggiorna la stima delle PR residue, distinguendo:

- Minimo.
- Pianificato.
- Massimo.
- Attività già assorbite.
- Attività supplementari.
- Attività sospese o soggette ad autorizzazione.

Non aggiungere nuove unità senza mia approvazione.

Non aspettare domenica e non interrompere l'intero progetto per l'indisponibilità di Claude.

Continua autonomamente tutte le attività consentite, rispettando le dipendenze effettive.

## 11. Governance obbligatoria

- Main come unico riferimento ufficiale.
- Una sola PR applicativa alla volta.
- Revisione indipendente in una sessione separata.
- Nessuna autocertificazione.
- Test di regressione e mutazione dove applicabili.
- CI verde prima e dopo ogni merge.
- Evidenze persistenti su GitHub.
- Checkpoint aggiornati.
- Nessun costo aggiuntivo.
- Nessuna eliminazione silenziosa dei requisiti originali.

Se un'attività è bloccata, documenta il motivo e continua quelle indipendenti.

Richiedi il mio intervento soltanto quando realmente indispensabile.

LIVE OFF — MAINNET WRITE OFF — BUDGET REALE 0 €.

**Procedi immediatamente.**


## Collegamento documentale: allegato commerciale 12–16

Il [registro separato dei punti 12–16](ALLEGATO_COMMERCIALE_20261226.md)
conserva integralmente la proposta documentata nella [#182](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/182#issuecomment-8078718995).
È esclusivamente documentale, non modifica le 78 unità né autorizza lo
sviluppo commerciale o il gateway; le 20 PR preliminari sono una stima
ipotetica separata. #89 e #149 restano sospese; nessuna spesa, vendita,
pagamento o attivazione. I punti 1–11 sopra sono integralmente preservati.
