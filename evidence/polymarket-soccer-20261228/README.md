# Punteggio del calcio su Polymarket: ordine casa-trasferta e periodi

Lettura pubblica del 28/12/2026, verso le 19:07 UTC, di `gamma-api.polymarket.com/events` (`tag_slug=soccer`), senza credenziali.

- `HOME_AWAY.csv`: tutte le 162 partite concluse, tra i 1.200 eventi più recenti, con un punteggio e un solo esito
  vincente nel mercato sul risultato. In **162 su 162** il vincitore ufficiale corrisponde a `gol casa-gol trasferta`,
  con la casa scritta per prima nel titolo: 117 vittorie e 45 pareggi, 23 competizioni.
- Periodi visti: `1H`, `HT`, `2H` a partita in corso (20 eventi, 4 partite); `VFT` e `POST` a partita non in corso.
  Nell'intervallo `elapsed` è vuoto.
- Non visto: che cosa pubblica il provider durante supplementari e rigori.
