# SX Bet — identità, scope, limiti e Partner API (SX12)

Dieci fonti ufficiali lette per sezioni e confrontate col [pin OpenAPI](SX_BET_OPENAPI_OPERATION_INDEX.csv). Le superfici Partner sono documentate ma non disponibili implicitamente a un account standard. Analisi documentale, nessuna verifica runtime.

| Fonte | Giudizio funzionale |
|---|---|
| [SX-DOC-035](https://docs.sx.bet/developers/authentication) | 46 righe metodo/route, 45 nel pin; alias realtime divergente. Separare chiave, scope e firma per operazione, non inferirli dall'etichetta public. |
| [SX-DOC-068](https://docs.sx.bet/developers/account-models) | Single account: attribuzione locale non separa saldo; whitelabel: dettagli incompleti; partner: account e wallet distinti, solo su approvazione. Nessuno richiesto per Toronto personale. |
| [SX-DOC-069](https://docs.sx.bet/developers/partner-api) | Partner key non legge né esegue per un account utente. Onboarding EOA con attestation, chiave utente recuperabile una volta, proxy asincrono, ambiente separato; sospensione con intervento provider. |
| [SX-DOC-070](https://docs.sx.bet/developers/external-user-id) | Tag esterno di attribuzione senza effetto sul matching o fondi; esempio filtra dopo la paginazione. Non sostituisce tenant isolation o clientOrderId. |
| [SX-DOC-071](https://docs.sx.bet/developers/work-with-us) | Contatto commerciale descritto, non endpoint, accesso concesso o mandato di contatto. Rimandi ai modelli non provano completezza whitelabel. |
| [SX-DOC-072](https://docs.sx.bet/developers/rate-limits) | Budget per route/account condiviso tra chiavi, edge per IP e globale; partner per chiave con bucket GET aggregato; rispettare 429. Quota IP su best odds non dimostra auth anonima. |
| [SX-DOC-073](https://docs.sx.bet/developers/api-key-permissions) | 11 famiglie scope ordinarie e 2 partner; token fuori scope non prova accesso universale ai canali. Heartbeat è orders:cancel; wallet admin separato da withdraw e transfer. |
| [SX-DOC-152](https://docs.sx.bet/api-reference/get-partner-attestation) | GET partner attestation: query address richiesta anche quando omessa negli snippet generati. Domain/types/message bind partner e rete; EOA gate; validazione/401/403/404 documentati. |
| [SX-DOC-153](https://docs.sx.bet/api-reference/post-partner-users) | POST partner users: quattro campi obbligatori, 201 con stato account/proxy e chiave mostrata una sola volta; distinguere conflitti address/account/email, errori scope e attestazione. |
| [SX-DOC-154](https://docs.sx.bet/api-reference/get-partner-users) | GET partner users: address facoltativo, perPage 50 default e 1–100, nextKey opaco; risposta con stato e deployment, nessuna chiave; invalid cursor e limiti di visibilità. |

### Discrepanze da non risolvere per supposizione

- Il [prospetto per rotta](https://docs.sx.bet/developers/authentication) ha 46 righe: 45 corrispondono per metodo e path al pin. Le 33 operazioni pin etichettate API key dal prospetto dichiarano `SxApiKey`; le altre 12 sono pubbliche secondo la pagina, senza inferire nulla sul runtime dal campo OpenAPI. Il 46º caso, `GET /user/realtime-token-v3`, non è nel pin, e [scope](https://docs.sx.bet/developers/api-key-permissions), [limiti](https://docs.sx.bet/developers/rate-limits) e guida di migrazione citano `/user/realtime-token-v3/api-key`. Tenere entrambe le forme come dichiarazioni documentali distinte, non alias utilizzabili. Il prospetto non copre tutto il pin; per esempio omette cancel-by-market che è esplicito nella matrice scope.
- Best odds compare sia come GET a chiave/scope sia in un bucket IP pubblico. La classificazione del budget non è una prova di accesso non autenticato. Per future verifiche registrare soggetto del budget e stato auth separatamente. La pagina scope elenca anche settled P&L fuori pin, non automaticamente accessibile.
- Il [modello account](https://docs.sx.bet/developers/account-models) distingue tre varianti, sebbene due rimandi sintetici ne dicano due. Il single-account con tag non offre separazione fondi per utente. Per uso personale Toronto non introdurre Partner API come prerequisito. Il profilo Partner resta opzione subordinata ad approvazioni del proprietario e del provider; niente creazione utenti, acquisizione chiavi o contatti.
- Partner distingue onboarding e attività: chiave partner limitata al proprio dominio, chiave utente con permessi propri. Preparazione dell'attestation e creazione effettiva non sono lo stesso passo. Per timeout di creazione non presumere che GET recuperi la chiave o che ripetere generi risposta identica; distinguere i tre conflitti documentati e proteggere il segreto di risposta. Per `proxyDeployment.status` non assumere che `ACTIVE` attesti disponibilità del proxy o di fondi.
- La matrice quote del traffico è un requisito di robustezza, non un test a saturazione. Account e partner hanno budget distinti, più gruppi condividono una quota, e WS non usa lo stesso contatore REST. Backoff in base a `Retry-After` e header, senza presumere che la presenza o assenza di header autorizzi retry di mutazioni incerte.

### Roadmap

Associare scope, accesso dati e redditività ai gruppi già candidati SX-V3-READ, SX-MCP, SX-SAFE, MP-LEDGER e SX-TORONTO-CERT. Profilo Partner inventariato come condizionato e indipendente da Toronto personale; eventuale perimetro commerciale da deliberare, non una PR già contata. Riuso della policy comune, senza condividere segreti o fallback. Il [join per rotta](SX_BET_AUTH_ROUTE_CROSSWALK.csv) registra il contratto statico e NOT_RUN; non colma le prove autentiche.

Nessun contatto, autenticazione, accesso a Toronto/mainnet, firma, scrittura o modifica applicativa.
