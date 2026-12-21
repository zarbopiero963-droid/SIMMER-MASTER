# C111-OWNSIM: matching PAPER locale

Nessuna connessione, credenziale, ordine esterno o certificazione SIM/DEMO.
Un portafoglio PAPER è un account locale distinto. L'intento, le riserve,
i riempimenti, la profondità già consumata e le ricevute usano le stesse
transazioni del ledger PAPER. Le nuove tabelle sono additive; l'ispezione
legacy resta di sola lettura. Non far scrivere la stessa base a versioni
precedenti del software, che non possiedono il modello delle riserve.

- MARKET è immediato rispetto al primo snapshot idoneo e cancella il
  residuo; LIMIT mantiene il residuo in riserva finché eseguito o
  annullato. Entrambi hanno un limite esplicito anti-slippage. Il BUY
  riserva quantità × (limite + tasso fee/4), limite superiore conservativa
  alla fee unitaria; la riserva non è una spesa. SELL riserva quote libere.
- Il matching usa il lato opposto e profondità visibile, con latenza
  minima configurata e snapshot riconciliato e fresco. Sullo stesso book,
  non consuma due volte lo stesso livello; sugli snapshot più nuovi non
  suppone nuova liquidità al medesimo prezzo e conserva il consumo
  precedente finché il livello sopravvive. Non stima la posizione in coda
  né liquidità nascosta; uno snapshot è osservazione, non esecuzione reale.
- Cashout inoltra a SELL e può riguardare tutte o parte delle quote libere.
  RESOLVED richiede risultato esplicito e payout in [0,1]; VOID rimborsa
  il costo attribuito (fee d'acquisto incluse nel costo) come scelta di
  simulazione; AMBIGUOUS non accredita nulla e blocca nuovi match fino a un risultato esplicito. Nessun risultato è dedotto
  da ultimo prezzo o chiusura. Settlement cancella gli intenti aperti del
  token atomicamente; replays identici non riaccreditano e conflitti sono negati.
- Identità strategia, scheduler/trigger SL/TP, prova H24, adattatori e
  certificazioni autentiche sono perimetri distinti; nessun tool mutativo
  viene aggiunto al server MCP d'ispezione.

## Migrazione e ispezione

- Prima di attivare il ciclo ordini, arrestare i writer e conservare un
  backup verificato del DB v1 con gli strumenti SQLite; non copiare un file
  aperto. Il primo uso del ciclo promuove automaticamente, nella stessa
  transazione SQLite, il marker da PAP1 a PAP2. La lettura corrente
  accetta entrambi; il codice v1 nega PAP2. Il lock di scrittura copre
  anche la transizione: un writer v1 già in una transazione conclude o
  annulla prima della migrazione, poi ogni sua nuova transazione nega PAP2.
  Non modificare il marker a mano. Per rollback ripristinare il backup
  verificato in un portafoglio separato, chiuso; conservare il PAP2 per
  ispezione e riconciliazione. Una copia v1 non include le mutazioni PAP2.
- I dati del chiamante sono ricostruzioni storiche fidate: l'osservazione
  accettata non può arretrare rispetto all'ultima ricevuta di mercato nel
  portafoglio, e il tempo fonte non può arretrare sul medesimo token.
  Dopo una riduzione del livello, il debito di consumo rimane cumulativo
  mentre il livello esiste. L'assenza in uno snapshot riconciliato
  autorizza un nuovo livello alla sua ricomparsa: è una convenzione
  conservativa intra-livello, non una prova di rimpiazzo reale.
- Replay identico di submit restituisce lo stato persistito anche dopo
  blocco/settlement; input diverso con lo stesso ID è negato. Un advance
  identico non genera ricevute nuove; rilegge lo stato. Le ricevute restano
  consultabili per sequenza. La catena ricostruisce movimenti monetari,
  fill e settlement terminali, non un audit storico di submit/cancel,
  riserve, profondità o evidenze ambigue precedenti. Queste ultime sono
  uno stato corrente, non una catena storica.
