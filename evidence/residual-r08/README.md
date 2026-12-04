# R08 — Ordini, batch e cancellazioni, solo fixture
Baseline: 24ad3c2e92d7784b1db207259661cc881501f494. Fonte archivio: docs_acquired/Batch_Trades.md e Trade.md. Non si presume atomicità, disponibilità del piano o equivalenza tra stato locale e provider.
- Validazione piani batch e associazione univoca chiave/gamba/mercato. Una preview non può diventare prova di un eseguito. Reiezione, esecuzione parziale, piena e stato sconosciuto sono distinti; una ricevuta o una risposta mancante non è un fill.
- Il fixture misura BUY in SIM spesi e SELL in shares, con quantità positive esatte e vincoli per gamba. Ricevute duplicate o contraddittorie sono respinte.
- Verificati FAK/FOK/GTC/GTD locali, revisione stantia, cancellazione del solo residuo con conservazione del già eseguito, replay e riapertura. Le cancellazioni globali rimangono negate; MCP non acquisisce un writer.
- Test autentici batch/cancel e parità provider NOT_RUN, autorizzazione SIM non concessa. Nessuna chiamata Simmer, nessun invio, nessuna spesa, LIVE OFF.
