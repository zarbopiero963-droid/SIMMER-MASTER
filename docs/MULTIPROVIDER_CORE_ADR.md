# ADR: nucleo neutrale e identificativi con ambito esplicito (MP-CORE)

Il progetto adotta un nucleo Python senza SDK, chiavi o rete in fase di
avvio. I binding si registrano esplicitamente per provider, ambiente e
capacità; un binding mancante solleva un errore, senza sostituire la fonte.
Le interfacce di dati, esecuzione, portafoglio, riconciliazione e simulazione
sono distinte. La presenza di un binding non autorizza chiamate esterne.
L'esecuzione LIVE non è registrabile nel nucleo corrente.

I mercati conservano l'identificativo opaco originale e la coppia
provider/ambiente. Le etichette non sono chiavi. Gli esiti conservano gli ID
originali; tick e precisione non passano da float; valuta, scadenza e condizioni
non sono inventate se mancano. Il confronto automatico resta confinato alla
stessa chiave e a metadati compatibili con regole note.

Alternative scartate: usare Simmer come identificativo universale (obbligherebbe
gli altri adattatori a dipendere da un provider), oppure fondere mercati
omonimi (regole e strumenti possono divergere). Un nuovo wrapper delle API
esistenti non è introdotto: il nucleo è additivo e non cambia REST/SDK/MCP.

## Adozione e rollback

MP-CORE non modifica database, ricevute, storico, contratti pubblici o entry
point. Il rollback è la rimozione del modulo senza trasformazioni di dati.
Nelle future migrazioni conservare gli ID originali insieme al namespace,
verificare le collisioni e fare round-trip su snapshot prima dell'adozione.
Gli esiti di certificazione restano ancorati al loro SHA e ambiente.
C111-AVAIL completa lo stato operativo delle capability; MP-SIMMER-OPTIONAL
integra l'adattatore opzionale; MP-LEDGER possiede la migrazione persistente
e la prova di rollback. I controlli di grant e arresto esistenti non cambiano.
Questa PR non configura wallet, non acquisisce credenziali e non abilita
operatività nei provider.

Il confine neutrale `Market.from_record()` / `to_record()` collega record
degli adattatori e modello tipizzato, non altera i payload dei provider.
Le chiavi e gli esiti nativi restano opachi; tick come stringa decimale
senza conversione float, scadenze ISO con offset e regole testuali conservate.
Campi sconosciuti o tipi ambigui vengono rifiutati. I campi facoltativi null
o assenti restano ignoti e si omettono nell'export; timestamp e decimali sono
serializzati nella forma canonica del modello, non come byte del payload.
