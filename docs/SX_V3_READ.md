# U18 — SX Bet V3: adapter di lettura Toronto

Il registro [60 operazioni](../evidence/total-reconciliation-20261218/SX_V3_READ_OPERATION_MAP.csv)
riconcilia il [pin OpenAPI](https://docs.sx.bet/openapi.json) e la
[guida permessi](https://docs.sx.bet/developers/api-key-permissions). Le 24
rotte GET consentite includono catalogo, eventi, mercati, quote, due book,
commissioni dinamiche e letture del conto. Non ci sono POST, DELETE, nuove
funzioni wallet o partner. Toronto è esplicito, non c'è fallback mainnet.

Due trasporti fiduciari iniettati esplicitamente dall'host: pubblico senza
segreti e autenticato associato a un solo conto. L'host deve vietare redirect,
usare una chiave nativa Toronto con i soli scope necessari e verificare
TLS. I due trasporti devono rimanere isolati anche lato host; non c'è connettore
di rete incorporato, non sono gestite credenziali e non è stata eseguita
alcuna chiamata a SX Bet. A ogni chiamata richiesta privata l'ID del conto e
lo scope devono coincidere, prima dell'I/O. Le rotte market-data sono
separate da quelle account-read anche se il dato è pubblico per il provider.

I parametri sono consentiti su una singola operazione e validati per tipo
e vincoli del pin. Per mercati attivi, find e fixture status si usa CSV documentato,
anche quando OpenAPI descrive il valore come array. Dove non è documentata
un'eccezione si usa form/explode predefinito (coppie ripetute).
Nessuna paginazione automatica; i cursori sono opachi. I livelli non sono
normalizzati a float e le stringhe importo/quote mantengono le unità
originali. Numeri frazionari JSON restano Decimal; i null tariffari non
diventano zero. HTTP/denial/rate limit sono esiti distinti senza ripetizioni
automatiche o inoltro del corpo errore. Nessuna integrazione MCP ora (U23);
nessuna certificazione Toronto o del provider.

Verifica: `PYTHONPATH=src python -m unittest discover -s tests -p test_sx_v3_read.py`.

Il campo `data` deve avere il tipo radice array/oggetto del singolo
contratto. L'envelope di successo segue gli esempi ufficiali
[Sports](https://docs.sx.bet/api-reference/get-sports) e
[User fees](https://docs.sx.bet/api-reference/get-user-fees-v3).
I campi annidati non conosciuti restano inalterati; il perimetro non è
una certificazione di conformità di ogni proprietà annidata.

Oltre ai tipi OpenAPI, i [filtri posizione](https://docs.sx.bet/api-reference/get-positions-v3)
richiedono un insieme di stati documentati, vietano il filtro evento più
mercato e limitano il sort P&L a SETTLED. [Mercati attivi](https://docs.sx.bet/api-reference/get-markets-active)
non combina tipo e bet group e limita la dimensione pagina a 100.
Commissioni, saldo, posizioni, book e quote devono contenere i campi
indispensabili al modello, senza produrre valori impliciti per dati
mancanti. Fixture indipendenti dai descrittori coprono le 24 rotte.

[Find markets](https://docs.sx.bet/api-reference/get-markets-find) e
[best odds](https://docs.sx.bet/api-reference/get-best-odds-v3) fissano
limiti distinti di 30 e 100 hash. Si accettano hash mercato esadecimali
32-byte con prefisso 0x. Nessuna inferenza della scala monetaria né della
valuta: valori base restano testuali e i riferimenti a token, wallet ed
escrow sono mantenuti. Mappa per operazione: copertura dei campi critici
o del solo envelope; per tutte le operazioni verifica autentica NOT_RUN.
