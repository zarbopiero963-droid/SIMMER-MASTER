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
e vincoli del pin. Array OpenAPI in query come coppie ripetute secondo
form/explode predefinito; i campi dichiarati stringa restano stringhe.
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
