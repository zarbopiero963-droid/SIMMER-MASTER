# SM-DEC-0010 · Vista operativa unificata delle 505 chiavi

Codice esaminato: `5f618579e6e2670e592dca27076f9e8cb75700db`. La vista non cambia la baseline o i registri semantici da cui provengono i dati. È una matrice di evidenze verificabili, non una valutazione definitiva di completezza.

- **367 inventario**: 88 REST, 63 metodi SimmerClient, 160 altri simboli SDK, 56 altre voci.
- **137 contratti canonici e 1 supplemento**: profilo locale osservato, simbolo del gestore o motivo per il quale non è annunciato.
- **91 legami espliciti con prove software parziali; 207 con un riferimento candidato da verificare a livello di asserzione; 207 senza collegamento risolto**. Un candidato non vale come un test, e l'assenza di un collegamento non prova che il test manchi.
- **0 prove autentiche registrate**. Tutti i campi di entitlement wallet e portabilità sono `NOT_ATTESTED`. Le condizioni Free/Pro/Elite, limiti, quote lato provider e costi sono metadati archiviati, non una verifica del piano o dell'esposizione. Le righe di contratto non ereditano automaticamente condizioni dalle voci d'inventario con lo stesso nome.

Per ogni chiave il CSV riporta fonte, osservazione di implementazione, integrazione, prova esplicita, candidati, prossimo criterio e certificazione. L'inventario non eredita la discovery per omonimia; i percorsi bloccati, il lavoro svolto solo con fixture e gli helper interni rimangono distinguibili.

## Riproduzione

Usare le dipendenze fissate del progetto e la sorgente SDK fissata, scaricata dal percorso indicato nel workflow. Il sorgente SDK viene analizzato, non eseguito. Nessuna chiamata Simmer.

```bash
out=/tmp/0010-master-view
PYTHONPATH=src python audit/reconciliation_discovery.py --out "$out"
python audit/reconciliation_rest.py --out "$out"
python audit/reconciliation_mcp_handlers.py --out "$out"
python audit/reconciliation_sdk_sources.py --sdist /path/to/simmer_sdk-0.27.3.tar.gz --out "$out"
python audit/reconciliation_sdk_families.py --sdist /path/to/simmer_sdk-0.27.3.tar.gz --out "$out"
python audit/test_assertion_review.py --out "$out"
python audit/reconciliation_master_view.py --out "$out"
cp evidence/reconciliation-0010/master-view/generated.sha256 "$out/"
(cd "$out" && sha256sum --check generated.sha256)
```

La CI salva `MASTER_OPERATIONAL_RECONCILIATION.csv` per ispezione; restano permanenti in Git il verificatore, tutte le sorgenti, il riepilogo e l'impronta. Non dedurre il numero delle PR residue da questa struttura: restano la valutazione fine per chiave, la deduplicazione delle lacune e il piano finale dei test.
