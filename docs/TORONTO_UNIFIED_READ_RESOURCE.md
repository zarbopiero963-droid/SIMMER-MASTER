# Toronto · risorsa MCP unica (tranche software, offline)

Riferimenti: #98, #77, #115, A1, TOR-MCP-REMOTE-READ, HRM-05, Q5. La composizione opt-in `simmer_master.mcp.toronto_unified_http.application` riusa il catalogo e i reader privati di Toronto già esistenti, sull'identità HTTPS `/mcp` del titolare. Non è un servizio pubblicato, non contiene un installer autonomo, non registra client o credenziali e non avvia il listener. I due entrypoint legacy (`toronto_http.application` e `toronto_account_http.application`) restano disponibili separatamente, con i loro contratti e resource audience originali. Se si seleziona l'app unificata, essa non serve contemporaneamente `/mcp/account`; il cambio è esplicito, non un fallback. L'helper privato `simmer-master-setup --template TORONTO_UNIFIED_READ` prepara la configurazione opt-in; vedere [la guida](PRODUCT_SETUP_TORONTO_READONLY.md#7-un-solo-connettore-toronto-opt-in). Il deployment richiede un collaudo e autorizzazione separati.

## Permessi

La risorsa può esporre quattro scope distinti:

| Scope | Superficie |
| --- | --- |
| `toronto:catalog:read` | 12 GET del catalogo, oppure 16 tool con discovery D1 esplicita |
| `toronto:market:read` | 4 GET di mercato aggiuntive, richiede anche catalogo |
| `toronto:account:read` | 8 GET del solo conto Toronto pinning proxy, indipendente dal catalogo |
| `toronto:orders:read` | 4 GET di ordini esistenti, richiede anche conto |

Gli otto insiemi validi non vuoti sono combinazioni dei livelli catalogo assente/base/base+mercato e conto assente/base/base+ordini. Nessun permesso viene derivato automaticamente da un altro. Le liste sono ordinate deterministicamente e ogni chiamata usa soltanto il dispatcher del set esatto verificato; nomi sconosciuti, collisioni, regole non read-only o registri incoerenti sono rifiutati. Un token già valido per catalogo non ottiene nuovi privilegi semplicemente aggiornando gli strumenti. Il token è rivalidato dopo l'attesa serializzata, con risorsa, issuer, subject, scadenza, audience esatta e scope espliciti non duplicati. Scope sconosciuti, incluso OIDC opzionale non dichiarato, vengono rifiutati da questa modalità; la compatibilità della configurazione reale OAuth e gli eventuali scope aggiuntivi richiedono un distinto collaudo. Il challenge iniziale conserva lo scope catalogo legacy; non è una concessione di altri scope. Nessuna cache pubblica; il bearer è separato dal provider e non può essere inserito nel corpo della richiesta.

Le GET riusano allowlist e binding Toronto, guardie sul segreto, rate gate condiviso, verifica chain per catalogo/mercato e verifica del proxy owner per conto e ordini. Non esiste un selettore conto/provider proveniente dal client. Non si aggiungono endpoint mutativi, firma, ordini, trasferimenti o fondi. Non si modificano credenziali. LIVE OFF, budget reale €0.

## Evidenze e lacune

Test locali con fixture isolate: SDK precedente negoziato e protocollo moderno, otto insiemi di scope, liste separate e combinate, letture sintetiche, rifiuto dopo riduzione/revoca/scadenza, isolamento audience/subject/proxy e token nei parametri, collisioni, compatibilità dei descrittori legacy. Una configurazione OAuth vera, aggiornamento strumenti sul plugin esistente, lettura conto da ChatGPT e Claude, persistenza delle autorizzazioni e comportamento H24 devono essere dimostrati separatamente. Non sono certificati da questa tranche. Non modificare la configurazione sul VPS né aprire porte pubbliche per questo lavoro. HRM-05/Q1/Q5 e verifica congiunta delle risorse restano distinti; nessun incremento del contatore delle unità per questa tranche.
