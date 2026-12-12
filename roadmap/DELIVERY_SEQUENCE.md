# SIMMER MASTER · Sequenza eseguibile delle future PR

**Artefatto di pianificazione, non implementazione o permesso di eseguire.** L'ordine definisce dipendenze, gate e prove per chi svilupperà dopo approvazione. I file delle singole PR e [MASTER_ROADMAP.md](../MASTER_ROADMAP.md) dettano il dettaglio; [CONTRACT_POLICY.md](../contracts/mcp/CONTRACT_POLICY.md) fissa la politica MCP. Base ufficiale GitHub; nessuna azione su FUTODDS o BETWATCH.

## Percorso minimo e consegne

| Fascia | PR e risultato atteso | Condizione di avanzamento |
|---|---|---|
| Contratto e prima lettura | PR01 policy/contratti → **PR02 REST read/identity, gateway MCP minimale read-only** → PR03 SDK parity | PR02 verifica autentica appena accessibile, non rinviata a PR15 o PR18; registrare accessi bloccati per singola capacità |
| Dati e SIM | PR04 catalogo/sport/storico/import → PR05 storage/recovery → PR06 preview, BUY/SELL/stake SIM → PR07 portfolio/cashout/settlement → PR08 Correct Score/dutching | La prima scrittura autentica è una prova SIM autorizzata per capacità, con ricevuta e riconciliazione; oltre questa autorizzazione nessun invio |
| Ordini e operatività | PR09 ordini/TIF/batch → PR10 rischio/SL-TP → PR11 alert/webhook/eventi/WS → PR12 multi-agent/multi-strategy | Fonte, contratto e piano verificati; feature mancanti non rimpiazzate in silenzio con simulazioni |
| Confini e consolidamento | PR13 policy futuro reale/wallet (sola documentazione); PR14 toolkit/backtest/replay; PR15 **elaborazione** del gateway MCP esistente; PR16 Streamable HTTP/client reali | PR15 aggiunge tool approvati, catalogo, conformità e versionamento senza duplicare il gateway PR02. PR16 con versioni, trasporti, scope, prove negative e no falsa compatibilità |
| Esercizio e audit | PR17 H24 Linux/Windows/Docker, rollback → PR18 benchmark, audit indipendente e prove di release | Prima release candidata non è prima prova autentica; verificare restore, affidabilità e drift upstream riproducibili |
| Futuro separato | PR19 profili wallet; PR20 link/import/custodia; PR21 approvazioni/firma; PR22 letture/rewards; PR23 settlement/redemption; PR24 combo; PR25 adapter venue; PR26 write gateway e release autorizzazioni | Nessuna parte reale è necessaria a PR02–18; disegno condizionato e tracciato, niente firme o denaro reale. Vedere [piano futuro](../FUTURE_IMPLEMENTATION_PLAN.md) |

### PR02: prima fetta end-to-end leggibile da MCP

1. Scegliere una capability di salute pubblica e una di identità/scope se autorizzata. Fissare SHA di baseline, endpoint, JSON schema/normalizzazione, piano, quota e versione MCP; registrare se endpoint/input/output sono incompleti.
2. Una sola code path futura per REST e MCP, con un adattatore limitato a operazioni consentite; il primo endpoint MCP locale usa stdio, nessuna esposizione di rete del gateway e nessuna mutazione. Il catalogo è prefissato e piccolo, non un proxy REST o SDK; eventuale autenticazione upstream è separata dal client MCP.
3. Provare autorizzazione al confine, timeout/429, assenza di credenziali, zero mutazioni o side effect e prova cliente in versione fissata. Se la prova non può usare il vero servizio, registrare PASS_FIXTURE separato da BLOCKED_AUTHORIZATION/NOT_RUN. Non dichiarare gateway esteso, compatibilità completa o autenticità da una prova catalogo/mock.
4. PR15 riusa questi stessi contratti e trasporto locale. Aggiunge registry di capacità visti dalle PR precedenti, validazione schema/output, revoca e matrice tool, non una seconda implementazione di bootstrap. PR16 aggiunge il remoto in un perimetro separato, non apre automaticamente endpoint.

## Procedura ripetibile per ogni PR futura

1. **Preflight:** rileggere MASTER ISSUE e baseline; controllare branch/HEAD, dipendenze e PR aperte; estrarre gli ID assegnati dalle matrici; elencare il diff autorizzato e le capacità espressamente non coinvolte. Congelare versioni, target, responsabile e rollback. Worktree isolato; operatività soltanto dopo approvazione iniziale V3 e secondo la governance.
2. **Contratti e prove:** mappare ogni fatto a fonte primaria/SDK/versione e schema; usare profili di test ripetibili con ora UTC, hash e comandi di verifica previsti. Calcolare disponibilità Free/Pro/Elite, limiti per chiave e capacità bloccate. Se sospetto side effect, default deny e nessuna prova autentica prima di isolamento.
3. **FAST:** check statici/schema, input ignoti, negativi d'accesso, audit/secret scan e zero scritture inattese. **HARD:** casi idempotenza, auth, quote, concorrenza, timeout/recovery, compatibilità e restore alla versione precedente. **Autentico:** read autorizzato da PR02; scritture SIM solo dove consentite e confermate, a partire dalla PR06 per gli ordini. Oggetti/config non finanziari eventualmente mutabili restano ad autorizzazione separata; niente piano/integrazione acquistati.
4. **Riconciliazione:** dare esito per capacità, modalità e client; separare fixture e autentico, indicare SHA, output redatto, timestamp, contatori e limitazioni. Dopo esito ambiguo sospendere le mutazioni e riconciliare prima di qualsiasi nuovo tentativo.
5. **Handoff:** PR draft con stato e dipendenze, PR ID e mapping test; risolvere feedback, richiedere revisione indipendente; dopo l’approvazione iniziale V3, i merge ordinari seguono i gate della governance, senza un nuovo consenso manuale. Le PR future non vengono create dal presente documento.

[Governance](GOVERNANCE.md) · [Handoff GitHub PR02](../tests/openclaw/GITHUB_HANDOFF_SPEC.md): READY_FOR_ATLAS, servizio H24, coda, evidenze e invalidazione su nuovo SHA.
