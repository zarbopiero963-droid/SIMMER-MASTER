# CW-MC1 — controllo dalla fonte canonica #88 PR-01–13

Le sezioni del corpo della [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) sono state confrontate con la [matrice dei requisiti](V3_MASTER_CONTROL_REQUIREMENTS_CROSSWALK.csv). Il [raccordo per scheda](MC88_01_13_REVERSE_TRACE.csv) indica le clausole originali di implementazione e accettazione (numero di riga relativo alla sezione), non usa le V3 omonime come sostituto. Quattro requisiti sono resi più puntuali nel registro principale.

- **01–04:** negativo pin/hash a parte, nessun ID orfano o duplicato, prova tracciabile sullo SHA e ruoli distinti. SAFE-SDK-INIT su #88 PR-04 e PR-12 riguarda letture senza effetti e divieto di consumo automatico di alert/uscite all’avvio, non il successo di una chiamata al costruttore generico.
- **05–06:** ripresa con ancora dopo arresto, total drift e tassonomia sono test distinti; percorso SIM locale distinto dal catalogo generico. Le ricevute storiche #87 sono campioni, incluse le quantità riportate per storico, book e restore, non certificazione di completezza, fuso/saldo, parità SDK o H24.
- **07–08:** storico portafoglio virtuale non qualifica wallet o nuovi metodi. Null/assente/zero, scadenze e filtro SDK incompleto sono requisiti di confronto indipendenti.
- **09–13:** batch/cancel/idempotenza hanno vincoli per venue e modalità; nessun PASS da preview. Cashout, payout e riscatto non sono equivalenti. Per dutching tenere conto di quote/fee/slippage e parziali, con perdita resa esplicita; per SL/TP distinguere monitor locali, provider e impostazioni. Backtest deterministico e fonte/time non sono prova di esecuzione.

Nessun test rieseguito. Prossimo: PR-14–26 lato #88, controllo delle decisioni successive e revisione.
