# HRM-05 · preparazione e diagnosi privata del bootstrap remoto

Tranche di preparazione, non di certificazione. Riferimenti: #77, #98,
#115, [configurazione locale Toronto](PRODUCT_SETUP_TORONTO_READONLY.md).
Nessun nuovo listener, servizio, endpoint MCP, schema di tool, grant,
regola OAuth o modifica a SDK/trasporto. Non è un'installazione e non
autorizza alcuna nuova pubblicazione di ingress. LIVE OFF, nessun ordine
neppure virtuale, budget reale zero.

## Evidenze e limiti del problema

Nel pilot temporaneo del 22/12/2026, HTTPS e discovery funzionavano in
lettura; il client effettivo non è però arrivato a un token OAuth e il
pilot è stato chiuso. L'errore è comparso anche con l'opzione OIDC
disattivata nel client. La causa esatta rimane **NON DETERMINATA**.

In un laboratorio separato, l'issuer Authelia 4.39.28 pubblicizzava
scope predefiniti più ampi di quelli consentiti al client pubblico
preregistrato. La richiesta sintetica di scope abilitati proseguiva
verso il login; aggiungere `email` o `profile` produceva
`invalid_scope` prima del login. Non è provato che il client effettivo
abbia inviato quegli scope, né che la sola proiezione risolva il suo
errore. Nessuna estensione del grant a dati di profilo è necessaria
per rimediare a questa incoerenza.

