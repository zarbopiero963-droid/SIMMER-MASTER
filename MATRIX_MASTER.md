# SIMMER MASTER · Matrice V3

## Configurabilità e stato per capacità

Il requisito trasversale della [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7603178837) si applica a tutte le 26 schede. Vedi la [politica operativa](docs/SIM_CONFIGURATION_POLICY.md): per ogni capacità distinguere scelta esplicita, parametri utente, entitlement del provider e stato di qualifica. Nessuna modalità implicita, LIVE OFF e nessuna promozione da fixture a prova autentica. [Mappa di configurabilità per famiglia e censimento dei file](docs/SIM_CONFIGURATION_MATRIX.md).

La [matrice completa](FULL_COVERAGE_MATRIX.csv) e il [registro canonico](CANONICAL_CAPABILITIES.csv) separano 367 righe di inventario, 137 gruppi semantici provvisori (116 candidati funzionali, 16 di supporto, 5 di piattaforma) e 178 record non funzionali (fonti, schemi e requisiti). Una riga di fonte, uno schema, un wrapper o un helper non aggiungono automaticamente una funzionalità al denominatore.

- [115 destinazioni ex PR13](FUTURE_CAPABILITY_ASSIGNMENTS.csv): tool o componente specifico, prerequisiti e prove delle tranche PR19–26. PR13 resta policy.
- [94 riesami LOCALE](LOCAL_CLASSIFICATION_REVIEW.csv): distinguono sorgenti native, rete terza, toolkit e semplici componenti documentali.
- [Piani](PLAN_REQUIREMENTS_MATRIX.csv) · [Estensioni MCP](MCP_EXTENSION_MATRIX.csv) · [Schede](roadmap/pr_specs/README.md) · [Contratti](contracts/mcp/README.md).

Ogni PR aggiorna le matrici e i contratti sullo stesso commit. Conservare separatamente: documenti verificati, destinazioni delle voci, funzionalità realmente esposte e funzioni certificate HARD. Un tool condizionato non è attivo. Un contratto proposto o una fixture non sono una risposta Simmer osservata.

## V3.1: owner e fasce operative

Aggiunta execution_class_v31 a ogni riga. I ruoli READ_ONLY, SIM_WRITE_AUTH_GATED, LOCAL_NO_EGRESS, REVIEW_NOT_EXECUTABLE e INTERNAL_NON_INVOKABLE non sono etichette sufficienti a registrare un tool. Owner allineati tra schede, matrice e contratti; contributi PR09/PR15 non sono doppia responsabilità.


## R33 · Qualifica dei percorsi DEMO

| Perimetro | Evidenza software | Condizione aperta |
| --- | --- | --- |
| PR-04, PR-19, PR-21 | Grant persistente per owner STDIO, con claim e revoca nel journal. REST diretto e SDK hanno perimetri distinti. | Permessi e comportamento osservati sul provider, client remoti e parità. |
| PR-09, PR-10 | BUY e SELL con JSON esatto, cashout e verifica dei movimenti con importi normalizzati. | Registro completo, semantica degli importi effettivi e P&L autentico. |
| PR-22, PR-23 | Test di riapertura, tentativi ambigui e journal locale. | Avvio e failover su VPS autorizzato, continuità H24 e portabilità per client di destinazione. |

Il [registro dei 24 gate](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) resta la fonte per gli esiti autentici. I test software R33 non promuovono nuovi gate.

P02, P06 e P07 — verifica offline con matrice dei flag, budget concorrenti e confronto STDIO di variazioni BUY coerenti e SELL discordanti. Nessun nuovo gate HARD REAL.
