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
| 1 | F-T6 | Batch trading classificato Pro, ma rate limit indica 2 req/min per Free | 🔴 Alta | Verificare fonte ufficiale, correggere piano |
| 2 | F-T4 | `allow_rebuy` associato a ordini GTC senza dimostrazione | 🔴 Alta | Verificare SDK/docs, correggere o rimuovere |
| 3 | F-C3 | Trading MCP indicato "non disponibile SIM" — contrasto con test precedenti | 🟡 Media | Verificare simmer-mcp docs, correggere stato |
| 4 | F-A1 | Registrazione agente "testata" senza evidenza nuovo agente | 🟡 Media | Rimuovere "Testata" o fornire evidenza |
| 5 | F-M9/F-M10 | Importazioni "testate" senza evidenze | 🟡 Media | Rimuovere "Testata" o fornire evidenza |
| 6 | F-P5 | Fleet Summary "testato" ma piano Free non ha accesso | 🟡 Media | Verificare piano Pro, correggere stato |
| 7 | F-W1 | Managed wallet "testato" senza autorizzazione test wallet | 🟡 Media | Rimuovere "Testata" o specificare evidenza |
| 8 | Correct Score | Conclusione prematura da 5 mercati classificati erroneamente | 🔴 Alta | Qualificare come "PARTIAL" o "NOT_VERIFIED" |
| 9 | Struttura | Matrice dichiara 16 attributi per funzionalità, ne riporta solo 10 | 🔴 Alta | Estendere tabelle o ridurre dichiarazione |

---

## Stato funzionalità catalogate (audit ChatGPT)

| Funzionalità | Esito audit | Note |
|--------------|-------------|------|
| Registrazione agenti | 🟡 Evidenze insufficienti | F-A1 dichiarato testato senza prova |
| Market discovery | 🟡 Parziale | F-M9/M10 senza evidenze |
| BUY / SELL | 🟢 Test SIM precedentemente riportati | Da confermare con evidenze |
| Batch trading | 🔴 Classificazione incoerente | F-T6 contraddizione Free/Pro |
| Limit Order | 🔴 Interpretazione da correggere | F-T4 allow_rebuy ≠ GTC |
| Stop Loss / Take Profit | 🟡 Da approfondire | F-R1/F-R2 bloccati SIM, serve chiarimento |
| Multi-wallet | 🟡 Documentato, non collaudato | F-W2/F-W3 Elite only |
| MCP universale | ⚪ Da sviluppare | Non esiste off-the-shelf |
| Correct Score | 🔴 Conclusione prematura | 5 mercati ≠ assenza funzionalità |
| Copertura documentale | 🟡 Incompleta | Mancano Autoresearch, Reactor, etc. |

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

### Blocco 2 (prossimo)
- [ ] Correggere F-T6: verificare rate limit batch su API Overview
- [ ] Correggere F-T4: verificare allow_rebuy vs GTC su Trading Guide/SDK
- [ ] Correggere F-C3: verificare simmer-mcp trading tools disponibilità SIM
- [ ] Correggere F-A1, F-M9, F-M10, F-P5, F-W1: rimuovere "Testata" senza evidenze
- [ ] Correggere Correct Score: stato → PARTIAL o NOT_VERIFIED
- [ ] Estendere tabelle a 16 attributi o ridurre dichiarazione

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