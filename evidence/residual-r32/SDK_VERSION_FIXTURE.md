# R32 · Controllo versione SDK senza connessione

Il modulo ufficiale di simmer-sdk 0.27.3 viene letto dal pacchetto con
SHA-256 fissato, senza importare il pacchetto o costruire SimmerClient.

```sh
python audit/r32_sdk_version_fixture.py --sdist /path/to/simmer_sdk-0.27.3.tar.gz
```

6/6 casi fixture superati: ok, deprecated, blocked, timeout, errore HTTP,
JSON non leggibile. Una sola GET prevista per caso con query sdk_version
e timeout 5 s; nessun client di rete. Pin errato rifiutato separatamente.
Il helper restituisce None anche in caso di guasto: l'assenza di
eccezioni non equivale a verifica di disponibilità. Le tre risposte
lette nel test sono fixture, non risposte Simmer. Parità autentica
SDK/REST/MCP NOT_RUN; nessuna modifica runtime, autorizzazione, operazione
SIM o attivazione LIVE.
