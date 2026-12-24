# P1 — confronto fra due mercati di profili diversi

Seconda tranche P1 (#101, #181), dopo la copia di bozze della #169. Modulo: `simmer_master.market_comparison`.

`compare_markets(source, target)` confronta due record neutri `multiprovider.core.Market` forniti dal chiamante. È una funzione pura: nessuna rete, nessuna persistenza, nessuna modifica alle bozze o alla copia fra profili. P1 resta **RESIDUA**.

<<<<<<< HEAD
## Ingressi

- Due `Market` di profili distinti per provider e ambiente, fra gli otto ammessi dalla copia di bozze (`strategy_portability`).
- Ogni altro ingresso dà `ValueError`, anche una scadenza non rappresentabile in UTC, un tick con più di 64 cifre intere o decimali o una precisione oltre 64.

## Risultato

Per valuta, tick, precisione, scadenza, regole di risoluzione ed etichette degli esiti riporta i due valori in forma normalizzata (decimale esteso, UTC, etichette in ordine alfabetico) e uno stato:
=======
## Risultato

Per valuta, tick, precisione, scadenza, regole di risoluzione ed etichette degli esiti riporta i due valori e uno stato:
>>>>>>> origin/main

| Stato | Significato |
|---|---|
| `EQUAL` | I due record dichiarano lo stesso valore |
| `DIFFERENT` | I due record dichiarano valori diversi |
| `UNKNOWN` | Almeno uno dei due non lo dichiara |

- Tick e scadenza sono confrontati per valore esatto: `0.01` e `0.0100` coincidono, così come lo stesso istante in fusi diversi.
- Testi ed etichette sono confrontati alla lettera. L'ordine degli esiti non conta; le etichette ripetute sì.
<<<<<<< HEAD
- `present_not_compared` elenca ciò che il record contiene ma che non è confrontato: titolo e identificativi nativi degli esiti. Etichette uguali con identificativi scambiati risultano `EQUAL`.
=======
>>>>>>> origin/main
- `not_compared` elenca ciò che il record neutro non contiene: commissioni, liquidità, limiti d'ordine, account, regole, rischi.

## Limiti

- Tutti i campi uguali **non** provano che i mercati riguardino lo stesso evento o siano compatibili: `same_event` e `compatibility` valgono sempre `NOT_VERIFIED`.
- La provenienza dei record è responsabilità del chiamante (`CALLER_SUPPLIED`). Prove solo OFFLINE con dati sintetici.
- Restano da fare: collegamento al rapporto di anteprima della copia, osservazioni autentiche dei profili e composizione remota.