Fonti per l'operatore:
- [OpenAI: autenticazione dei plugin/MCP](https://developers.openai.com/plugins/build/auth)
  (scope pubblicizzati, client statici, issuer identification, PKCE).
- [RFC 8414, metadata OAuth](https://datatracker.ietf.org/doc/html/rfc8414)
  (scopes_supported non è necessariamente esaustivo).
- [Authelia: client OpenID Connect](https://www.authelia.com/configuration/identity-providers/openid-connect/clients/)
  (scope e audience per client).

Nel checkpoint storico #166/#167 il trasporto utilizzava `mcp==1.29.0`.
Le prove isolate SDK 2.4.0 auto/legacy negoziavano 2025-11-25;
forzare 2026-07-28 contro quel server restituiva 400.
MCP26-WIRE migra separatamente a `mcp==2.4.0` e `mcp-types==2.4.0`,
con `httpx2==2.18.1` per il client MCP e `httpx==0.28.1` invariato per REST/OAuth.
Il nuovo server usa il percorso nativo moderno, con `server/discover` e
routing esplicito, non una traduzione artificiale della versione.
La procedura per il nuovo pilot resta subordinata alle prove specifiche
e al consenso del proprietario: la versione effettivamente richiesta
da ChatGPT e Claude e la causa del primo fallimento restano non verificate.
Non sostituire né riscrivere gli header della versione o di routing,
né ampliare l'allowlist del gateway.

## Proiezione scope-only, in locale

`simmer_master.ops.remote_bootstrap` contiene una funzione pura che
riceve **entrambi** i documenti pubblici nativi non firmati, l'issuer
HTTPS canonico (dedicato, a radice origin) e le liste degli scope
**effettivamente configurati** nei soli client pubblici statici attivi
per i profili Toronto interessati. Non legge file, non accede all'issuer,
non registra alcun client, non modifica automaticamente discovery,
non concede autorizzazioni e non prova la configurazione reale di
Authelia. È la responsabilità dell'operatore verificare l'origine e
l'attualità dei documenti e delle registrazioni, che siano effettivamente
public, PKCE S256, redirect esatto, MFA/politiche esistenti, e che le
risorse/audience siano separate.

Usare i documenti JSON ottenuti **in locale e tramite un percorso
fidato** dall'issuer reale (verificare prima risposta 200, HTTPS e
identità attesa), non un esempio o un document dump di configurazione.
Non usare snapshot storici, pagine di errore, file di configurazione
con chiavi o credenziali, dump DB, JWT firmati oppure dati della chat.
Le liste di scope provengono dal controllo della registrazione
effettiva separato dall'helper; non inventarle né aggiungere dati
personali per far partire il login.

Esempio puramente illustrativo, da eseguire in un ambiente privato
con la release revisionata, sostituendo **i tre input** dell'operatore:

```python
from pathlib import Path
from simmer_master.ops.remote_bootstrap import (
    decode_public_metadata, project_discovery_scopes,
)

oauth_native = decode_public_metadata(Path("oauth-native.json").read_bytes())
oidc_native = decode_public_metadata(Path("oidc-native.json").read_bytes())
# Esempio: nella pratica elenco verificato sul setup effettivo, nessun ID/secret.
registered_scopes = [
    ["openid", "offline_access", "toronto:catalog:read", "toronto:market:read"],
]
oauth_candidate, oidc_candidate = project_discovery_scopes(
    oauth_native, oidc_native,
    issuer="https://issuer.example.test",
    registered_scopes=registered_scopes,
)
# I dizionari risultanti sono candidati locali, NON sono serviti in rete.
```

Per ogni lane è necessario lo scope principale (catalogo o account);
market e orders sono estensioni **solo** se presenti nella registrazione
effettiva della rispettiva lane. I client della stessa lane devono
avere gli stessi scope; tutti devono condividere l'insieme degli scope
standard. I `registered_scopes` comprendono tutte le registrazioni
statiche pubbliche attive della specifica installazione/issuer
dedicato, non i client confidenziali di introspezione. L'helper
rifiuta configurazioni miste, client senza scope openid, scope estranei
o personali. Se entrambe le lane sono realmente attive, la proiezione
è l'unione degli scope registrati; i protected-resource metadata
restano distinti, con scopes per risorsa, e token di audience/scope
incompatibili devono continuare a essere rifiutati. Non usare il
documento comune per ampliare gli scope di una risorsa.

Controlli obbligatori dell'helper:
- JSON decodificato strettamente (UTF-8, max 64 KiB, senza chiavi
  duplicate), documenti unsigned; sia decode sia proiezione diretta
  accettano solo tipi JSON nativi, numeri finiti, caratteri Unicode
  senza surrogate isolate e rifiutano cicli, oltre 64 livelli,
  16.384 nodi (chiavi incluse), 65.536 caratteri complessivi o interi
  di più di 4.096 bit. Errori fissi, nessun valore di input negli errori;
- stesso issuer HTTPS con marker di issuer identification, endpoint
  nativi HTTPS same-origin, endpoints comuni identici, PKCE S256,
  metodo public `none`, response type code, grant authorization_code,
  refresh se previsto offline_access;
- rifiuto DCR/CIMD, issuer/endpoint con credenziali, URL ambigui e
  modalità PAR obbligatoria non verificata;
- proiezione esclusivamente di `scopes_supported`; ogni altro campo
  resta identico, gli originali non cambiano. Le custom scope
  potrebbero non essere incluse nel documento nativo: la proiezione
  dipende dalle registrazioni attive verificate, non da supposizioni.
  Scope `profile/email/groups/address/phone` non vengono pubblicizzati
  da questa proiezione, indipendentemente da ciò che il documento nativo
  riporta sotto `scopes_supported`. Non modifica altri metadati OIDC
  come `claims_supported`, e non cambia l'emissione dei token.

Se un controllo fallisce, **non** usare la proiezione, non correggere
i metadati con valori inventati e non disabilitare le protezioni.
Confrontare i candidati con i documenti nativi: qualsiasi differenza
oltre `scopes_supported` è motivo di blocco. Prima dell'eventuale uso
dai client verificare con richieste sintetiche separate catalogo/account
e ChatGPT/Claude: 401 con metadata challenge, discovery e scope esatti,
richieste authorization_code + PKCE, callback con issuer corretto,
rifiuto scope fuori lane e audience errate, scadenza/revoca.
Non dare PASS per una semplice risposta 303 di avvio login. DCR,
callback o autorizzazioni reali non sono dimostrati dai test fixture.
Eventuali prove pubbliche richiedono approvazione operativa separata.

## Contatori ASGI opzionali per il bootstrap

La classe `BootstrapCounters` si può applicare **esplicitamente**
in memoria all'app ASGI già assemblata e protetta, solo dall'operatore
in una sessione privata di collaudo, ad esempio:

```python
from simmer_master.ops.remote_bootstrap import BootstrapCounters

# protected_app è l'ASGI app già esistente, assemblata con auth invariata.
observed_app = BootstrapCounters(protected_app)
# Usare observed_app invece della app nuda SOLO nella prova autorizzata.
# Consultare observed_app.snapshot() dal contesto locale fidato del medesimo processo.
```

Non esiste un'opzione di attivazione automatica né un endpoint per
consultare i contatori. La chiamata `snapshot()` restituisce una lista
distaccata di soli contatori di categoria. Il wrapper non apre porte,
non modifica le risposte o gli header, non consuma il body, non esegue
chiamate a provider, non logga e non accede a token, URL query, valori
di Origin/Authorization, indirizzi, header raw, payload, identità,
timestamp o altri valori di richiesta/risposta. Ogni processo ha una
propria memoria e la perde al riavvio.

Dati: classi fisse metodo HTTP, route nota (catalogo/account, resource
metadata, OAuth/OIDC metadata, authorization, token; altri in OTHER),
versione protocollo (enum distinti LEGACY_2024_11_05,
LEGACY_2025_03_26, LEGACY_2025_06_18, LEGACY_2025_11_25,
MODERN_2026_07_28, ABSENT, OTHER o MULTIPLE, senza valori raw
per versioni ignote; osservare un enum non implica supporto), presenza booleana di Authorization/Origin,
hint del metodo MCP da header `Mcp-Method` (initialize/server-discover,
tools-list/call, initialized, ping, assente, altro o multiplo),
fase START o status HTTP categorizzato. L'hint è un dato dichiarato
dal client e non prova il metodo JSON-RPC effettivo. Per un POST MCP
legacy senza header non si distingue initialize da tools/list senza
leggere il body: resta ABSENT, non si inferisce il metodo.
Un START senza risposta può essere in corso, terminato senza risposta
o cancellato; non dimostra uno specifico errore. Si conta il primo
response-start inviato con successo, non la lettura del body dal client.
Non si deduce un PASS OAuth, MCP, o client dalla somma degli status.

Al massimo 512 chiavi dati più una riga OVERFLOW; i nuovi eventi di
categoria oltre il limite sono contati in OVERFLOW, che conta eventi
e non richieste (le presenze della riga OVERFLOW sono null, ignote).
Ogni contatore satura a 2^31-1. Overflow o saturazione
impediscono conclusioni esaustive. Non usare il report come decisione
di accesso, filtro, limite provider, audit finanziario, o misura H24.

L'osservazione riguarda **soltanto** l'ASGI app avvolta: i path
Authelia/edge che non passano dall'ASGI non sono osservati. Senza
strumentazione separata e approvata di proxy/issuer, zero contatori
per authorize/token non prova assenza di traffico all'issuer, né
chiarisce se l'errore sia avvenuto prima di raggiungere il nostro
server. Non registrare header, body, query o callback per colmare
questa lacuna. Fare collaudi sintetici distinti e, solo dopo
autorizzazione, verificare la connessione effettiva di ogni client
con un confronto dei contatori prima/dopo, chiudendo il pilot entro
il suo limite. Preservare plugin già creato, credenziali private e
isolamento dell'account; non ripubblicare autonomamente.

## Limite edge/issuer e prova separata del filtro

Una prova di laboratorio distinta ha verificato Caddy 2.6.2 con
checksum SHA-512 della distribuzione ufficiale. Su 9/9 richieste
sintetiche, marcatori di test inseriti in URI/query, header, body e
risposta non sono apparsi nell'output del filtro. Il filtro del
prototipo usa whitelist (espressioni esatte per path/metodo, altrimenti
vuoto), elimina header/IP/host/TLS/protocollo della richiesta,
response header, utente, durata e size, e scarta il log globale.
L'output sintetico residuo contiene solo ts, level, logger, msg,
request.method/request.uri in categorie consentite o vuote e status.
Questo risultato **non** prova l'assenza di log raw in un pilot
diverso o in Authelia, né collega una richiesta effettiva di ChatGPT
all'errore del client. Non si installa né configura Caddy da questo
helper.

Per una futura prova edge autorizzata, usare il proxy esistente
con configurazione esatta revisionata e versione/pin verificati;
ripetere i test negativi del filtro, compresi URI/query, header,
origini, risposta, errore e body, prima di ogni payload reale.
Limitare dimensione/risorse del canale diagnostico, aggregare i
soli campi categorizzati in contatori locali bounded (nessuna
conservazione di righe di access log e nessun dato raw), controllare
che il log globale non rimanga attivo. Se il filtro effettivo non è
verificato, il cap non è operativo o emerge un dato inatteso,
non conservare l'output, non abbassare le protezioni e fermare
il pilot. I contatori ASGI non sostituiscono questo controllo edge;
nessuna nuova telemetria di rete è attivata da questa tranche.

### Criterio di lettura per un eventuale nuovo pilot

Solo dopo autorizzazione, separare le finestre di prova ChatGPT e
Claude e rilevare gli snapshot aggregati prima/dopo ciascuna senza
log raw. L'account resta non esposto finché il catalogo non supera
la prova effettiva. I contatori non provano l'identità di un client,
il possesso del token o la causa esatta: indicano possibili fasi di
interruzione da incrociare con il risultato osservato.

| Differenza osservata | Fase da approfondire (non verdetto) |
| --- | --- |
| Edge senza richieste, con osservazione verificata completa | Pre-edge, client o raggiungibilità. |
| POST con header versione moderna e 400 | Coerente con il protocollo moderno non supportato dall'attuale pin; verificare altre condizioni di rifiuto. |
| MCP 401 e metadata 200 all'edge, nessun authorize | Bootstrap, registrazione statica o configurazione client cached. |
| Authorize 303 senza prova di first factor/consenso | Navigazione o callback pre-login; il 303 non prova la validità della richiesta. |
| Token 4xx | Fase exchange; la causa precisa rimane da diagnosticare. |
| Token 200, seguito da MCP 401 nella finestra | Verifica di enforcement, senza presumere che si tratti dello stesso token. |

In mancanza di copertura verificata per una fase, o con overflow,
saturazione, richieste simultanee o risultati ambigui, dichiarare
quella parte non verificabile. Nessun fallback o indebolimento di
auth/isolamento; fermare il pilot entro il limite autorizzato.

## Esito dello sviluppo

Le prove locali verificano output di scope-only, errori fail-closed,
assenza di ampliamenti, limiti dei contatori e pass-through del bootstrap
MCP sul trasporto esistente con SDK e fixture (zero chiamate provider).
La revisione indipendente, CI e merge sono distinti da questo esito.
ChatGPT, Claude, account remoto, nuovi token e H24 restano
**NOT_RUN/BLOCKED** sino alle verifiche autentiche richieste.

### Collaudo isolato dell'issuer e client di riferimento

Authelia 4.39.28, binario release ufficiale verificato con SHA-256,
issuer/utente/password/TOTP/chiavi/DB esclusivamente sintetici,
loopback in ambiente di test, nessun accesso a servizi del titolare.
I due documenti nativi reali sono stati accettati dall'helper; la
proiezione mantiene tutti gli altri campi; l'aggiunta non consentita
di email/profile riceve callback `invalid_scope`. Due client statici
fixture separati (callback esatti documentati): richiesta con OIDC
(`openid offline_access` + due scope Toronto) e senza OIDC (solo
le due scope Toronto) hanno ottenuto codice via callback con state e
issuer esatti, exchange PKCE e scope esatti. Il POST di consenso dopo
la sola password è stato rifiutato (`KO`), TOTP valido ha permesso il
flusso. Il primo token sintetico includeva ID/refresh, il secondo no,
come atteso; nessun token è stato stampato/conservato come evidenza.
Questi sono client fixture, **non** ChatGPT o Claude autentici. Una
risposta 303 verso login non dimostra l'accettazione finale di PKCE o
audience: anche richieste sintetiche alterate in pre-login possono
raggiungere la schermata iniziale. Il redirect URI effettivo del
plugin e la versione richiesta dal client reale rimangono da osservare.

MCP Inspector 2.20.0 (CLI ufficiale isolata) riproduce il risultato
SDK2.4.0: auto e legacy 20/20 tool elencati con fixture e bearer
sintetico; forced modern 400, zero chiamate provider. Il client
attuale può negoziare legacy, non è ancora un server 2026-07-28.
