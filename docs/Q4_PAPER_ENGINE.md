# Q4 — Motore delle strategie PAPER (passo 1 di 3)

`simmer_master.strategy_paper.PaperStrategyEngine` valuta le regole R1 su book
riconciliati ed esegue acquisti e vendite **simulati** nel ledger PAPER locale.
Non ha rete, credenziali, listener, tool MCP o invio di ordini.

Che cosa fa:

- le condizioni R1 (AND, OR, NOT, CROSS, CHANGED, EXISTS, FOR, ONCE, confronti e formule: vedi sotto) decidono ingresso e uscita;
- una decisione si esegue solo su un book **successivo** a quello osservato, al
  prezzo di quel book, e scade dopo `expires_after_s`;
- più strategie possono usare lo stesso esito: quantità, costo, P&L e
  commissioni sono separati, la liquidità visibile è condivisa e mai contata due
  volte. L'ordine di servizio ruota;
- limiti per strategia: `budget` (costo aperto più perdite; i profitti non lo
  aumentano e restano contante libero del conto), `max_quantity`
  (quote possedute), `max_positions` (ingressi aperti da quando era a zero;
  un'uscita parziale non ne libera, perché il costo è medio);
- la somma dei budget non può superare il contante del conto; anche i profitti
  delle strategie attive restano riservati;
- `max_price` (facoltativo, 0–1): prezzo massimo per quota di ogni acquisto, della
  regola o della copertura, commissioni escluse. La regola controlla il prezzo quando
  decide, ma si compra sul book successivo: solo questo limite vale lì. Si compra la
  parte disponibile entro il limite. La regola non riprova il resto; la copertura sì,
  a ogni book, finché serve. Senza `max_price`
  l'acquisto accetta qualunque prezzo; `report` lo mostra come `null`. Le vendite non
  hanno un limite;
- `max_slippage` (facoltativo): di quanto può salire il prezzo fra la decisione e l'acquisto, come
  parte del miglior prezzo visto alla decisione. Con 0.02 e prezzo 0,50 si compra fino a 0,51: se il
  book successivo parte più in alto l'acquisto è perso (`SLIPPAGE`), altrimenti si compra la parte entro il limite. Vale
  insieme a `max_price`, il più basso dei due. Se alla decisione non c'era un prezzo di acquisto:
  `SLIPPAGE_UNKNOWN`. Le vendite e le coperture non hanno questo limite;
- `max_fee` (facoltativo, 0–1): commissioni massime di ogni acquisto della regola, come parte del costo delle quote
  senza commissioni. Con 0.02 e quote per 10 si pagano al massimo 0,20 di commissioni. Oltre il limite non si compra nulla (`MAX_FEE`) e la
  decisione è persa. Il calcolo usa la commissione dichiarata per il conto (`fee_rate`), non un dato letto dal
  provider: con `fee_rate` 0 il limite non scatta mai. Vendite, protezioni e coperture non hanno questo limite;
- `min_price` (facoltativo, 0–1): nessun acquisto della regola se il miglior prezzo è più basso
  (`MIN_PRICE`), anche quando quel livello è già stato consumato da un'altra strategia. In quote decimali (1/prezzo), `max_price` fissa la quota **minima** e
  `min_price` quella **massima**;
- `stake` (facoltativo): spesa massima di ogni ingresso, commissioni comprese. Si compra il
  massimo numero di quote intere che sta nella spesa, sui livelli reali del book al momento
  dell'acquisto; `quantity` della regola resta il tetto e `max_quantity` si confronta con le
  quote che il book concede davvero. Se la spesa non basta per una quota: `STAKE_TOO_SMALL`. `stake_share` (0–1) è la stessa cosa in percentuale del `budget` meno le
  perdite nette realizzate dalla strategia: gli utili non aumentano la base, e il
  risultato della copertura non conta. In un gruppo la base è `market_budget`. Uno solo dei due;
- `max_daily_loss` (facoltativo): quando la perdita netta **realizzata** dalla mezzanotte UTC
  raggiunge la soglia, nessun nuovo ingresso della regola fino alla mezzanotte UTC successiva
  (`DAILY_LOSS`). Conta la strategia con la sua copertura, o tutto il gruppo; un utile dello
  stesso giorno compensa. Le perdite non realizzate non contano. Protezioni, vendite e
  coperture continuano. È ricalcolata dalle ricevute, quindi resta dopo un riavvio.
  Limite: la giornata comincia dal primo evento datato dopo la mezzanotte, perciò un orologio
  saltato avanti oltre la mezzanotte e poi corretto può spostarne l'inizio;
- `daily_target` (facoltativo): quando l'utile netto **realizzato** dalla mezzanotte UTC raggiunge
  la soglia, nessun nuovo ingresso della regola fino alla mezzanotte successiva
  (`DAILY_TARGET`). Si conta come `max_daily_loss`, quindi è un saldo: se una posizione ancora
  aperta chiude poi in perdita e il totale scende sotto la soglia, gli ingressi riprendono;
- `max_weekly_loss`, `max_monthly_loss` (facoltativi): come `max_daily_loss`, dal lunedì (`WEEKLY_LOSS`) o dal primo del mese
  (`MONTHLY_LOSS`), a mezzanotte UTC;
- `max_drawdown` (facoltativo): quando il risultato netto realizzato, coperture comprese, è sceso di questo importo dal suo massimo
  dopo l'ultimo avvio, nessun nuovo ingresso della regola (`DRAWDOWN`) finché un operatore non avvia di nuovo la strategia o il
  gruppo. Il massimo parte da zero a ogni avvio; le perdite non realizzate non contano;
- `max_entries_minute`, `max_entries_day` (facoltativi): quanti acquisti della regola in 60 secondi (`ENTRIES_MINUTE`) e dalla
  mezzanotte UTC (`ENTRIES_DAY`), della strategia o di tutto il gruppo. Un acquisto non eseguito non conta, una copertura nemmeno;
- `max_losses` (facoltativo): dopo questo numero di posizioni chiuse in perdita una di seguito
  all'altra, nessun nuovo ingresso della regola (`LOSSES_IN_A_ROW`) finché un operatore non avvia
  di nuovo la strategia (`stop` o `suspend`, poi `start`). Non riprende da sola, nemmeno a
  mezzanotte o dopo un riavvio del programma. Conta il risultato netto di ogni posizione da
  quando si apre a quando è tutta venduta o il mercato si conclude; una posizione chiusa senza
  perdita azzera il conto, ma non toglie il blocco già scattato. In un gruppo la serie è una sola per tutti i mercati, in ordine di
  chiusura, e la azzera solo `start_group`. Le coperture non contano;
- `max_wins` (facoltativo): lo stesso per le posizioni chiuse in **utile** una di seguito all'altra (`WINS_IN_A_ROW`). Una posizione
  chiusa in pari o in perdita azzera il conto. I due conti sono separati e possono valere insieme;
- `max_hold_minutes` (facoltativo): vende tutto quando la posizione è aperta da almeno questi
  minuti (`MAX_HOLD`), contati dal primo acquisto; gli acquisti successivi non li fanno
  ripartire. È una protezione come lo stop loss: vale anche con la strategia sospesa, agisce al
  primo book nuovo dopo la scadenza, non allo scoccare del minuto, e serve un
  book che assorba tutta la quantità e dopo la vendita la regola può comprare di nuovo;
- `cooldown_minutes` (facoltativo): dopo che una vendita ha chiuso la posizione, nessun nuovo
  ingresso della regola per questi minuti (`COOLDOWN`). Vale per ogni strategia, quindi per ogni mercato di un
  gruppo separatamente, anche dopo un riavvio; un nuovo `start` non lo azzera. Durante la pausa la regola non si
  consuma, come fuori fascia oraria, e non si consuma una vendita finché non ci sono quote; un acquisto già deciso prima della chiusura invece è perso.
  Lo stesso vale per una vendita già decisa se un cashout vende tutto prima del book successivo: la sua `ONCE` è consumata;
- sul book in cui una **protezione** (ogni uscita qui sotto, anche parziale, e la durata massima) vende, la regola non
  decide un acquisto e non lo consuma; dopo un'uscita parziale una regola di **vendita** invece può decidere sullo stesso book (`ONCE` compresa) e vende dal successivo. **Senza `cooldown_minutes`, quindi, un acquisto `ONCE` non ancora usato può ricomprare già dai book
  successivi, se la sua condizione è ancora vera**, come farebbe una regola senza `ONCE`. Una pausa lo rimanda soltanto: quando finisce, se la condizione è ancora vera, compra;
- **senza quote un ramo di vendita non decide e non si consuma**, ma ferma lo stesso i rami sotto di esso ogni volta che toccherebbe a
  lui: anche se è `ONCE`, con un `else` che vende quando la condizione è falsa, o se manca il dato che gli serve. Finché dura, un
  acquisto elencato sotto non scatta e l'esito è `NOTHING_TO_SELL` (`NO_ACTION` se manca il dato). La vendita resta disponibile per
  la posizione successiva, e dopo di essa un acquisto sotto può scattare ancora. Dal 29/12/2026 il backtest fa lo stesso e segna
  la riga con `nothing_to_sell`. **Il backtest resta diverso da PAPER**, fra l'altro, in questi casi:
  se la vendita chiede più quote di quelle possedute, PAPER vende quelle che ha e il backtest non vende (`insufficient_position`);
  se il book non basta per tutto l'acquisto, PAPER compra la parte disponibile e il backtest niente (`no_liquidity`);
  sul book che arriva all'istante esatto della scadenza PAPER non esegue e il backtest sì. Inoltre il backtest non applica
  protezioni, limiti di spesa, fasce orarie, periodi, fasi e coperture;
- `entry_hours` (facoltativo): la regola compra solo nella fascia indicata, per esempio
  `{"from": "18:00", "to": "23:30", "zone": "Europe/Rome", "days": [6, 7]}`. Fuori fascia:
  `OUTSIDE_HOURS`, come durante un incidente: l'acquisto non si consuma, una vendita senza quote nemmeno, e i rami di vendita sotto
  di esso sono valutati lo stesso. Se senza quote una vendita vera precede l'acquisto, l'esito è `NOTHING_TO_SELL` anche fuori fascia,
  durante un incidente o in pausa. Le osservazioni continuano, quindi un attraversamento
  (`CROSS_ABOVE`, `CROSS_BELOW`) avvenuto fuori fascia non fa comprare al rientro, mentre
  il tempo di un `FOR` matura anche fuori fascia: se la condizione è già durata abbastanza, si compra subito. Un acquisto
  **già deciso** in fascia ma non ancora eseguito alla chiusura è perso, e con lui la sua `ONCE`. `from` è compreso, `to`
  no; `to` può essere `24:00`. Con `to` prima di `from` la fascia passa la mezzanotte e appartiene
  al giorno in cui si apre. `days`: 1 lunedì – 7 domenica; assente, tutti. L'ora legale segue il
  fuso indicato: l'ora ripetuta a ottobre vale due volte, quella saltata a marzo non esiste. È
  l'ora dell'orologio della macchina, non il minuto di gioco. Se il fuso non è più noto alla
  macchina nessun ingresso (`ENTRY_HOURS_UNKNOWN`). Serve il database dei fusi del sistema (su
  Debian e Ubuntu il pacchetto `tzdata`): senza, ogni fascia è rifiutata con `ENGINE_HOURS`, anche in `UTC`. Vendite, protezioni e coperture continuano;
- `entry_dates` (facoltativo): la regola compra solo in questi periodi, fino a venti, in ordine e senza sovrapporsi, per esempio
  `[{"from": "2027-01-15T18:00:00+01:00", "until": "2027-02-01T00:00:00+01:00"}, {"from": "2027-03-01T00:00:00+01:00"}]`. L'ultimo può
  non avere fine. Lo spazio fra due periodi è una pausa programmata: gli ingressi riprendono da soli, senza un nuovo `start`. Fuori:
  `OUTSIDE_DATES`, con le stesse regole di `entry_hours`. `from` è compreso, `until` no. Ogni data porta il proprio scarto da UTC;
  una forma diversa è `ENGINE_DATES`. Alla fine dell'ultimo periodo la strategia **non si ferma e non vende**: protezioni, vendite e
  coperture continuano;
- `phase` (facoltativo): `PRE_MATCH` compra solo prima dell'inizio pubblicato, `LIVE` solo dopo; all'istante esatto dell'inizio non compra
  nessuna delle due. Assente, sempre. Si usa
  `minutes_to_start`, quindi vale per ogni sport con un orario pubblicato. Fase sbagliata: `OTHER_PHASE`; orario sconosciuto:
  `PHASE_UNKNOWN`, nessun ingresso. **`LIVE` non prova che si giochi**: con un ritardo la partita non è cominciata, e dopo la fine resta
  `LIVE` finché il mercato accetta ordini. Per il gioco effettivo serve una condizione su `game_minute`, solo calcio;
- `max_cycles` (facoltativo): quante posizioni si possono aprire e richiudere su uno stesso mercato dall'ultimo avvio della strategia,
  o del gruppo (`CYCLES`). Altri acquisti nella stessa posizione non contano: per quelli c'è `max_positions`;
- `min_stake` (facoltativo): un acquisto che costerebbe meno, commissioni comprese, non si fa (`MIN_STAKE`) e la decisione è persa. Serve
  quando il book, un limite di prezzo o le quote intere lasciano troppo poco. Non può superare `stake` o il budget, né la puntata più piccola
  a cui può scendere una progressione (`ENGINE_LIMITS`). Una strategia salvata prima di questo controllo resta com'è: può fermarsi lì, e
  va corretta con `edit`;
- `delay_ms` (facoltativo): tempo minimo fra la decisione di una regola e il suo ordine, come con un provider lento. Fino ad allora l'esito
  è `DELAYED`; poi vale il primo book utile. Deve essere più corto di `expires_after_s` di ogni regola. Non ritarda protezioni e coperture;
- `attempts` (facoltativo, 1–100): su quanti book si prova lo stesso ordine se il **book** non lo consente (`BUY_UNFILLED`,
  `SELL_UNFILLED`, `SLIPPAGE`, `INCOMPLETE`), entro la scadenza. Un rifiuto per budget o limiti non si riprova, e di un acquisto riuscito in
  parte non si insegue il resto. `retry_ms`: tempo minimo fra due tentativi. Assente, un tentativo solo;
- `fill_all` (facoltativo, `true`): l'acquisto si fa per intero o non si fa (`INCOMPLETE`). Assente, si prende ciò che il book offre;
- `whole_shares` (facoltativo, `true`): le regole comprano e vendono solo quote intere, anche se il book offre parti di quota.
  I prezzi sono sempre quelli del book, quindi già sul passo del provider;

  Con `delay_ms` o `attempts` una strategia ha **un solo ordine in attesa**: finché aspetta non decide altri acquisti, e la regola non è
  consumata. Una vendita decisa intanto prende il posto di un acquisto in attesa. Una protezione che vende lo annulla. Budget e limiti si
  controllano quando l'ordine viene eseguito, in un'unica transazione: due ordini in attesa non possono superarli insieme;
- `reinvest` (facoltativo, 0–1): parte dell'utile netto realizzato che si aggiunge al budget. Con budget 10, utile 2 e 0.5 si possono
  impegnare 11. Vale per la strategia, per il gruppo e per ogni suo mercato, ciascuno sul proprio utile; le perdite si tolgono sempre per
  intero. Alza anche `stake_share`. I budget condivisi (`share_budget`) e i limiti del conto non crescono;
- `stake_progression` (facoltativo, con `stake`): moltiplica `stake` per `factor` a ogni posizione chiusa in perdita (`after` `LOSS`) o in
  utile (`WIN`) una di seguito all'altra, al massimo `max_steps` volte (1–20). Il risultato opposto riporta a `stake`, un pareggio non
  cambia nulla, un nuovo avvio ricomincia da capo. Con `factor` sopra 1 il tetto `max_stake` è **obbligatorio**; sotto 1 riduce la spesa, e
  il tetto non si indica. In un gruppo la serie è una sola. Per esempio `{"after": "LOSS", "factor": "0.5", "max_steps": 2}` dimezza dopo
  ogni perdita. **Aumentare dopo le perdite non migliora le probabilità e consuma il budget in fretta**: budget e limiti restano validi;
- `stake_formula` (facoltativo, con `stake`): la spesa si calcola dai dati, con la stessa forma delle espressioni delle regole, sul book
  dell'acquisto; `stake` è il tetto. Dato mancante: `STAKE_UNKNOWN`; risultato troppo basso o negativo: `STAKE_TOO_SMALL`. Non insieme a
  `stake_progression`;
- **limiti dell'intero conto** (`limit_account`), sopra quelli di ogni strategia, anche mentre il programma lavora:
  `max_open_cost` (costo massimo di tutte le posizioni aperte, `ACCOUNT_OPEN_COST`), `min_cash` (contante che nessun acquisto tocca,
  `ACCOUNT_MIN_CASH`), `max_open_positions` (strategie con quote nello stesso momento, coperture escluse, `ACCOUNT_POSITIONS`),
  `max_daily_loss`, `max_weekly_loss`, `max_monthly_loss`, `max_entries_minute`, `max_entries_day` (come sopra, per tutte le strategie
  insieme, con `ACCOUNT_` davanti all'esito). Ogni comando sostituisce **tutti** i limiti: quello non indicato è tolto. `report` li
  mostra in `limits`. I primi due valgono anche per le coperture, che quindi possono non partire; gli altri solo per gli ingressi
  delle regole e per gli acquisti di un dutching. Nessuno vende o ferma una vendita. Valgono per un conto: due conti hanno limiti separati;
- **`refuse_opposite`**, sempre in `limit_account` (solo `true`; per toglierlo lo si omette): una regola o un dutching non compra mentre un'altra
  strategia ha quote dell'esito opposto dello **stesso** mercato del provider (`OPPOSITE_HELD`). Due mercati diversi della stessa
  partita non sono riconosciuti come opposti. Le coperture non contano, né come acquisto né come posizione. Se un mercato non è
  associato al provider non si può dire: `OPPOSITE_UNKNOWN`, e non compra;
- **budget condiviso** (`share_budget`): un budget in più, sopra quelli propri, per almeno due fra strategie singole e gruppi, con le
  loro coperture, anche mentre lavorano. Un acquisto che lo supera è annullato (`SHARED_BUDGET`); nessuno vende. Le perdite già
  realizzate, anche prima di condividerlo e anche di chi poi è stato rimosso, lo riducono; i guadagni non lo aumentano. Conta il **netto** di tutti insieme: il guadagno di uno
  compensa la perdita di un altro. Lo stesso nome lo sostituisce, e chi è stato rimosso ci resta con le sue perdite; `unshare_budget` lo toglie e le dimentica, `report` li mostra in `shared_budgets`. Vale dentro un conto;
- **più esiti insieme (dutching)**: `create_dutch` crea un gruppo fermo, senza regole, che compra una volta sola più mercati registrati.
  `shares` dice quante quote di ciascuno formano un insieme (tutte 1: stesso risultato chiunque vinca; numeri diversi: importi diversi per
  esito). Quando un insieme costa al massimo `max_total`, commissioni comprese, compra tanti insiemi interi quanti ne permette `stake`
  se ciascuno costasse `max_total`: così ciò che manca si può sempre completare entro `stake`. Si decide sul miglior prezzo di tutti i
  mercati, ciascuno con un book ancora valido; ogni mercato compra sul **proprio book successivo**, mai a un prezzo che porterebbe l'insieme
  sopra `max_total`. **Non è un acquisto unico:** un insieme può restare incompleto. Dopo `complete_within_s` parte l'avviso critico
  `DUTCH_INCOMPLETE` e, come scelto in `if_incomplete`, ciò che c'è si tiene (`KEEP`) o si vende (`SELL`). La scadenza si controlla al primo
  book di una sua gamba attiva: senza book, o con il gruppo sospeso, l'avviso arriva dopo. Se un mercato finisce prima, arriva subito.
  Se finisce quando nulla è ancora deciso, il gruppo si ferma (`STOPPED`), perché non potrebbe più partire. Con un mercato fermo, finito o
  con un incidente non si compra nessuno degli altri. `start_group`, `suspend_group`, `stop_group` e `remove_group` valgono come per ogni gruppo;
  `close_dutch` vende tutto; `rebalance_dutch` cambia le quote a insiemi fermi, vendendo il di più e comprando ciò che manca.
  È rifiutata subito se i soldi o i limiti del conto non bastano a comprare tutto il resto, o ciò che resta è già costato quanto `max_total` permette
  (`ENGINE_LIMITS`), se una gamba che serve o da vendere non è attiva (`ENGINE_TRANSITION`), se un mercato con quote è finito
  (`ENGINE_MARKET_SETTLED`) o se una gamba ha un cashout in attesa (`ENGINE_DUTCH`). Una quota 0 non richiede prezzi.
  Prezzi troppo alti, o un incidente che non si chiude in tempo, possono invece lasciarla incompleta: con `SELL` si vende allora tutto.
  **Limiti del conto:** ogni gamba conta come un acquisto in `max_entries_minute` e `max_entries_day`, anche se compra in più parti; un nuovo
  `rebalance_dutch` che compra conta di nuovo. Un insieme parte solo se c'è posto per tutte le sue gambe: con
  `max_entries_minute` più basso del loro numero non partirà mai (`DUTCH_ENTRIES_MINUTE`, con un avviso). Tutti i limiti del conto valgono a
  ogni acquisto, **anche a insieme già cominciato**: se intanto un limite è stato raggiunto, il resto non si compra e alla scadenza decide
  `if_incomplete`. Le vendite non sono mai fermate. Un dutching conta come già spesi i soldi promessi agli
  altri che stanno comprando; le regole ordinarie no, e possono lasciarlo incompleto; lo stesso vale per i
  posti fra acquisti e posizioni. Il book può vendere frazioni di quota: con `KEEP`
  ne può restare una. **Il programma
  non sa se i mercati coprono ogni risultato possibile**: se non vince nessuno, tutto il costo è perso. Dopo la chiusura serve un nuovo avvio;
- **copertura dopo un guadagno** (`create_hedge` con `gain` al posto di `loss`): con `ratio` 1 compra tante quote dell'esito opposto quante
  ne ha la strategia, e il risultato non dipende più da chi vince (green-up; con `loss`, red-up), finché la strategia non vende
  una parte: la copertura non si riduce con lei. Il guadagno è quello di un'uscita vera;
- **risultato per scenario** (`scenarios`): costo di ciò che è aperto e netto se vince ciascun esito, o nessuno. Solo i mercati di uno stesso
  dutching sono sommati fra loro; gli altri restano separati, perché nulla dice come sono legati. Non considera gli annullamenti,
  né i risultati già realizzati: una gamba finita non compare più, e le altre restano come se potessero vincere. Con `strategy` uguale a una
  sola gamba mostra solo il costo di quella;
- **arresto di emergenza di tutti i conti**: il comando `halt-all --config …`, o `halt_all` da MCP per i conti che quel client può
  fermare. Un conto che non risponde non impedisce di fermare gli altri: sta in `failed` (`LEDGER_MISSING` se il suo ledger non c'è o è vuoto; non viene creato), `all` è falso e il comando esce con 1. Da
  MCP `all` è falso anche se il programma ha altri conti che il client non può fermare. Ogni conto si rilascia da solo con `release`;
- **risultati realizzati** (`results`, sola lettura), del conto oppure di una `strategy` o di un `group`. Il gruppo comprende le sue
  coperture; la singola strategia **no**, mentre `max_daily_loss` della stessa strategia le conta: i due numeri possono differire. Anche in
  un periodo (`from_ms` compreso, `to_ms` escluso) e ripetuti `by` strategia, gruppo, mercato, campionato, giorno o mese UTC. Una posizione va dal
  primo acquisto a quando non resta nulla, e conta quando si chiude; il denaro di una vendita parziale conta nel suo giorno in
  `realized_net` e nella curva. Definizioni:
  - `roi`: netto realizzato diviso il capitale, cioè il contante iniziale del conto oppure il budget **attuale** della strategia o del gruppo;
  - `yield`: netto delle posizioni chiuse diviso il loro costo, commissioni comprese;
  - `win_rate`: vinte su vinte più perse. In pari e mercati annullati (`void`) non contano; un annullato non interrompe una serie. Se prima dell'annullamento una parte era stata venduta, il suo netto è in
    `closed_net` e `realized_net` ma non in `won_net` e `lost_net`;
  - `profit_factor`: somma dei guadagni diviso somma delle perdite; senza perdite è `null`;
  - `max_drawdown`: la discesa più grande del netto realizzato dal suo massimo, a partire da zero all'inizio del periodo. Le perdite di
    posizioni aperte non ci sono: stanno in `report`;
  - `entry_slippage`: quanto gli acquisti della regola sono costati più (o meno, se negativo) del miglior prezzo al momento della
    decisione, senza commissioni. Vale per gli acquisti dalla versione che lo registra: `entries_with_slippage` dice quanti sono.

  Ciò che non si può dire è `null`, mai zero. Gli importi sono arrotondati a sei decimali solo qui. Oltre 500 righe o 1000 giorni
  `rows_found` e `curve_days` dicono quanti sono in tutto; per giorno e mese restano i più recenti. Sport e campionato non sono
  registrati con le operazioni, quindi non ci sono;
- `positions` (sola lettura): le stesse posizioni chiuse una per una, a pagine, con `csv` anche come testo CSV (intestazione solo nella prima);
- `duplicate` crea una strategia ferma con le impostazioni di un'altra, sullo stesso mercato o
  su un altro già registrato; `duplicate_group` copia le impostazioni di un gruppo. Quote,
  risultati, copertura, mercati e ricerca automatica non si copiano, e il budget va di nuovo
  coperto dal contante libero. Si può copiare anche una strategia rimossa. Una strategia di un gruppo copiata diventa autonoma;
- **gruppi** (`create_group`): una sola configurazione per più mercati. La regola non
  indica il mercato; `add_group_market` ne aggiunge uno già registrato, con una
  strategia propria (quote, costo, P&L, protezioni e book separati). `budget` è il
  tetto unico di costo aperto più perdita netta di tutti i mercati, comprese coperture e
  strategie rimosse: gli utili di un mercato compensano le perdite di un altro, ma
  alzano il tetto solo con `reinvest`. `market_budget` è lo stesso tetto per ciascun mercato del provider,
  coperture ed esito opposto compresi; due esiti di una partita che il provider
  pubblica come mercati separati contano separati. `max_markets`: quanti mercati non
  ancora conclusi può avere; qui i due esiti dello stesso mercato contano due. `max_quantity`, `max_positions` e protezioni valgono
  per mercato. Oltre il tetto l'acquisto è annullato: `GROUP_BUDGET` o
  `MARKET_BUDGET`. `league_budget`, facoltativo, è lo stesso tetto per tutti i mercati di un campionato (`LEAGUE_BUDGET`): sta fra
  `market_budget` e `budget`. Il campionato è quello con cui la ricerca automatica ha trovato il mercato, con il codice del provider, e
  resta scritto nel conto; un mercato trovato in due campionati conta in entrambi. **Un mercato senza campionato noto**, per esempio
  aggiunto a mano, con questo limite non si compra (`LEAGUE_UNKNOWN`). Le coperture contano nel tetto. Su Kalshi un codice è una serie,
  che spesso è un campionato *e* un tipo di mercato: più serie dello stesso campionato non si riuniscono da sole. Per queste, e per un
  tetto per sport, si usa un budget comune a più gruppi (`share_budget`). `results` con `by: league` ripete i numeri per campionato.
  Una copertura ha impostazioni proprie: non eredita `max_price`, e
  `edit_group` non la cambia;
- `start_group`, `suspend_group`, `stop_group`, `remove_group` e `edit_group` valgono
  per tutti i mercati o per nessuno, e non vendono mai. Un mercato aggiunto resta fermo
  fino a un avvio esplicito, anche se il gruppo è attivo. I mercati già conclusi non si
  riavviano e non bloccano gli altri. Un gruppo fermo non si può sospendere. Sospendere
  un gruppo attivo lascia al lavoro le coperture, che possono quindi ancora comprare, e
  non riattiva ciò che era fermato da solo. La risposta e `report` elencano in
  `unprotected` i mercati con quote fermi, o la cui copertura è ferma o sospesa. Incidenti
  aperti e blocco generale non vi compaiono: `report` li mostra in `incident` e `halted`,
  e `status` del servizio ha un proprio `unprotected`, che elenca chi è scoperto per un incidente;
- `select_markets`: un gruppo attivo aggiunge da solo i mercati futuri che rispettano i
  filtri, finché ha posti liberi (`max_markets`). Con `start: true` li avvia: è il
  consenso esplicito dell'operatore; con `false` restano fermi. Una partita già avuta,
  anche rimossa o sull'altro esito, non torna. Gruppo fermo o sospeso, account bloccato o filtri cambiati
  durante la lettura: non aggiunge nulla. `selection: null` termina la ricerca e lascia
  i mercati presenti. Ogni aggiunta è un avviso `MARKET_SELECTED`, una
  ricerca rifiutata è un avviso `SELECTION_REFUSED`;
- stop loss, take profit e cashout parziale o totale, solo sulle quote proprie. La
  soglia si calcola sul ricavo di un'uscita completa, tolte commissioni e
  liquidità già consumata;
- `trailing_stop`: vende tutto quando il ricavo netto per quota scende della frazione
  indicata sotto il massimo raggiunto da quando la posizione è aperta;
- `stop_loss_amount` e `take_profit_amount`: le stesse uscite di `stop_loss` e `take_profit` (e gli stessi esiti), ma in
  importo invece che in frazione del costo, commissioni comprese. Con entrambe le forme vale la prima raggiunta. Uno
  `stop_loss_amount` pari o superiore al budget (nei gruppi: a quello di un mercato) non potrebbe scattare: `ENGINE_LIMITS`, anche se la posizione già aperta è costata di più perché il budget è stato abbassato.
  Con `reinvest` è accettato, perché gli utili possono alzare il budget;
- `break_even_from`: dopo che la posizione ha guadagnato almeno questa frazione del costo, anche una volta sola, vende tutto
  quando il ricavo non supera più il costo (`BREAK_EVEN`). Fra un book e l'altro il prezzo può saltare: **si può vendere sotto il costo**;
- `trailing_profit` e `trailing_profit_from`, sempre insieme: un `trailing_stop` che comincia solo dopo il guadagno indicato
  (`TRAILING_PROFIT`). Con 0.1 e 0.2 su quote pagate 0,50: niente finché il ricavo non arriva a 0,60, poi vende se scende del 10%
  sotto il massimo. Se la distanza è così grande che si venderebbe in perdita per costruzione, `ENGINE_LIMITS`;
- `partial_exits`: da uno a cinque passi, per esempio `[{"gain": "0.2", "share": "0.5"}, {"gain": "0.4", "share": "0.5"}]`. A ogni
  guadagno raggiunto vende quella parte delle quote possedute **in quel momento**, arrotondata per difetto a quote intere
  (`PARTIAL_PROFIT`). Ogni passo una volta per posizione, anche dopo un riavvio; un passo per book, dal più basso. Meno di una quota:
  `PARTIAL_TOO_SMALL`, non vende e non ferma i passi successivi. I guadagni sono crescenti e sotto `take_profit`, altrimenti
  `ENGINE_PARTS`. Se i passi cambiano a posizione aperta, contano solo quelli sopra il guadagno più alto già venduto;
- **ordine sullo stesso book**: stop loss, trailing stop, pareggio, trailing sul guadagno, take profit, durata massima, uscita parziale.
  Una sola per book. Per pareggio e trailing sul guadagno la posizione deve aver raggiunto davvero il guadagno indicato, sul costo
  di quel momento. Un nuovo acquisto più basso non crea un guadagno. Uno più caro abbassa quello già raggiunto a quanto il ricavo
  massimo per quota vale sul nuovo costo: pareggio e trailing possono spegnersi finché la posizione non guadagna di nuovo, quindi chi
  compra più volte tenga anche uno stop loss. Su un conto aggiornato da una versione precedente il guadagno si conta
  dall'aggiornamento. Si contano i book letti con la posizione aperta e almeno una protezione o una
  copertura attiva: un guadagno di quando non ce n'erano, a strategia ferma o su un book che non copriva la posizione, non vale;
- `suspend`: niente regole né ingressi, ma tutte le uscite di protezione
  restano attive. `stop` spegne anche le protezioni. Nessuno dei due vende;
- `edit` sostituisce tutte le impostazioni di una strategia ferma; esito, quote e
  conti restano. Tutte le regole tornano accese e ripartono da zero;
- `switch_rule` spegne o riaccende una sola regola, indicata dal suo `id`, anche a strategia attiva;
  `switch_group_rule` fa lo stesso per tutti i mercati di un gruppo e per quelli aggiunti dopo. Una regola spenta è saltata
  anche quando il suo dato manca, quindi non blocca quelle sotto; ordine e memoria delle altre restano.
  La sua decisione in attesa è annullata. Continua a osservare i prezzi: riaccesa, un `FOR` può essere già maturo
  e un `CROSS` avvenuto nel frattempo è perso. I dati della partita, se li usano solo regole spente, non sono più
  chiesti al provider. Le regole spente sono in `report`, `settings.off`. **Spegnere una regola di
  vendita lascia la posizione senza quell'uscita.** Copertura: `ENGINE_HEDGE`; regola inesistente: `ENGINE_RULE`;
- `order_rules` cambia l'ordine delle regole, anche a strategia attiva; `order_group_rules` fa lo stesso per tutti i mercati di
  un gruppo e per quelli aggiunti dopo. `rules` elenca **tutti** gli `id`, spente comprese, una volta sola, altrimenti `ENGINE_RULE`.
  L'ordine è la priorità: su ogni book agisce la prima regola che può. Ognuna tiene la propria memoria (`ONCE`, `FOR`,
  `CROSS`) e una decisione già presa resta. Il nuovo ordine vale dal primo book successivo;
- `create_hedge`: una strategia separata, con budget e conti propri, che compra
  l'esito opposto dello stesso mercato quando la principale ha perso `loss`, fino a
  `ratio` volte le sue quote. Vende tutto quando la principale è a zero;
- ogni book è valutato una sola volta per strategia, anche con due istanze o dopo
  un riavvio; decisione, fill, contabilità ed evento sono una sola transazione;
- dopo un riavvio serve `arm()`, e anche dopo un `halt()` dato da un'altra istanza.
  `halt()` è persistente, blocca anche il cashout e cancella le decisioni in attesa, anche di un dutching che non ha ancora comprato nulla: dopo
  il rilascio decide di nuovo. Uno già cominciato riprende e si completa, se è ancora in tempo;
- ogni valutazione controlla che i totali tornino con il ledger. Apertura, report,
  cashout e nuova strategia ricostruiscono i conti di ogni strategia dalle
  ricevute. Se non tornano, l'operazione è rifiutata.

Comportamenti da conoscere:

- la copertura è un nuovo ingresso: un incidente, il suo budget o la sua sospensione la
  bloccano. Sospendere la principale o il gruppo non la blocca. Se è ferma (`stop`) non vende da sola quando la principale chiude.
  YES e NO usano la stessa liquidità reale, qui contata due volte. Se chiudi la
  copertura con `cashout` mentre è attiva, al book successivo ricompra: fermala prima.
  Se i BID non bastano per uscire dalla principale, la perdita non è misurabile e la
  copertura non parte;
- **se i BID non coprono tutta la posizione, nessuna protezione vende
  nulla, nemmeno un'uscita parziale**: l'esito è `EXIT_DEPTH_INSUFFICIENT` e si riprova sul book
  successivo;
- una regola `ONCE` si consuma quando decide, anche se poi l'azione scade, è
  negata o non trova liquidità. Per un'uscita che deve insistere usare una
  condizione senza `ONCE`, oppure stop loss e take profit;
- una regola che non scambia nulla (`BUY_UNFILLED`, `SELL_UNFILLED`) non lascia ricevute; l'esito
  si vede nell'ultima valutazione di `report`;
- un mercato annullato restituisce il costo medio dell'account, ripartito fra le strategie in
  proporzione al loro costo. Se avevano comprato a prezzi diversi e una ha già venduto una parte,
  il loro risultato può scostarsi da zero, tanto più quanto i prezzi pagati erano diversi. Il
  totale dell'account resta corretto;
- una decisione scade sia secondo l'orario del book sia secondo l'orologio.

Un lato del book mancante rende la regola UNKNOWN: non diventa mai zero.

## Confronti, formule, presenza e cambiamento

- **Confronto fra un campo e un valore**: `{"op": "GTE", "field": "ask_micros", "value": "400000"}`. Oltre a quelli già noti c'è
  `NOT_BETWEEN`, vero fuori dall'intervallo; gli estremi sono dentro.
- **Confronto fra due espressioni** con `EQ`, `NEQ`, `LT`, `LTE`, `GT`, `GTE`: `left` e `right` sono un campo `{"field": "…"}`, un numero
  `{"value": "…"}` o un'operazione `{"op": "SUB", "terms": […]}`. Operazioni: `ADD`, `MUL`, `MIN`, `MAX` (da 2 a 32 termini), `SUB` e `DIV`
  (2), `ABS` (1). Per esempio «lo scarto supera un decimo del prezzo»:

      {"op": "GT", "left": {"field": "spread_micros"},
       "right": {"op": "DIV", "terms": [{"field": "ask_micros"}, {"value": 10}]}}

  **Le unità non sono controllate**: sommare o confrontare dati diversi è accettato e dà un numero senza senso. `ask_micros`, per
  esempio, è un milione di volte `ask_probability`. Il calcolo è esatto, senza arrotondamenti. Se manca un dato, o si divide per zero, la condizione è sconosciuta. Serve almeno un campo.
  Il limite di 128 elementi e 12 livelli per regola conta anche i termini. `CROSS` e `BETWEEN` accettano solo un campo.
- **`EXISTS`**: `{"op": "EXISTS", "field": "goals_total"}` è vero se il dato c'è ed è ancora valido, altrimenti falso, mai sconosciuto. Serve a
  scrivere un'alternativa per quando il dato manca.
- **`CHANGED`**: `{"op": "CHANGED", "field": "goals_total", "max_gap_s": 300}` è vero sul primo book che vede un valore diverso dal
  precedente, falso sui successivi. Accetta anche i campi della partita. È sconosciuto alla prima osservazione e se dall'ultima sono
  passati più di `max_gap_s` secondi (massimo 3600). Il cambiamento si vede una volta: se quel book non porta a un acquisto, è perso.
  Due valori diversi con lo stesso istante di osservazione si contraddicono: la condizione è sconosciuta e vale ancora il primo, finché non
  arriva un'osservazione più recente. Una più vecchia è ignorata. I secondi si contano fra gli istanti dei dati: su Kalshi, che avanzano
  col minuto di gioco o col punteggio, usare almeno 240.
- L'elenco dei campi, con unità, significato, provenienza ed età massima, è in `sm_paper_fields`. **`bid_probability` e `ask_probability`
  sono il prezzo stesso, 0–1: la probabilità implicita del mercato, non la stima di un modello.**
- Un dato nuovo si aggiunge con una riga in `DATA` (`strategy_paper.py`) e una lettura che lo fornisce, senza toccare il motore. Le
  statistiche delle partite non ci sono: servono una fonte e una decisione.
- Le espressioni valgono anche nel backtest, sui soli campi registrati (`bid_micros`, `ask_micros`, `spread_micros`, `bid_qty`, `ask_qty`).
Un book con timestamp non rappresentabile dall’orologio locale è rifiutato
da `step` con `NO_QUALIFIED_BOOK`. I percorsi di uscita locale rifiutano
anch’essi tali input prima di qualsiasi modifica dipendente dal book. Le
scadenze indipendenti dal book restano basate su un orologio valido.
Un errore di valutazione locale già respinto con rollback registra
`EVALUATION_DENIED` negli avvisi persistenti, una volta per identificativo e
timestamp del book, senza testo dell'eccezione né ricevuta. È una diagnosi
storica, non una conferma di protezione operativa o di consegna esterna.

`PaperRuntime` (R101) resta il componente a chiamate esplicite: ora rifiuta gli
ingressi e le uscite automatici se le condizioni configurate non sono vere o non
sono osservabili, e applica `stake_units`, `budget_units` e `max_positions`.
Continua ad ammettere un solo proprietario per token; per strategie
simultanee si usa questo motore.

## Che cosa manca

- Passo 2, ora presente: [programma H24](Q4_PAPER_SERVICE.md).
- Passo 3, ora presente: [gestione MCP](Q4_PAPER_MANAGEMENT.md), incidenti, notifiche.
- Collaudo autentico di 24 ore sulla VPS con i client AI scollegati.

I test sono offline e sintetici: **non** dimostrano il funzionamento H24.
