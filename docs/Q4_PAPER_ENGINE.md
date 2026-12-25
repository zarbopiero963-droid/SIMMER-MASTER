# Q4 — Motore delle strategie PAPER (passo 1 di 3)

`simmer_master.strategy_paper.PaperStrategyEngine` valuta le regole R1 su book
riconciliati ed esegue acquisti e vendite **simulati** nel ledger PAPER locale.
Non ha rete, credenziali, listener, tool MCP o invio di ordini.

Che cosa fa:

- le condizioni R1 (AND, OR, NOT, CROSS, FOR, ONCE) decidono ingresso e uscita;
- una decisione si esegue solo su un book **successivo** a quello osservato, al
  prezzo di quel book, e scade dopo `expires_after_s`;
- più strategie possono usare lo stesso esito: quantità, costo, P&L e
  commissioni sono separati, la liquidità visibile è condivisa e mai contata due
  volte. L'ordine di servizio ruota;
- limiti per strategia: `budget` (costo aperto più perdite), `max_quantity`
  (quote possedute), `max_positions` (ingressi aperti da quando era a zero;
  un'uscita parziale non ne libera, perché il costo è medio);
- la somma dei budget non può superare il contante del conto;
- stop loss, take profit e cashout parziale o totale, solo sulle quote proprie;
- ogni book è valutato una sola volta per strategia, anche con due istanze o dopo
  un riavvio; decisione, fill, contabilità ed evento sono una sola transazione;
- dopo un riavvio serve `arm()`. `halt()` è persistente, blocca anche il cashout e
  cancella le decisioni in attesa;
- se i conti delle strategie non tornano con il ledger, il motore si ferma.

Un lato del book mancante rende la regola UNKNOWN: non diventa mai zero.

`PaperRuntime` (R101) resta il componente a chiamate esplicite: ora rifiuta gli
ingressi e le uscite automatici se le condizioni configurate non sono vere o non
sono osservabili, e applica `stake_units`, `budget_units` e `max_positions`.
Continua ad ammettere un solo proprietario per token; per strategie
simultanee si usa questo motore.

## Che cosa manca

- Passo 2: programma avviabile, feed pubblici autentici, più provider, regolamento
  dei mercati risolti, istanza unica. Oggi `Snapshot` ha la forma dei book
  Polymarket e l'intervallo di prezzo 0–1.
- Passo 3: gestione MCP, report e notifiche con permessi revocabili.
- Collaudo autentico di 24 ore sulla VPS con i client AI scollegati.

I test sono offline e sintetici: **non** dimostrano il funzionamento H24.
