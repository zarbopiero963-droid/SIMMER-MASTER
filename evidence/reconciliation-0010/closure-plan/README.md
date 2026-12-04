# SM-DEC-0010 · Asserzioni MCP, prime lacune e piano HARD_REAL

Perimetro di codice: `5f618579e6e2670e592dca27076f9e8cb75700db`. Tranche di audit e pianificazione, non sviluppo, collaudo con il provider o assegnazione di PR funzionali.

## Colmare l'incrocio dei contratti MCP

Tutti i 75 contratti canonici senza associazione apposita nel crosswalk #45
sono stati riesaminati: [47 annunciati in discovery](MCP_TEST_SUPPLEMENT.tsv)
e [28 non annunciati](MCP_TEST_NON_DISCOVERY.tsv). Per 32 casi l'asserzione
di invocazione locale cita il nome esatto, e per altri 18 il nome esatto è
coperto da un diniego di registry e verifica di non esposizione. La
differenza tra input respinto con `VALIDATION_ERROR`, diniego intenzionale
del gestore e produzione di un risultato con input valido è mantenuta
nelle colonne. Un altro test sullo stesso handler non costituisce coverage
completo per il contratto. Nessuno di questi test dimostra l'integrazione
autentica a Simmer.

## Registro lacune

Le [12 famiglie iniziali](PRIORITY_GAPS.tsv) nel
[registro](../../../MASTER_GAP_REGISTER.csv) sono tracciate per priorità,
dipendenze, correzione, verifica, criterio oggettivo e limitazioni.
Si aggiungono agli otto rilievi Atlas, non li sostituiscono.
Le voci non equivalgono a 12 PR e non sono una lista esaustiva. Nessun
assegnamento finché il riesame delle prove e delle lacune non sarà chiuso.

## 24 schede di collaudo autentico

I [24 casi](HARD_REAL_CASE_PLAN.tsv) esplicitano ambiente, autorizzazioni,
precursori di software e prova richiesta. Restano **24/24 NOT_RUN**.
Un test di sola lettura non concede azioni SIM; SIM richiede una distinta
approvazione. Installazione, esposizione e riavvio esterni richiedono
le autorizzazioni previste. HRM-19 (indipendenza dal client) e HRM-20
(almeno 24 ore consecutive) restano distinti e non possono essere
sostituiti da uptime locale o esperimenti R&D. Nessuna azione LIVE, spesa
o promozione.

```bash
python audit/reconciliation_closure_plan.py --out /tmp/0010-closure-plan
cmp evidence/reconciliation-0010/closure-plan/closure_plan_summary.json /tmp/0010-closure-plan/closure_plan_summary.json
```
