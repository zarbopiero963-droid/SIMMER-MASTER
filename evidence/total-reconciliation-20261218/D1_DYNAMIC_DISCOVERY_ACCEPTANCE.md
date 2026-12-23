# D1 — discovery dinamica · accettazione candidata
Solo letture Toronto, STDIO opt-in. Non estende #144 remoto, A1 conto, HRM-05, R1 o trading. Nessun fallback, chiave nei risultati, nuovi permessi o scrittura. Trasporti e profilo scelti dal bootstrap fidato e dalla registry esistente. `NOT_PROBED` nel manifesto significa capacità registrata, non entitlement o telemetria di disponibilità; l'osservazione puntuale non rappresenta lo stato generale del provider.

| Percorso | Contratto e accettazione |
|---|---|
| Manifesto effettivo | `sm_sx_toronto_discovery_capabilities` espone i GET V3 leggibili dalla registry con parametri, scope e fonte; non sonda il provider e non espone host/account. Prova pubblica wire su `3361484`: 14 tool complessivi, 12 GET V3 nel manifesto, negativi permessi/argomenti. La lista è cambiata nel profilo opt-in; non ereditare i conteggi come certificazione del candidato. |
| Contesto sport/leghe/eventi | [GET fixture](https://docs.sx.bet/api-reference/get-fixture-active) non ha cursore upstream. Un GET, snapshot locale, tutte le righe validate prima di servire una pagina, continuazione ripetibile, età/freschezza/TTL espliciti. [Prova su aa14af5](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/154#issuecomment-7920329827): 33 sport, 17 leghe filtrate, 160 eventi distinti in due pagine. |
| Mercati con cursore ufficiale | [GET mercati](https://docs.sx.bet/api-reference/get-markets-active): `nextKey` rimane privato e si trasmette solo come `paginationKey` con filtri fissi, 100 righe massimo per GET, fino a quattro richieste per batch. Passare al batch successivo tramite cursore locale. Rifiuto filtri incompatibili, parent errato e ripetizioni anche per hash esadecimale equivalente, ID nativo intatto; linee decimali esatte, mancanti/null non sostituiti da zero. Replay etichettato e non atomico, non passa per una nuova lettura. [Primo smoke](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/154#issuecomment-7920504533): due batch locali su `21646fe` e sei mercati distinti, non catalogo esaustivo. I limiti risorsa/scadenza sono parzialità esplicite, mai successo. |
| Stato puntuale e book | [Find markets](https://docs.sx.bet/api-reference/get-markets-find) con hash esatto separa risposta senza riga, sospensione esplicita, negato, indisponibile o risposta non valida. Un find senza record non è prova di cancellazione. `sm_sx_toronto_observe_market` non accede al book privo di scope. Con scope già legato, solo GET; book vuoto valido distinto da stale, assente, errore o permesso negato. Un collector già vincolato a un mercato non innesca fallback di rete verso altri mercati. Nessuna osservazione indica orderabilità. Tempo di osservazione locale non prova che il provider abbia aggiornato il book alla stessa ora. |
| Confini e disponibilità | Adapter sintetici Toronto/Demo con ID coincidente, registry neutrale e nessun fallback su errore o LIVE non associato. Clock regressivo blocca scan, cursor o campione obsoleto non diventano dati freschi. I dati restituiti dal provider non vengono eseguiti né usati come istruzioni. Le fixture sono prove offline e non OAuth/client remoto. |

**Da chiudere:** evidenza di sola lettura sul candidato esatto conclusivo; CI su SHA; revisione indipendente integrale; controllo post-merge. Connettore remoto ChatGPT/Claude, quote private di conto, strategie, attivazione, liquidità continuativa e H24 restano prove separate. LIVE OFF, mainnet trading OFF, €0.

## Correzione identità evento mercato Toronto (23/12/2026)

Le fonti ufficiali aggiornate [Markets](https://docs.sx.bet/developers/markets-and-events)
e [Active markets](https://docs.sx.bet/api-reference/get-markets-active)
documentano `sportXeventId` nel Market V3 (lettera e minuscola), con filtro
`eventId` contenente l'identificativo completo. La proiezione D1 preesistente
selezionava soltanto la variante `sportXEventId`: usando il campo
documentato, la risposta poteva perdere l'associazione o essere rifiutata
dal filtro parent. I test RED su risposta conforme alla documentazione e
MCP unificato loopback riproducono il difetto. Nel controllo autentico del
23/12 ([#115](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7992677367))
non è stata convalidata una coppia mercato/evento nella selezione campione;
il payload grezzo non è stato conservato, per cui non si attribuisce con
certezza quell'esito a questo difetto.

D1 conserva il campo normalizzato esistente `sportXEventId`, accetta il
campo ufficiale `sportXeventId` e la variante storica soltanto se valida e
univoca. Alias discordanti o invalidi bloccano la pagina; nessuna scelta
silenziosa. Un campo mancante non viene ricostruito; con filtro evento non
si ammette una riga senza l'identità esatta. La lettura nativa mantiene
inalterati i campi del provider; nessuna modifica a REST/schema pubblico,
altri ambienti, credenziali, scope o operazioni. Verifiche offline e
successivo smoke di sola lettura restano distinti, nessuna attestazione
WebSocket/H24 o nuovo requisito della roadmap.
