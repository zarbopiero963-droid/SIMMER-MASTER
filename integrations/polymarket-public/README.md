# Letture pubbliche Polymarket (Node)

Solo dati pubblici: nessuna credenziale, nessun ordine. Vengono dal ponte chat, rimosso con
il provider Simmer. Per il PAPER e l'MCP si usano i moduli Python; questi restano come
strumento separato.

```sh
node integrations/polymarket-public/cli.mjs commands
node integrations/polymarket-public/cli.mjs fixtures '{"home":"Como","away":"Bologna","date":"2026-12-12"}'
node integrations/polymarket-public/cli.mjs event '{"slug":"sea-com-bol-2026-12-12"}'
node integrations/polymarket-public/cli.mjs market '{"gamma_market_id":"7584715"}'
```

- `event` accetta `slug` o `event_id`; `market` accetta `slug` del mercato o `gamma_market_id`.
- `fixtures` controlla entrambe le squadre e la data d'inizio nel fuso `timezone`
  (predefinito `Europe/Rome`); `next_page` continua la ricerca.
- I prezzi di Gamma sono indicativi, non quote eseguibili.
- Una lettura si ritenta una sola volta, e solo per 502/503/504 o errori di rete noti.

## Flusso pubblico

`public-stream.mjs collect` apre i canali pubblici Market e Sports; `stream-supervisor.mjs` lo
riavvia e annota la continuità circa una volta al minuto. `watch` sostituisce l'elenco locale
di `tokens` e `game_ids`; `status`, `snapshot`, `history` e `continuity` leggono la cache.

- La cartella privata resta `~/.simmer-chat-readonly/public-stream-v1`, per ritrovare una
  cache già esistente. Va creata con permessi 0700 e il servizio va avviato con un `flock` esclusivo.
- `cache_stale` non è l'età della quota: usare insieme `fresh` e `book_synchronized`.
- Una giornata di osservazioni al minuto non prova la completezza dei dati.
- `apparent_source_lag_ms` dipende anche dagli orologi.
- Aggiornamenti nello stesso millisecondo: [PUBLIC_STREAM_REPLAY.md](PUBLIC_STREAM_REPLAY.md).
