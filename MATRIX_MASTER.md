# SIMMER MASTER · Matrice V2 e destinazione integrale

Il registro [FULL_COVERAGE_MATRIX.csv](FULL_COVERAGE_MATRIX.csv) assegna **367/367 voci della baseline** a una PR e a una destinazione esplicita, anche se condizionata. Include anche **92 righe fonte, 82 schemi OpenAPI e 4 requisiti V2**: 545 righe totali, non 545 funzionalità indipendenti. Le righe di schema puntano alle operazioni e alle PR consumatrici. Il [catalogo originale](API_INVENTORY.json), i digest e [la riconciliazione V1](DOCUMENTATION_AUDIT.md) rimangono verificabili senza modifiche.

| Vista | Contenuto |
|---|---|
| [Copertura completa](FULL_COVERAGE_MATRIX.csv) | Fonte, superficie provider, tool candidato, PR proprietaria, piani, costi e quote, contratto, prove, modalità ed eventuali gate. |
| [Estensioni MCP](MCP_EXTENSION_MATRIX.csv) | Contratti e destinazioni della baseline: nativo, composto, interno, condizionale o futuro. |
| [Piani](PLAN_REQUIREMENTS_MATRIX.csv) | Limiti documentati e requisiti; separa l’eventuale blocco account/piano dal contratto provider e dall’autorizzazione. |
| [Roadmap](MASTER_ROADMAP.md) · [Test](TEST_MASTER_PLAN.md) | Gate progressivi, perimetri e prove da produrre. |

I nomi `sm_*` sono proposte, non tool registrati. REST, SDK e MCP possono concorrere alla stessa capacità: preferire un tool canonico e non esporre firme interne, primitive crittografiche, runner o altri helper grezzi. Una riga di fonte/schema è un riferimento, non un endpoint. Una capacità condizionata resta in roadmap con prerequisiti; un ramo target LIVE non conferisce accesso né autorizzazione. Nessun risultato HARD autentico è dichiarato in V2.

Le 57 risposte 200 senza schema vincolante restano candidate a evidenze autentiche nelle PR proprietarie. Una risposta osservata va versionata con modalità e permessi; non modifica retroattivamente il documento OpenAPI ufficiale. Le quattro metriche di avanzamento della roadmap si misurano separatamente.
