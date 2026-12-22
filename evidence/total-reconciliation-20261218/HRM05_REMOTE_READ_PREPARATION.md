# HRM-05 — prerequisiti software della prima prova client Toronto

Base main: `64704b5b31b0ac6582991c625210387f44718f97` (#161).
Questo è il perimetro di preparazione/rafforzamento in sola lettura
dell'unità HRM-05. Non è la certificazione di ChatGPT, Claude o Toronto.

## Contratti e confini

- #144 mantiene per default 12 letture catalogo + 4 market-data
  già censite. Nuovo opt-in di installazione fidata `discovery=True`:
  quattro helper D1 riutilizzati (catalogo, contesto, osservazione,
  capability), dunque **16 catalogo / 20 con scope mercato** per
  questa variante, non confondere col denominatore storico di #144.
- La lista comprende solo l'allowlist originale di #144 unita ai quattro
  helper D1. Nessuna rotta con userAddress, account, wallet, ordine
  mutativo, strategia o simulazione. Account rimane risorsa dedicata
  #161, 8/12 letture sotto scope/audience distinti.
- Non introdurre nuovi endpoint provider: D1 usa GET esistenti,
  scoperta paginata di sport, competizioni, eventi e mercati. Il cursor
  opaco è confinato a processo, variante e scope del resource server.
  La perdita di scope non consente di riprendere il cursor dell'altro
  manager. Non marcare completa una scansione parziale; complete sul
  contesto indica solo tutte le righe catturate, anche con freshness
  HISTORICAL_SNAPSHOT (20–120s), non attualità. Cursor scaduto a 120s
  è negato. I limiti e il drift rimangono espliciti.
- Estensione delle correzioni A1 B1/B2 al confine protetto catalogo:
  bearer presente nel body, anche escape JSON, viene negato;
  richieste in coda serializzate prima della verifica OAuth per non
  iniziare nuove letture con token revocato/scaduto. Introspezione
  fresca ogni richiesta, nulla viene inoltrato dall'header OAuth a SX.
  Nessuna certificazione di azione già in corso retroattiva.
- Streamable HTTP nativo su loopback con fixture; nessuna
  credenziale o chiamata al provider nel collaudo di questo candidato.

## Configurazione candidata a costo aggiuntivo zero (non attiva,
non autorizzata alla pubblicazione)

- Riferimenti: #77 (dossier 7920422217, verifica edge 7922518064,
  lab Keycloak/Pg/Caddy 7910117102, risorse 7948118439,
  continuità 7953272714), #88/#97/#115, #144, #148, #154, #161.
- L'API [Agent37 public ports](https://www.agent37.com/docs/agents-api/public-ports)
  documenta alias deterministico `https://<prefisso>-<istanza>.agent37.app`
  per la durata della mappatura. Non è un dominio portabile né un
  segreto. Nessuna mappatura creata o utilizzata. Non riutilizzare
  le porte dei progetti esistenti. Per un dominio posseduto, si
  mantiene lo stesso issuer/audience solo se effettivamente migrabile;
  altrimenti revocare vecchi grant e riassociare client.
- Una singola porta dedicata di proxy HTTPS, se disponibile sul piano
  e separatamente approvata. Edge fornisce TLS ma **non autenticazione**
  (nessun costo traffico separato secondo documentazione, non garanzia
  di hosting gratuito). Proxy verifica host e path pubblici esatti;
  route specifiche /mcp, /mcp/account e relative metadata OAuth,
  soli endpoint OAuth pubblici indispensabili. Nessun admin/health
  sensibile esposto, no log token, cookie o payload account.
- Risorse MCP bind loopback separati, Host loopback a monte,
  Authorization inoltrato dal proxy, Origin esatto pubblico,
  nessuna fiducia in proxy header dal client. Keycloak candidato
  self-hosted con PostgreSQL (versioni e resource-indicator
  sperimentale già tracciati): issuer esterno HTTPS esatto, audience
  diverse per i due resource, PKCE S256, client ChatGPT e Claude
  distinti, subject proprietario, scope minimo, introspezione online,
  revoca indipendente, scadenze. Keycloak admin e DB solo privati;
  backup/restore e rollback, nessun segreto nei client.
- Prima della configurazione reale: verificare risorse effettive,
  limiti e continuità billing Agent37, entitlements del proprietario,
  reindirizzamenti e identificativi client effettivi. La verifica
  recente segnala un possibile problema di continuità workspace;
  proprietario informato privatamente. Non ricaricare né modificare
  piano. Rimane possibile altro host compatibile, non è autorizzata
  nuova VPS. Il lab breve non vale prova congiunta H24.
- Pin proxy A1 manca nel read.env del titolare (chiave presente,
  permessi sicuri). Conferma indipendente del proxy pubblico dal
  titolare prima di bind, senza condividere segreto. Non ricavare
  implicitamente un nuovo pin dalla medesima chiave.

## Sequenza di qualifica e criteri

1. PR software e verifica indipendente sullo SHA esatto, CI pre/post.
2. Prova locale su ambiente isolato con issuer e config reali ma
   senza ingress pubblico; verificare risorse e arresto sicuro,
   path/Host/OAuth, disparità tra profili e login, no echo.
3. Presentare configurazione concreta, condizioni economiche,
   elenco tool, pattern URL, rollback, protezioni e passaggio
   telefono/web. Soltanto dopo approvazione esplicita, attivare
   ingress protetto; mai attivare LIVE o scritture.
4. Client effettivi separati: catalogo sport, competizioni, eventi,
   mercati e continuazione; poi quote/book con permesso distinto,
   poi conto in risorsa A1 dopo pin. Verificare revoca, scadenza,
   refresh, rifiuto cross-scope, controllo URL, nessuna perdita
   non dichiarata. Client reale e provider autentico sono due
   gate distinti. Android vs web da provare separatamente.
5. La composizione remota delle bozze/regole M1 e le qualifiche
   Q1/Q5 rimangono separate; nessuna automazione di ordini o
   scommesse. Le prove degli altri connettori non valgono per noi.

Test mirati 49/49: HRM-05 2 test nativi (catalogo completo in fixture, scope,
continuazione, bearer echo e revoca in coda), 1 test di startup contract-drift
(rifiuto scope inatteso o parametro userAddress) + 46 regressioni D1/#144/A1/L1/TOR-READ;
censimento cmp e diff-check PASS.

Stato: software preparatorio da revisionare; HTTPS/OAuth esterno
operativo, provider autentico di questo candidato, ChatGPT, Claude,
H24 NOT_RUN. HRM-05 rimane residua; nessun incremento del conteggio
software/certificazioni per questa tranche. LIVE OFF, mainnet trading
OFF, €0, non toccare altri progetti.
