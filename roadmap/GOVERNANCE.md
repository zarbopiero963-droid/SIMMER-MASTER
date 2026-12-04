# Governance V3 · autonomia dopo l'approvazione iniziale

> **Nota operativa vigente.** Per sviluppo sequenziale, integrazioni nel solo ramo di sviluppo e rinvio del collaudo esterno e dell’audit indipendente, si applicano le [decisioni attive](../MASTER_DECISIONI_DEL_PROPRIETARIO.md) e lo [stato operativo della MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2). Le disposizioni storiche riportate sotto non prevalgono. La baseline congelata al commit `8e0078ab90310c6bcb4ac3f9d722b2bad818f95b` resta immutata.

> **Profilo operativo vincolante: [SM-DEC-0001](../MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0001--simmer-pro-e-wallet-gestito)**. Pro + wallet gestito condiviso come default progettuale, SIM attivo, LIVE e capacità wallet/Elite riservate OFF; nessuna spesa. Le fasi di collaudo e i merge di sviluppo seguono il mandato successivo registrato nella [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7388126481). La contabilizzazione separata per agente e strategia non equivale a wallet distinti. I gate di produzione e autorizzazione esplicita non sono revocati.

**Stato attuale: revisione documentale.** L'autorizzazione ordinaria scatta soltanto dopo l'approvazione iniziale di questa roadmap e non autorizza alcuna operazione finanziaria, installazione attuale o bypass di branch protection. Non serve un nuovo sì del proprietario per ogni PR o merge di routine dopo il gate iniziale.

## Ciclo obbligatorio per PR

1. Dot legge la scheda, sviluppa l'intero perimetro approvato e pubblica il commit; FAST, HARD, regressione, sicurezza, recovery/rollback e GitHub Actions sono riferiti all'HEAD da approvare.
2. Dot crea la richiesta di test vincolata allo SHA su GitHub. Atlas/OpenClaw su PrimeClaws la rileva, installa solo l'artefatto isolato ammesso e chiama il nostro MCP con il client reale. Pubblica evidenze verificabili sullo stesso SHA. Il canale automatico è una deliverable PR02, non una capacità corrente.
3. ChatGPT/revisore indipendente verifica le evidenze e registra un verdetto documentato, distinto dalla produzione delle prove. Dot corregge le anomalie, invalida le evidenze interessate a ogni commit diverso e ripete i test. La FAIRNESS del ruolo non si ottiene etichettando come indipendente un’autovalutazione.
4. Dot aggiorna matrice, registro e contratti. Effettua il merge autonomamente solo dopo rilettura dell'HEAD esatto, check Actions richiesti, nessuna regressione o vulnerabilità critica irrisolta, copertura integrale del perimetro, collaudo autentico pertinente positivo, audit indipendente positivo, evidenze riproducibili, recovery e rollback verificati. Non usare override amministrativi o disattivare branch protection.
5. Dot avanza alla successiva PR indipendente o dipendente i cui prerequisiti siano soddisfatti. Se un gate è obbligatorio e bloccato, la PR resta aperta: un perimetro indipendente non eredita PASS. Il merge di un sottoinsieme non è un'opzione per aggirare un gate; ridefinire esplicitamente scope e dipendenze nell'audit.

## Blocchi e decisioni straordinarie

- `BLOCKED_PLAN`, `BLOCKED_AUTHORIZATION` e `BLOCKED_PROVIDER_CONTRACT` non sono PASS. Correggere ciò che è reversibile, richiudere le prove e far avanzare il ramo indipendente consentito.
- Coinvolgere il proprietario per acquisti/upgrade/spese, attività finanziarie reali o wallet reali, cambio sostanziale di obiettivi e blocchi non risolvibili. Operazioni regolamentate riservate restano a cura del proprietario. Non attivare operazioni reali, pagamenti, wallet, deploy o test fuori scope per implicazione.
- L'audit indipendente è un gate; l'approvazione manuale del proprietario **per ogni** merge ordinario non lo è dopo la V3 iniziale. Se l'audit non è disponibile o non è collegabile allo SHA, registrare il blocco: nessun merge.

## Dipendenza da protezione GitHub verificata

I [controlli PR02](../MERGE_PROTECTION_PR02.md) e il [passaggio a revisore distinto](../tests/openclaw/INDEPENDENT_AUDIT_HANDOFF.md) sono obbligatori per l'autonomia di merge. [Verifica attuale](../VERIFICATION_PR02.md): repository privato senza protezioni osservate, ruleset con entitlement bloccato; audit automatico non certificato. Nessuna approvazione iniziale rende lecito un bypass tecnico o un merge manuale sostitutivo. Dot può unire il commit con gate validi dopo l'approvazione iniziale, non può produrre il check indipendente.

## V3.1: assenza di scorciatoie

Un JSON Schema corretto non autorizza chiamate. Il futuro gateway deve separare identità tecnica, provider SIM, autorizzazione, scope di risorsa, intent key, journal e ricevuta. La matrice dei check è immutata; nessun merge con protezione o identità audit non collaudati.
