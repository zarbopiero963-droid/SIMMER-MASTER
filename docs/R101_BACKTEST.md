# R101-BACKTEST — replay locale qualificabile (U14 / #101 / #113 M13)

L'API Python locale `simmer_master.replay.qualification.qualify(raw, folder=...)`
produce un log JSON serializzabile per confrontare un nastro datato con un esito
atteso fissato prima dell'esecuzione. Il chiamante conserva il manifest originale
e il log come artefatti; il motore non modifica il ledger o il filesystem.
Il risultato riporta digest del nastro, manifest e confronto, modello,
intervallo, atteso, osservato e campi divergenti. L'hash lega le evidenze ma
non prova la data in cui qualcuno ha scritto l'atteso: conservarlo in un
commit precedente alla prova. Non c'è certificazione del provider.

Il manifest JSON v1 richiede `version` (1), `tape_sha256` (64 esadecimali
minuscoli), `start_epoch_s`, `end_epoch_s` (esclusivo), `fee_bps`,
`slippage_bps` e `expected`. Il percorso locale è scelto dal chiamante
fidato, mai dal manifest. Nastro: formato v1 già supportato dal replay.
L'atteso comprende `outcomes` ([indice, stato, timestamp, prezzo, quote,
commissione]), `positions` ([mercato, quote]), `ending_cash_micros`,
`open_mark_micros`, `fees_micros`, `slippage_micros`,
`gross_pnl_micros` e `net_pnl_micros`.

Si riusa il matcher storico a segnali fissi: prima quotazione strettamente
successiva al segnale e non oltre il suo deadline; nessun dato esterno alla
finestra; parità d'orario tra esecuzioni risolta per indice del segnale.
Capienza per lato e quotazione, solo esecuzioni integrali nel modello.
Il bid finale disponibile nella finestra valorizza le posizioni aperte, non
chiude l'inventario. Nessuna risoluzione inventata. Senza copertura di almeno
una quotazione per mercato nel periodo, il confronto rifiuta l'input.

Prezzi e contabilità in integer micro-unità, quantità intere. Slippage avverso
in bps del prezzo, arrotondato verso l'alto, limitato a [0, 1000000]; il prezzo
nullo non è negoziabile. Commissione arrotondata per esecuzione all'intero
superiore sul controvalore effettivo. Il costo slippage misura la differenza
rispetto alla stessa quotazione sulle sole quantità eseguite. P&L lordo
include lo slippage ma non le commissioni; netto = cassa finale + mark −
cassa iniziale. Il report v1 precedente e gli strumenti MCP esistenti non
cambiano. Nessun nuovo collegamento MCP, provider, strategia attiva, scheduler,
credenziale o rete; BACKTEST/OFFLINE non è PAPER operativo, SIM, DEMO o LIVE.

Segnali non eseguiti con deadline fuori finestra sono `censored`, non
`expired`. Le valorizzazioni aperte riportano il timestamp della quotazione
effettivamente utilizzata in `marks`: sono mark teorici, non valori di
liquidazione. Un chiamante fidato può restringere la finestra con la stessa
`OperatorPolicy` degli esperimenti locali, in `replay/replay.compare`.
