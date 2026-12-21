# SX Bet Toronto, runtime MCP locale di sola lettura

Attivazione esplicita, **solo STDIO locale** su host Linux compatibile con Python, ambiente Python del progetto e curl di sistema (almeno 7.84, per leggere `Retry-After`) in `/usr/bin/curl`:

```text
simmer-master-sx-toronto-read --public-only
simmer-master-sx-toronto-read --read-env /percorso/privato/read.env
```

Per eseguirlo dal checkout, sostituire l'eseguibile con
`python -m simmer_master.multiprovider.sx_toronto_runtime` nell'ambiente installato.
Il client STDIO viene avviato sotto l'identità OS autorizzata. Ogni avvio o
riavvio rilegge la configurazione e verifica chain e, in modalità autenticata,
il proxy dell'identità associata alla chiave. Non viene conservata una copia
delle credenziali fuori dal file scelto, né vengono importate variabili
d'ambiente o eseguito il file con la shell. Il runtime non installa servizi o
listener, non apre porte pubbliche e non modifica il gateway esistente.

Directory di proprietà dell'utente di esecuzione, modalità 0700; file di
proprietà dello stesso utente, modalità 0600, nome esatto `read.env`. I link
simbolici e i file con più hard link sono rifiutati. Inserimento manuale solo
sull'host autorizzato; non trasmettere il file né inserire valori negli argomenti
del processo o nei log. Formato: una riga `SX_TORONTO_READ_API_KEY=...` e,
facoltativamente, `SX_TORONTO_EXPECTED_PROXY_ADDRESS=0x...` (riga omessa o vuota
quando non è impostato). È ammesso racchiudere un valore in una coppia di
virgolette; non usare `export`, escape o espansioni shell. Se impostato,
il proxy atteso deve corrispondere
alla risposta autenticata, non a un argomento MCP. Si raccomanda una chiave
Toronto con i soli scope `MARKET_DATA_READ`, `ACCOUNT_READ` e `WALLET_READ`:
l'ultimo serve anche all'identificazione iniziale. Il programma non genera
chiavi e non estende gli scope lato server. In caso di errore di configurazione,
rete, verifica chain o identità, l'avvio fallisce senza ripiego a un altro
ambiente o all'accesso anonimo; la modalità pubblica resta una scelta esplicita.

## Confini e contratti

- Catalogo pubblico: 12 GET del contratto SX-V3-READ, anonimi. Profilo personale
  locale: gli stessi 12 più i 12 GET autenticati già contrattualizzati e
  `sm_sx_toronto_wallet_status`, uno strumento derivato di sola lettura
  proxy/Safe. Fornisce stato e conteggio firmatari, non indirizzi Safe/firmatari,
  payload, firma, ID di transazioni o dati di recupero. Non tutti i tool
  autenticati sono wallet/account: quote e book hanno un contratto dedicato.
- Trasporto fisso HTTPS verso `api.toronto.sx.bet`, verifica TLS predefinita con
  CA di sistema, metadati OBv3 anonimi con chain superiore e dominio
  `79479957` prima di inviare la chiave. Nessun redirect, retry, proxy d'ambiente,
  parametro d'origine o fallback. URL e query sono compilati dal registry
  esistente. `x-sx-api-key` va solo sugli specifici GET autenticati.
- Budget connessione 5 s, trasferimento 15 s, corpo massimo 8 MiB; avvii di
  richieste distanziati di 1 s nel processo. Nessun replay automatico dopo
  HTTP 401/403/429. Dopo 429 si rispetta `Retry-After` o si attende un minuto
  se il valore non è disponibile; durante la finestra non si ricontatta il
  server. I corpi d'errore del provider non vengono inoltrati. Non si presume alcun limite ufficiale da questa
  cadenza. La chiave viene consegnata a curl su stdin, non argv.
- Sono fuori perimetro `GET /orders-v3` personale e ulteriori letture
  wallet/sessione (non presenti nel binding U23), WebSocket e aggiornamenti
  H24, MCP remoto/HTTP, ordini e quote RFQ, cancellazioni, strategie, fondi,
  cambi di Safe o di autorizzazioni. Non attivare credenziali mainnet.

## Livelli di prova

| Superficie | Riscontro |
|---|---|
| Routing, input/output, credenziali, wallet, fail closed, riavvio STDIO | Test locali con callback HTTP controllata, nessuna chiamata provider. |
| Harness Toronto ad hoc precedente, Agent37 | 12 letture pubbliche e almeno 8 autenticate riportate nelle evidenze della #115; la prova va ricontrollata sul runtime integrato e non certifica tutte le 24 rotte o tutti i campi per il candidato. |
| Dati realtime | La connessione e gli ACK non provano pubblicazioni, variazioni del book o ricostruzione degli eventi. TOR-REALTIME-RUNTIME, separata. |
| ChatGPT/Claude | NOT_RUN; accesso e prove per client restano TOR-MCP-REMOTE-READ e U17/U24. Nessuna esposizione autorizzata da questa PR. |

Accettazione del rilascio del runtime: verificare dalla VPS autorizzata lo SHA
candidato e una nuova inizializzazione, rilettura dopo riavvio e parità
API/MCP per operazione realmente eseguita, senza riportare segreti, indirizzi
o dati personali su GitHub. Separare HTTP 401/403/429, book vuoto e assenza di
scope da un errore del runtime. Nessuna certificazione di operazioni reali,
ordini virtuali, H24 o client è implicita.
