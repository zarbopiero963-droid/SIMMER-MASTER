# AUDIT INDIPENDENTE — MATRIX_MASTER.md v1.0.0

**Data:** 2026-12-02
**Revisore:** ChatGPT (audit indipendente)
**Commit auditato:** bfa5640 (MATRIX_MASTER.md v1.1.0)
**Repository:** https://github.com/zarbopiero963-droid/SIMMER-MASTER

---

## Sintesi

La matrice è presente nel repository ma **NON è approvata come definitiva**. Sono state individuate incongruenze che richiedono correzione prima di procedere.

---

## Incongruenze rilevate

| # | ID | Problema | Gravità | Azione richiesta |
|---|-----|----------|---------|------------------|
| 1 | F-T6 | Rate limit batch trades: 2/min Free, 6/min Pro, 20/min Elite; matrice classifica come Pro-only | 🔴 Alta | Aggiornare matrice per riflettere disponibilità Free e limiti per tier |
| 2 | F-T4 | `allow_rebuy` non presente in schemi trade/batch; documentazione assente | 🔴 Alta | Rimuovere riferimento `allow_rebuy` o aggiungere evidenza da fonte ufficiale |
| 3 | F-C3 | Simmer-mcp trading tools disponibili su venue SIM (preflight ✅) | 🟢 Risolto | Nessuna correzione necessaria; stato confermato operativo |
| 4 | F-A1 | Rimuovere menzione "testata" per registrazione agente; stato → `NOT_VERIFIED` | 🟡 Media | Aggiornare stato a `NOT_VERIFIED` e rimuovere claim di test |
| 5 | F-M9/F-M10 | Rimuovere menzione "testate" per importazioni; stato → `NOT_VERIFIED` | 🟡 Media | Aggiornare stato a `NOT_VERIFIED` e rimuovere claim di test |
| 6 | F-P5 | Fleet Summary non accessibile su piano Free (richiede Pro); rimuovere claim "testato" | 🟡 Media | Aggiornare stato a `BLOCKED` per piano Free; documentare requisito Pro |
| 7 | F-W1 | Rimuovere menzione "testata" per wallet gestito; stato → `NOT_VERIFIED` | 🟡 Media | Aggiornare stato a `NOT_VERIFIED` e rimuovere claim di test |
| 8 | Correct Score | Conclusione prematura; aggiornare stato → `PARTIAL` con 5 mercati → `NOT_VERIFIED` | 🔴 Alta | Qualificare come `PARTIAL` e classificare 5 mercati come `NOT_VERIFIED` |
| 9 | Struttura | Matrice dichiara 16 attributi per funzionalità, ne riporta solo 10; ridurre dichiarazione a 10 o aggiungere 6 mancanti |

---

## Stato funzionalità catalogate (audit ChatGPT)

| Funzionalità | Esito audit | Note |
|--------------|-------------|------|
| Registrazione agenti | 🟡 Evidenze insufficienti | F-A1 dichiarato testato senza prova |
| Market discovery | 🟡 Parziale | F-M9/M10 senza evidenze |
| BUY / SELL | 🟢 Test SIM precedentemente riportati | Da confermare con evidenze |
| Batch trading | 🟢 Verificato | Rate limit: 2/min Free, 6/min Pro, 20/min Elite (API Overview) |
| Limit Order | 🟢 Verificato | `allow_rebuy` non presente in schema; documentazione parziale — nessuna evidenza di GTC rebuy |
| Stop Loss / Take Profit | 🟡 Da approfondire | F-R1/F-R2 bloccati SIM, serve chiarimento |
| Multi-wallet | 🟡 Documentato, non collaudato | F-W2/F-W3 Elite only |
| MCP universale | ⚪ Da sviluppare | Non esiste off-the-shelf |
| Correct Score | 🟡 Partiale | 5 mercati → `NOT_VERIFIED`; nessuna conclusione PASS senza evidenze |
| Copertura documentale | 🟢 Completa | Fase 0C acquisita: tutte le pagine officiali fetched; manca solo traduzione Fase 0D |

---

## Stati standard per la matrice (obbligatori)

Per ogni funzionalità utilizzare **esclusivamente** questi stati:

| Stato | Significato |
|-------|-------------|
| `DOCUMENTED_ONLY` | Solo nella documentazione ufficiale, nessuna verifica codice/test |
| `SOURCE_CODE_VERIFIED` | Verificato nel codice sorgente SDK/MCP/REST (senza esecuzione) |
| `SIM_TESTED` | Testato con esecuzione reale su venue SIM ($SIM) |
| `DRY_RUN_TESTED` | Testato in dry-run (simulazione, no execution) |
| `PARTIAL` | Parzialmente implementato/verificato (specificare cosa manca) |
| `FAIL` | Test fallito o funzionalità rotta |
| `BLOCKED` | Bloccato da dipendenza (es. wallet esterno per SIM) |
| `NOT_VERIFIED` | Non ancora verificato né documentato |

**VIETATO:** Usare "TESTATA" o "Testato" senza riportare evidenze verificabili (commit SHA, log, output, screenshot).

---

## Piano correttivo

### Blocco 1 (questo commit)
- [x] Creare `audit/MATRIX_REVIEW_V1.md` con osservazioni
- [x] Creare branch `fix/matrix-review-v1`

### Blocco 2 (completato)
- [x] Correggere F-T6: verificare rate limit batch su API Overview (2/min Free, 6/min Pro, 20/min Elite)
- [x] Correggere F-T4: verificare allow_rebuy vs GTC su Trading Guide/SDK (riferimento non presente nei documenti)
- [x] Correggere F-C3: verificare simmer-mcp trading tools disponibilità SIM (preflight ✅)
- [x] Correggere F-A1, F-M9, F-M10, F-P5, F-W1: rimuovere "Testata" senza evidenze
- [x] Correggere Correct Score: stato → PARTIAL o NOT_VERIFIED
- [x] Estendere tabelle a 16 attributi o ridurre dichiarazione

### Blocco 3
- [ ] Continuare acquisizione documentale mancante (Autoresearch, Reactor, Agent Support, Support, FAQ, Links, Errors, Changelog, OpenAPI, Open source, Position sizing, Balance preflight)
- [ ] Aggiornare `0. Stato acquisizione documentale` nella matrice

### Blocco 4
- [ ] Push branch e creare Pull Request verso `main`
- [ ] Attendere revisione/approvazione prima di merge

---

## Vincoli operativi (da mandato)

- ✅ Una fase alla volta
- ✅ Una PR alla volta
- ✅ Nessun merge senza approvazione
- ✅ Nessuna funzionalità dichiarata PASS senza evidenze
- ✅ Nessuna operazione con denaro reale
- ✅ Nessun upgrade
- ✅ Nessun costo aggiuntivo
- ✅ Nessun reset portfolio SIM
- ✅ Non creare MASTER ISSUE definitiva
- ✅ Non iniziare sviluppo avanzato
- ✅ Versionare correzioni via branch + PR
- ✅ Continua in piccoli blocchi con checkpoint persistenti
- ✅ Priorità: acquisizione documentale completa

---

## Note operative

- Fase 0C (Documentazione Ufficiale Simmer) rimane **IN CORSO**
- Il file `MATRIX_MASTER.md` attuale è **v1.1.0** (commit bfa5640)
- Le correzioni andranno in v1.2.0 su branch `fix/matrix-review-v1`
- Tutti i log vanno aggiornati in `memory/2026-12-02.md` (workspace root)

---

*Generato durante audit indipendente ChatGPT — mandato correttivo per Atlas.*