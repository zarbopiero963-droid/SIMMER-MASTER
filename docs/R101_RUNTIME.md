# R101-RUNTIME — scheduler locale PAPER (U15)

`PaperRuntime` supporta un tick esplicito, chiamato da un harness fidato,
su conto PAPER locale dedicato. Non è un demone, non è un tool MCP,
non legge feed remoti e non avvia strategie sul provider. Il chiamante
fornisce l'orario, la revisione e le quotazioni riconciliate della fixture.
Una revisione è il riferimento dichiarato dal chiamante, non l'attivazione
di un record R101. La cadenza minima è vincolata al grant e al piano R101 persistito.
Per le automazioni il runtime risolve ID, scope, versione effettiva, stato
`selected`, azioni e intervallo dal ConfigStore PAPER e tiene il suo writer
lock fino al commit PAPER; non scrive nella configurazione. Il cashout manuale
separato non dipende dallo stato della strategia. La quantità proposta è input
della fixture, ma nei tick `BATCH` e `DUTCHING` il runtime la rifiuta se non sono
vere tutte le condizioni `entry` (acquisto, sul miglior ASK) o `exit` (vendita, sul
miglior BID), oppure se supera `stake_units`, `budget_units` o `max_positions`.
Limiti di questi controlli: `stake_units` vale per ogni gamba, non per tick;
`budget_units` misura il costo aperto e non sottrae le perdite già realizzate;
`fraction_bps` delle uscite non è applicato, la quantità è quella richiesta. In
`MONITOR` la soglia è valutata sul book pubblicato, senza togliere la profondità
già consumata nel ledger: il prezzo peggiore resta quello indicato nella gamba.
Qui è osservabile solo `price_bps`: una condizione su `score`, `elapsed_seconds` o
`indicator_bps` nega la gamba. Un'unità di budget vale un'unità PAPER.

L'istanza registra una sola associazione nel ledger: provider, ambiente,
account, capacità e identità fisica del ConfigStore (percorso canonico,
device e inode). Con lo stesso account PAPER non si può passare da
`local` a `polymarket` né sostituire il database della configurazione.
Il normale riavvio sullo stesso file conserva grant, attribuzioni e
risultati. Una copia, un trasferimento o un ripristino su un nuovo inode
fallisce chiuso: questo unit non include una migrazione dell'identità.
Un archivio runtime precedente privo di associazione non viene adottato.
L'associazione viene controllata anche per il cashout manuale e le letture;
il manuale resta indipendente dallo stato R101 e dal kill switch automatico.

Il kill switch persistente parte spento. Un grant locale è vincolato a
strategia, principal, tipo operazione, revisione, intervallo e scadenza.
La revoca è permanente per ID ed è serializzata con l'ammissione. Il cashout
manuale della fixture è uno SELL con un grant manuale distinto e non richiede
che lo scheduler sia acceso; nessuna revoca liquida posizioni.
Il principal è attribuito dal chiamante fidato, non autenticato via rete.

Il processo chiama il matcher PAPER esistente nello stesso lock SQLite
che controlla grant e switch. Ricevute, intento, esiti e contabilità
committano insieme. Un errore previsto su una gamba è isolato da savepoint;
una rottura infrastrutturale annulla il tick. La rilettura dopo restart non
reinvoca il matcher; un tick identico già committato restituisce il risultato
registrato e un ID riusato con un mandato differente è rifiutato.
Le posizioni sono attribuite a un solo proprietario per token nel conto
fixture; non si promette inventario concorrente sullo stesso token tra
strategie distinte. I normali percorsi di mutazione del ledger non
agiscono su un conto marcato come runtime. Nessun recupero di una
posizione preesistente o regolamento automatico è consentito da qui.

Il clock della fixture avanza anche su un'ammissione negata, prima del
controllo grant; un timestamp precedente viene respinto dopo il riavvio.
Una osservazione coerente e fresca aggiorna lo stato per token anche se
l'ordine è disabilitato o negato. Un OPEN precedente non riapre il mercato;
contraddizioni allo stesso timestamp bloccano quel timestamp e una
risoluzione è terminale. Le prove sono osservazioni della fixture, non
settlement autentici. Il digest dell'intento non include grant, timestamp
o book: una ripetizione ammessa legge la ricevuta, senza rimatching.

SL/TP riusa il decisore a profondità osservata; riconciliazione scaduta,
mercato non aperto o evidenza locale terminale non producono nuove quote.
Le gambe batch/dutching sono ordini PAPER già dimensionati dal chiamante:
l'esito può essere parziale, non c'è promessa di basket atomico o di
ottimizzazione automatica delle size. Uscite concorrenti sono serializzate
e non possono consumare le stesse quote.

Nessuna prova autentica, connessione provider, credenziale, ordine SIM,
scommessa reale, attivazione LIVE o installazione H24.
