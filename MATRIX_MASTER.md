# SIMMER MASTER · Matrice V1 verificabile

La matrice di riferimento è [MCP_EXTENSION_MATRIX.csv](MCP_EXTENSION_MATRIX.csv). Ogni riga è identificata senza ambiguità da superficie e operazione; per i concetti trasversali si usano ID di capacità indipendenti. La [matrice piani](PLAN_REQUIREMENTS_MATRIX.csv) separa l'entitlement dalla capacità documentata. I [riscontri di parità](EVIDENCE_PARITY.md) decidono conflitti e modalità. La matrice Atlas resta consultabile nella [base fissata](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/36eb9e487d5d57803a9992f663820072ce5fc231/MATRIX_MASTER.md).

| Vista | Identificatore | Dove leggere il contratto |
|---|---|---|
| REST | metodo + path | [JSON inventario](API_INVENTORY.json), puntatori per input e output, componenti riutilizzabili, originale OpenAPI già archiviato. |
| SDK Python 0.27.3 | file : classe.metodo o funzione | Firme, posizioni, link alle release e route letterali; un match diretto non equivale a parità integrale. |
| Simmer MCP 3.5.13 | nome puntuale del tool | 19 fissi + 5 da skill del pacchetto. Il registro statico non equivale a tool list dell'account. |
| Webhook/WS | capacità, evento, provenienza | Webhook nativo esplicito, feed interno proposto, nessuna prova di un WebSocket pubblico nativo. |
| Capacità componibili | codice semantico | Mapping roadmap, modalità, dipendenze e criteri di prova. |

La vista CSV registra fonte, descrizione, REST, SDK, MCP, WS, webhook, parametri, schema risposta, piani, costi, quote, autorizzazioni, SIM/dry-run/live, estensione, dipendenze, prove e stato. Le strutture locali/future non sono azioni già abilitate e lo status «documentato» non è un PASS. Le route sorgente prive di contratto e le risposte prive di schema non sono completate per analogia. Le future PR non potranno esporre trading reale, pagamenti, firma o ordini fuori dallo scope approvato.

Per dettaglio dei numeri e divergenze: [DOCUMENTATION_AUDIT.md](DOCUMENTATION_AUDIT.md).
