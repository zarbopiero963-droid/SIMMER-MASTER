# Q4 — Gestione MCP e collaudo H24 (passo 3 di 3)

`simmer-master-paper-strategies-mcp` permette a un client AI di leggere e gestire le
strategie del [programma PAPER](Q4_PAPER_SERVICE.md). Scrive solo nel ledger locale:
nessuna rete, credenziale, firma, ordine o listener. **Non valuta strategie e non
esegue fill**: quello lo fa il programma, che lavora anche senza questo server.

```
simmer-master-paper-strategies-mcp --config C --grants G --client NOME
```

È un server STDIO: va avviato con l'utente del servizio, sulla stessa macchina. Un
client remoto ha bisogno di un ponte privato autenticato, che non fa parte di questo
passo.

## Permessi

`G` è un file privato (0600, stesso utente; esempio `ops/paper/grants.example.json`),
riletto **a ogni chiamata**: togliere una riga revoca subito. Ogni riga vale per un
client, un conto e fino a `expires_s`. File assente, non privato o errato: tutto negato.

| Permesso | Strumenti `sm_paper_…` |
| --- | --- |
| `read` | `digest`, `digest_seen`, `status`, `leagues`, `report`, `scenarios`, `results`, `positions`, `events`, `notifications`, `accounts`, `fields`, `overview`, `export_settings`, `settings_history`, `incidents`, `markets`, `tapes`, `backtest` |
| `strategies` | `add_market`, `create`, `edit`, `import_settings`, `duplicate`, `duplicate_group`, `apply_group`, `create_hedge`, `create_dutch`, `create_group`, `edit_group`, `add_group_market`, `remove`, `remove_group` |
| `run` | `start`, `suspend`, `stop`, `select_markets`, `start_group`, `suspend_group`, `stop_group`, `switch_rule`, `switch_group_rule`, `order_rules`, `order_group_rules`, `rebalance_dutch`, `close_dutch`, `limit_account`, `share_budget`, `unshare_budget`, `choose_notices`, `cashout` |
| `halt` | `halt`, `halt_all` |
| `release` | `release` |

`--client` identifica il processo avviato dall'operatore, non prova chi parla: ogni
client deve avere il proprio processo. Ogni richiesta che modifica qualcosa è
registrata prima di essere eseguita (`CLIENT_REQUEST`), anche se poi è rifiutata. Fa
eccezione `digest_seen`, che sposta soltanto il segno di quel client. `halt_all` è registrata dopo, perché nulla ritardi l'arresto: se la registrazione non riesce
il conto è fermo lo stesso e la risposta non lo dice.
Il server non chiede conferme: chi deve decidere da sé quando attivare una strategia
non conceda `run`.

