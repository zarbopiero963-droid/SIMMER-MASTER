# R04 · Import: contratti e deduplicazione, senza mutazioni

Base `12eba21ae181c219f81ac4fe1ac3ce9aa534b82f`, prerequisito R03. Requisito G-IMPORT-NATIVE. Tre bozze di contratto POST verificabili, senza dispatcher HTTP o tool di scrittura MCP. Il riferimento locale è un record di revisione, non un permesso d'importazione né una promessa di idempotenza provider.

| Operazione | Bozza esatta | Fonte e limiti |
|---|---|---|
| Polymarket | POST /api/sdk/markets/import con polymarket_url, shared=false, market_ids espliciti | Import_Market.md e OpenAPI. Il pin SDK 0.27.3 ignora sandbox e non invia shared=false; non usarlo per una mutazione privata. Nessuna espansione implicita a tutti gli esiti. |
| Kalshi mercato | POST /api/sdk/markets/import/kalshi con kalshi_url/ticker | Import_Kalshi_Market.md, Trading_Venues.md. Tracking pubblico descritto dal provider, non un'operazione privata SIM. |
| Kalshi evento | POST /api/sdk/markets/import/kalshi/event con event_ticker | Solo sorgente esatto `SimmerClient.import_kalshi_event` di SDK 0.27.3. Assente dall'OpenAPI congelato; nessun controllo di duplicazione documentato a livello evento, nessun fallback a mercato singolo. |

**Confini.** Una lettura importabile non equivale a importazione. `GET /api/sdk/markets/check` verifica l'ID esatto con il pin confermato e senza consumare quota di import, secondo Check_Market_Exists.md. Per Polymarket ogni condition ID è verificato separatamente, ma questo non prova l'appartenenza degli esiti all'URL. Per Kalshi si distinguono ticker mercato ed evento. Identità e intento normalizzato isolano i record nel journal, e alias, concorrenza e riavvio non creano un secondo record. Esito incerto o incoerente interrompe la revisione, senza retry, pagamento, link di fallback o import alternativo. `NO_DISPATCH` è distinto da `ALREADY_PRESENT`, che descrive solo la lettura; `ABSENCE_OBSERVED_NOT_AUTHORIZED` non equivale a `IMPORTABLE`.

**Quote e piani.** API_Overview.md documenta 6/18/60 al minuto e 10/100/250 giornalieri (Free/Pro/Elite); Import_Market.md riporta 10/min e 10/giorno, Import_Kalshi_Market.md 10/min e 10/giorno (50 Pro), in conflitto con Trading_Venues.md per la quota Pro Kalshi. Il costo di overflow descritto è USD 0,005/import; nessun uso del ramo x402 e nessuna quota dell'account attestata. Il codice non concede permessi o richieste in base a questi numeri. La validazione autentica dipende da autorizzazione, contratto senza effetti pubblici o finanziari e quota verificata; non è stata tentata.

**Gate.** Software: test di contratto, isolamento, GET esatti, canonicalizzazione, due pin distinti, riapertura/concorrenza del journal, errore d'identità, 402/429/timeout, nessun POST dalla policy. Autentico: NOT_RUN / BLOCKED_AUTHORIZATION, evento anche BLOCKED_PROVIDER_CONTRACT. R05 dovrà preservare l'isolamento nel journal. Rollback: non invocare il componente Python; nessun servizio, installazione o dipendenza runtime da ripristinare.
