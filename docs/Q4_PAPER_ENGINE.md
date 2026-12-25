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
- limiti per strategia: `budget` (costo aperto più perdite; i profitti non lo
  aumentano e restano contante libero del conto), `max_quantity`
  (quote possedute), `max_positions` (ingressi aperti da quando era a zero;
  un'uscita parziale non ne libera, perché il costo è medio);
- la somma dei budget non può superare il contante del conto;
- stop loss, take profit e cashout parziale o totale, solo sulle quote proprie. La
  soglia si calcola sul ricavo di un'uscita completa, tolte commissioni e
  liquidità già consumata;
- ogni book è valutato una sola volta per strategia, anche con due istanze o dopo
  un riavvio; decisione, fill, contabilità ed evento sono una sola transazione;
- dopo un riavvio serve `arm()`, e anche dopo un `halt()` dato da un'altra istanza.
  `halt()` è persistente, blocca anche il cashout e cancella le decisioni in attesa;
- ogni valutazione controlla che i totali tornino con il ledger. Apertura, report,
  cashout e nuova strategia ricostruiscono i conti di ogni strategia dalle
  ricevute. Se non tornano, l'operazione è rifiutata.

Comportamenti da conoscere:

- **se i BID non coprono tutta la posizione, stop loss e take profit non
  vendono nulla**: l'esito è `EXIT_DEPTH_INSUFFICIENT` e si riprova sul book
  successivo;
- una regola `ONCE` si consuma quando decide, anche se poi l'azione scade, è
  negata o non trova liquidità. Per un'uscita che deve insistere usare una
  condizione senza `ONCE`, oppure stop loss e take profit;
- una decisione scade sia secondo l'orario del book sia secondo l'orologio.

Un lato del book mancante rende la regola UNKNOWN: non diventa mai zero.

`PaperRuntime` (R101) resta il componente a chiamate esplicite: ora rifiuta gli
ingressi e le uscite automatici se le condizioni configurate non sono vere o non
sono osservabili, e applica `stake_units`, `budget_units` e `max_positions`.
Continua ad ammettere un solo proprietario per token; per strategie
simultanee si usa questo motore.

## Che cosa manca

- I nomi di mercato ammessi sono `[a-z0-9_-]`, al massimo 64 caratteri: gli
  identificativi reali di Polymarket (77–78 cifre) **non sono ancora
  registrabili**. Il collegamento nome–token arriva con i feed, nel passo 2.
- Passo 2: programma avviabile, feed pubblici autentici, più provider, regolamento
  dei mercati risolti, istanza unica. Oggi `Snapshot` ha la forma dei book
  Polymarket e l'intervallo di prezzo 0–1.
- Passo 3: gestione MCP, report e notifiche con permessi revocabili.
- Collaudo autentico di 24 ore sulla VPS con i client AI scollegati.

I test sono offline e sintetici: **non** dimostrano il funzionamento H24.