`report` mostra per ogni strategia impostazioni, quote, costo, P&L, ultimo book visto
ed esito dell'ultima valutazione: è il controllo delle condizioni sui mercati reali.
`accounts` elenca i conti che il client può leggere. `notifications` dà lo storico degli avvisi con livello, filtri e cursore:
vedi [avvisi](Q4_PAPER_SERVICE.md#storico-livelli-e-scelta-degli-avvisi). `events` dà tutti i fatti; con `notices: true` solo gli avvisi. Per riprendere da un
numero (`after`) si indica anche `history`, data da `digest` e `notifications`: dopo un ripristino la richiesta è rifiutata (`ENGINE_HISTORY`) e si riparte dall'inizio. In `events` con il solo `after` non c'è questa protezione. In `positions` `after` è
solo la pagina di una stessa lettura, da non conservare.

## Report al rientro

`digest` riassume ciò che è successo mentre il client era via: acquisti e vendite, variazione
di P&L e commissioni per strategia, guasti, arresti anomali (`unclean_stops`, ognuno una
volta sola, anche se la ripresa è stata automatica). In più dice sempre che cosa non va
adesso: incidenti aperti, blocco generale (`halted`), programma fermo (`program`) e, in
`unprotected`, le quote le cui protezioni non possono agire, con il motivo: `INCIDENT`,
`STOPPED` (strategia ferma), `HEDGE_NOT_RUNNING` (copertura ferma o sospesa) o
`HEDGE_INCIDENT` (incidente sull'esito della copertura, che non può comprare; compare anche
se la copertura è già completa). Con il blocco o il
programma fermo nessuna protezione agisce, anche se la strategia non è elencata. Una
strategia attiva a cui non è stata data alcuna protezione non è un guasto e non compare.

- Il server chiede al client di chiamarlo all'inizio della conversazione, nelle istruzioni
  inviate alla connessione. **È una richiesta al modello, non una garanzia**: il server non può
  scrivere in una chat da solo. Senza client gli avvisi restano nello storico locale.
- `digest_seen` conferma il riepilogo con il suo `through` e la sua `history`. Una conferma arrivata dopo un ripristino da copia è
  rifiutata (`ENGINE_HISTORY`): gli stessi numeri sono ormai di fatti che nessuno ha visto, quindi si chiede di nuovo `digest`.
  Il successivo parte da `through`, e ciò che
  è già stato detto non torna. Senza conferma si ripete. Il server non verifica
  che il client abbia letto o mostrato ciò che conferma; i fatti restano comunque in `events`. Un fatto
  avvenuto fra lettura e conferma finisce nel successivo.
- Ogni client ha il proprio segno, salvato nel ledger, che resta dopo un riavvio. L'operatore
  locale usa le stesse azioni con `request` e ha un segno separato.
- Il primo riepilogo parte dall'inizio del conto (`first`). I singoli fatti si leggono con
  `events`, `after` e la `history` del riepilogo.

## Collaudo autentico: criteri fissati prima

Stato: **NOT_RUN**. Si esegue sulla VPS, con ChatGPT, Claude e server MCP scollegati.

**Prova breve** (circa un'ora): almeno un mercato attivo per provider pubblico
disponibile (Polymarket e Kalshi); entrambi i feed `UP`; almeno un book accettato per
esito; connessioni solo verso gli host pubblici dei due
provider e, per l'elenco dei campionati, di SX Bet (`api.sx.bet`, sola lettura senza chiave)
(`ss -tnp` a campione). Criterio aggiornato con la #288 (le letture sono della #287), prima di ogni esecuzione.

**Collaudo**: almeno 24 ore consecutive, almeno due strategie simultanee sullo stesso
esito e una copertura. Le strategie le definisce e le attiva il proprietario.

| Prova | Superata se |
| --- | --- |
| Durata | 24 ore tra `SERVICE_STARTED` e l'ultima lettura, contando solo le interruzioni provocate |
| Rete interrotta 10 minuti | incidente aperto, nessun ingresso durante il guasto, ripresa senza interventi entro 10 minuti dal ritorno della rete |
| `SIGKILL` con una posizione aperta | dati e conti integri, `after_crash: true` all'avvio successivo, nessuna lettura o modifica in stato di incertezza; dopo `recover --confirm` il programma riparte, nessun ingresso prima di tre book validi, nessuna ricevuta doppia |
| Riavvio della VPS | come sopra; se il proprietario ha scelto `--recover-after-crash`, senza interventi: allora l'avviso è `SERVICE_RECOVERED` con `automatic: true`, e `digest` conta un `unclean_stops` |
| Seconda istanza | codice 4, la prima continua |
| `halt` e `release` | nessun fill fra i due |
| Contabilità | apertura e `report` senza errori; somma delle strategie uguale al ledger; nessuna ricevuta doppia |
| Protezioni | ogni stop loss, take profit o trailing stop scattato corrisponde al book della sua ricevuta (`events`: `book_ms`, `quantity`, `gross`, `fee`) |
| Copertura dei feed | almeno il 95% dei minuti senza incidenti aperti, tolti i guasti provocati e quelli documentati del provider |
| Risorse | memoria a fine prova non oltre 1,5 volte quella dopo la prima ora e almeno 1,5 GiB di RAM disponibile per tutto il collaudo; arresto protettivo sotto soglia, non PASS H24 |

Il requisito originario di recupero automatico dopo un guasto recuperabile e di
funzionamento con quattro provider non è eliminato: il blocco conservativo in
caso di arresto incerto è una protezione, non un PASS di recupero automatico.
La [ripresa](Q4_PAPER_SERVICE.md#ripresa-dopo-un-arresto-anomalo) è provata solo offline:
la prova sulla VPS e il recapito esterno degli avvisi rimangono residui; non attivare il collaudo H24 finché i prerequisiti non siano verificati.

Se un criterio non è osservabile (per esempio nessuna protezione scattata), il
risultato è `NOT_OBSERVED`, non superato. Un guasto del provider si riporta, non si
nasconde.
