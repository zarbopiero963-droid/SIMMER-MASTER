# Punteggio del calcio su Kalshi: ordine casa-trasferta e formati

Letture pubbliche del 28/12/2026, 19:15–19:58 UTC, da `external-api.kalshi.com/trade-api/v2`, senza credenziali, dalla VPS.

## Ordine casa-trasferta

Confronto tra `home_same_game_score`-`away_same_game_score` di `GET /live_data/milestone/{id}` e il mercato liquidato
di `GET /events/{evento}`. La casa è la squadra scritta per prima nel titolo della partita.

- Campione: 260 partite di tipo `soccer_tournament_multi_leg`, iniziate tra il 19 e il 20 dicembre, 46 competizioni.
- **230 su 230** concordano: 170 vittorie e 60 pareggi. In tutte le vittorie anche `winner` (`home`/`away`) concorda.
- Escluse 30: 19 hanno solo il mercato «passa il turno», 9 non hanno dati di gioco (404), 2 non hanno un esito unico.

La tabella riga per riga resta sulla VPS (`ha.csv`, SHA-256
`07817abf76e1326e0c49f1887f7f4296db7f5d06f0b236f96e606aae4890024e`): qui c'è solo il riepilogo.

## Formati visti

| Momento | `status` | `half` | `time` | `widget_status` | `winner` |
|---|---|---|---|---|---|
| Prima | `not_started` | vuoto | vuoto | `none` | vuoto |
| In corso | `live` | `1st`, `Halftime`, `2nd` | `82'`, `45+1'`, `90+3'`, `93'` | `live` | vuoto |
| Finita | `closed` | `FT` | vuoto o `93'` | `finished` | vuoto, poi `home` o `away` |

- Il recupero è scritto in due modi secondo la fonte: `90+3'` oppure `93'`. Per il programma il minuto è sconosciuto in entrambi.
- `show_penalties` è `true` nelle partite decise ai rigori viste.
- Nessuna ora del dato pubblicata. `last_frame_ts` e `seq_id` ci sono solo per alcune fonti.
- `GET /live_data/events/{evento}` risponde 404 per il calcio.
- Non visto: che cosa pubblica durante supplementari e rigori; un dato con `live_data_delayed` o squadre invertite.
