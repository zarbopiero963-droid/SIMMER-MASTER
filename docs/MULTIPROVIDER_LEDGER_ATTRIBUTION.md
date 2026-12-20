# Attribuzione contabile multiprovider (05 MP-LEDGER-ATTR)

Riferimenti: #113 M14, #102 e #110. Il componente è locale e non collega
trasporti, strategie operative, account o credenziali. Il journal provider
esistente rimane invariato.

- Gli intenti sono distinti per chiave contabile e ID, anche con parametri
  identici; una ripetizione dell'ID non costituisce permesso di invio.
- Le quote sono distinte per portafoglio, valuta, strategia e posizione;
  l'esito e il mercato effettivi non possono cambiare sotto lo stesso ID.
  Le quantità sono unità intere nella granularità già normalizzata dal
  chiamante; nessuna conversione o arrotondamento implicito.
- Un adattatore futuro deve associare la ricevuta a identità e intento esatti
  prima di consegnarla al ledger; il componente non deduce questa relazione
  da importi o mercati simili. L'adattatore attesta completezza e limite di
  freschezza, non il ledger; il timestamp non può precedere il limite
  dell'intento. Un fill non attesta la chiusura dell'intera operazione.
- Gli ID provider di ordine e fill sono univoci per provider, ambiente e
  account. Duplicati esatti non consumano quote; collisioni tardive
  registrano una contestazione senza cancellare movimenti storici.
  Riserve del ledger di base e quote rimangono concetti distinti.
- Un esito incerto sospende nuovi intenti per quell'account fino a
  riconciliazione verificata; una contestazione richiede risoluzione esplicita
  fuori da questo componente. Nessun reinvio automatico.
- Il ripristino MP-LEDGER precedente riguarda il saldo, non è un export
  delle tabelle di attribuzione. Preservare il file SQLite tramite il
  meccanismo di backup SQLite; non migrare basandosi sul solo snapshot saldo.

Prove offline: concorrenza sulla stessa posizione, quote di strategie
distinte, collisione tra portafogli, ricevute parziali e duplicate,
rilettura dopo riavvio e blocco su cronologia vecchia/incompleta.
Nessuna certificazione di provider o prova operativa autentica.

Una ricevuta terminale esplicita, fresca e completa può chiudere un intento
incerto con fill parziale o zero, mantenendo le quote già contabilizzate.
Se il totale terminale supera le quote contabilizzate, conservare l'evidenza
in sospeso, applicare soltanto i fill espliciti e riconciliare di nuovo la
stessa dichiarazione terminale. La mera assenza di fill non prova uno zero.
Dopo la chiusura, una nuova esecuzione non già deduplicata è contestata.
Una contestazione mette in quarantena il riferimento nello stesso provider,
ambiente e account, anche quando il primo riscontro non aveva ancora un
proprietario registrato: un intento già pendente non può acquisirlo. Gli
altri riferimenti possono essere riconciliati, senza riattivare l'account.
