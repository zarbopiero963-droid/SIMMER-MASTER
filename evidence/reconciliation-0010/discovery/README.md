# SM-DEC-0010 · Tranche discovery locale

Codice esaminato: `5f618579e6e2670e592dca27076f9e8cb75700db`. Questa tranche non cambia sorgenti, test applicativi, contratti o baseline congelata.

Il client MCP Python 1.29.0 ha eseguito `initialize` e `tools/list` su sette profili STDIO e un profilo HTTP locale con grant di prova. Directory isolate per i profili, senza configurazione del conto, permessi, credenziali Simmer o chiamate ai tool. Il codice non accede ad Atlas, non espone servizi esterni e non può certificare l'esecuzione di una funzione o la compatibilità di client esterni.

| Profilo | Nomi annunciati |
| --- | ---: |
| STDIO predefinito | 4 |
| STDIO letture opt-in | 76 |
| STDIO con journal | 5 |
| STDIO ordini fixture + letture opt-in | 83 |
| STDIO score legacy | 7 |
| STDIO score maximin | 7 |
| STDIO stato worker offline | 5 |
| HTTP locale | 4 |

Unione: **86** nomi di cui **85/137 canonici** e **1/1 supplemento**, separato dai canonici. Ogni coppia di schemi annunciata è risultata identica a quella del pacchetto del profilo; non è una prova di parità con il canone o il provider. I 52 nomi canonici non annunciati sono classificati preliminarmente in [40 contratti nel perimetro di sicurezza](financial-denied-review.tsv) e [12 altri casi](not-advertised-other.tsv). Tre dei 40 hanno una corrispondenza con lettori pubblici Python opt-in, non con strumenti MCP installati: reward pubblici, catalogo combo, book HIP-4. Le protezioni non si allentano per aumentare il conteggio.

Il [verificatore](../../../audit/reconciliation_discovery.py) produce due CSV: il primo contiene nomi, profili e impronte degli schemi; il secondo collega **tutte le 505 chiavi** al nome MCP pianificato e, **separatamente**, ai test esplicitamente assegnati. Per una voce d'inventario osservare un nome comune non prova la copertura della funzione REST/SDK sottostante, né il suo percorso positivo o negativo. Il riesame implementativo per chiave resta distinto. Nessun test HARD_REAL_MCP è stato eseguito.

Per riprodurre da un checkout con dipendenze del progetto installate, senza credenziali:

```bash
PYTHONPATH=src python audit/reconciliation_discovery.py --out /tmp/0010-discovery
cp evidence/reconciliation-0010/discovery/generated.sha256 /tmp/0010-discovery/
(cd /tmp/0010-discovery && sha256sum --check generated.sha256)
```

Per Atlas V32, A1 (supplemento) e A2 (schema operativo) ricevono una prova aggiuntiva di discovery locale; A3 rimane aperta sulla semantica, A4 e A6 non ricevono prove autentiche. A8 non si chiude con il solo uso di directory private separate: restano da accertare isolamento e pulizia dopo arresto, dove applicabili. Per ogni lacuna futura serviranno test e criterio oggettivo oppure una limitazione esterna verificata; nessun conteggio di PR definitivo in questa tranche.
