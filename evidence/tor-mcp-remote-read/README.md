# TOR-MCP-REMOTE-READ · proposta di esposizione, non deployment

Base: #143, `b5f0ebcc01ee4fa088f07da2bc4804ed00801cb3`. Unità 51,
seconda priorità Toronto. [Checkpoint architettura #115](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7908693827).
Il servizio dedicato **non** estende U122 health-only, STDIO locale, OAuth locale
esistente, dashboard, bridge, strumenti di amministrazione o processi H24.

## Perimetro e risultato

| Capacità | Esito |
|---|---|
| SDK MCP su socket loopback, Streamable HTTP stateless, OAuth introspection fixture, trasporto provider fixture | Test software |
| 12 strumenti di catalogo con `toronto:catalog:read` | Allowlist remota separata |
| 4 letture di quote/book e ordini pubblici per mercato, con scope addizionale `toronto:market:read` e credenziale Toronto protetta | Allowlist remota separata |
| Saldo personale, wallet/Safe, fee personali, posizioni/storico privati, lookup per indirizzo, token realtime, invio/cancellazione/firma, mainnet, altri provider | Non esposti |
| HTTPS pubblico, issuer reale, registrazione OAuth, riavvio VPS, prove da ChatGPT, Claude o Codex | NOT_RUN |
| Compatibilità con il piano/account di ciascun client, costo di ingress/issuer, liquidità, realtime e certificazione H24 | Non verificati / fuori perimetro |

La prova #143 su Agent37 rimane prova del percorso Toronto locale, non di
questo nuovo endpoint né di alcun client cloud. Quota/market sono due ambiti
distinti: il secondo non amplia il primo verso dati personali. I risultati
degli ordini **pubblici** per mercato sono dati pubblici del provider, non un
report del conto utente.

## Assegnazione e fiducia

Una futura composizione fidata usa
`simmer_master.mcp.toronto_http.application` con porta loopback, issuer HTTPS
esatto, risorsa canonica HTTPS `/mcp`, soggetto proprietario esatto,
endpoint HTTPS di introspezione deciso dal gestore e coppia separata di
credenziali del resource server. `read_env` è opzionale: senza file il
profilo espone solo il catalogo. Non sono inclusi un processo di avvio
automatico, un authorization server, registrazione dinamica o configurazioni
pubbliche.

L'ingress HTTPS deve preservare percorso, `Authorization`, header MCP e
risposte `WWW-Authenticate` originali verso il client. Inviare al backend il
solo Host di upstream fisso `127.0.0.1:<porta>`, scartare forwarded headers
e rimuovere cookie e `Proxy-Authorization`. Legare il server ASGI esclusivamente
a IPv4 loopback, con proxy headers disattivati (es. Uvicorn
`--no-proxy-headers`) e logging senza payload o credenziali, a livello non DEBUG. Non
riutilizzare porte pubbliche Agent37 o listener esistenti. L'app non desume
issuer, URL pubblico, account o stato TLS da header inoltrati.

La discovery RFC 9728 pubblica solo resource, issuer e ambiti. Il server
ricontrolla ogni richiesta MCP contro RFC 7662: active, issuer, unico
audience esatto, soggetto, exp/nbf e scope. Non si presume validità da una
sessione pregressa; non viene restituito né accettato un session ID. Una
lettura già ammessa non viene cancellata retroattivamente; la revoca viene
osservata alle successive introspezioni, secondo propagazione/caching
dell'issuer. La risorsa non emette token né implementa il flusso di login.
Per il client reale l'authorization server deve offrire discovery ufficiale
(RFC 8414/OIDC), authorization code + PKCE S256, resource indicators e supporto
alla modalità di registrazione del client verificata. L'introspezione reale
deve restituire esattamente i claim attesi; un token con sola audience del
client non è intercambiabile con un token della risorsa.

L'adattatore condiviso usa `client_secret_basic` secondo [RFC 6749 §2.3.1](https://www.rfc-editor.org/rfc/rfc6749#section-2.3.1).
Configurare ID e segreto originali, **non** pre-codificati: l'adattatore
applica la codifica form ai due valori separatamente prima di HTTP Basic,
anche se l'ID contiene un URI. Nessun fallback nel corpo, nessuna modifica
ai controlli TLS, audience, soggetto, scope o revoca. Il test di regressione
usa un trasporto simulato; non certifica un issuer o un client esterno.

La key SX rimane in `read.env` locale protetto e non è il bearer OAuth.
Il catalogo inoltra solo GET senza key, lo scope quote usa la key solo nei
GET del perimetro. La chain Toronto viene verificata prima del primo accesso
autorizzato. Non è previsto un endpoint di salute della nuova risorsa.

## Verifiche necessarie prima di qualsiasi esposizione

1. Approvazione del proprietario, indicando host, issuer, ambiti, 16 strumenti,
   responsabilità sul servizio, retention, costo verificato e gestione delle
   credenziali tramite file protetti/secret store a runtime. Nessun segreto in
   GitHub, argv, URL o chat. Verificare che il provider OAuth e ingress non
   comportino spese; oggi il costo è non verificato, non implicitamente zero.
2. Verificare metadata dell'issuer, HTTPS/certificato e discovery
   pubblico protetto, access log senza header o body, rigetto host/origini
   inattesi, richiesta senza token e diniego senza I/O SX. Configurare client
   OAuth separati quando il prodotto lo consente. L'ambito richiesto nella
   challenge iniziale è catalogo. Verificare l'effettivo rilascio del
   secondo scope per quote; non presumere che un client lo richieda da sé.
3. Controllare revoca e scadenza con due client test, e avvio/riavvio del solo
   servizio dedicato. Per revoca/rollback: revocare grant/token nell'issuer,
   disabilitare ingress dedicato e fermare il processo isolato; preservare
   U122 e runtime STDIO. Rotazione della chiave SX solo se necessaria e
   autorizzata.
4. U17/U24: ChatGPT web e Claude web hanno la stessa priorità, con consenso
   personale e chiamate autentiche non mutative. Per il Plus del proprietario
   l'aggiunta di MCP è **OWNER_CONFIRMED** (Agent37 MCP già in uso,
   [decisione #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7909686131)); non è un blocco e non certifica il collegamento
   SIMMER-MASTER. Configurazione web, uso smartphone e Codex sono superfici
   distinte da provare. Per ogni prova conservare risposta redatta, scope,
   tool, ambiente e SHA senza token/indirizzi privati.

Riferimenti: [MCP Authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization),
[RFC 7662](https://www.rfc-editor.org/rfc/rfc7662), [RFC 9728](https://www.rfc-editor.org/rfc/rfc9728),
[RFC 8707](https://www.rfc-editor.org/rfc/rfc8707), [RFC 7636](https://www.rfc-editor.org/rfc/rfc7636).

## Confronto di portabilità e issuer (preparazione, nessun deployment)

- **Agent37 MCP già utilizzato:** dimostra che l'account ChatGPT del proprietario può aggiungere e usare un MCP. Non sono accertati il trasporto, il modello OAuth, la discovery o i redirect di quel connettore specifico. Si riutilizzano i principi interoperabili (URL HTTPS stabile, Streamable HTTP, discovery e contratto MCP), non credenziali, callback o dipendenze Agent37/Composio/OpenClaw.
- **Profilo auto-ospitato prioritario:** issuer OIDC/OAuth e reverse proxy HTTPS isolati, stessi controlli su qualsiasi VPS compatibile. [Keycloak documenta PKCE e integrazione MCP](https://www.keycloak.org/securing-apps/mcp-authz-server), ma classifica Resource Indicators e CIMD come sperimentali nei profili pertinenti. Candidato da provare in loopback, non idoneità o rilascio dimostrati. Verificare introspezione con Basic, audience esatta unica e scope effettivi senza disabilitare i controlli dell'issuer o dell'app. Secret store, stato persistente, backup, aggiornamenti, operazioni di arresto e risorse della VPS sono prerequisiti; software senza costo di licenza non equivale a hosting aggiuntivo gratuito.
- **Opzioni esterne:** WorkOS non è requisito; la sua [introspezione documentata](https://workos.com/docs/reference/workos-connect/introspection) usa credenziali nel corpo, non il contratto Basic qui configurato, e gli scope richiesti devono essere dimostrati. L'[annuncio RFC 8707 per Hydra OEL](https://www.ory.com/docs/self-hosted/oel/oauth2/changelog) non prova la stessa capacità nella distribuzione open source. Nessuna adozione automatica o modifica degli standard per adattare un fornitore.
- **Prova privata minima:** access token ad audience esatta, PKCE S256, metadati OIDC/RFC 8414 e risorsa, scope catalogo/quote distinti, account sbagliato e token per altro servizio respinti, revoca osservabile, scadenza, riconnessione e riavvio. Simulare due client distinti prima dei client reali. Dati personali, scritture virtuali e LIVE non fanno parte del profilo #144; [#145](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/145) è separata. Dopo approvazione di URL/issuer/configurazione, consegnare istruzioni web per ciascun client e verificare lo smartphone separatamente. Nessun URL assegnato o accesso aperto.
