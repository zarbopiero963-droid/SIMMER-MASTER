# Public book equal-timestamp replay protection

Polymarket documenta il [frame Market](https://docs.polymarket.com/market-data/realtime-data#market-stream) con timestamp e hash opaco, ma non un cursore monotono di replay. Non si presume quindi ordinamento completo fra due frame nello stesso millisecondo.

Il collector tiene al massimo 256 osservazioni per token nel solo millisecondo più recente della connessione, incluso lo snapshot quando presente. Un aggiornamento ripetuto e ancora identico allo stato è idempotente; un aggiornamento nuovo nello stesso millisecondo può essere legittimo e viene applicato. Un payload già visto che cambierebbe la quantità rende il book non sincronizzato: conserva l’ultimo stato precedente ma non lo indica come fresco. Anche uno snapshot conflittuale con i delta già osservati nello stesso millisecondo viene trattato come ambiguo. Se la finestra si satura, chiude senza scartare silenziosamente le osservazioni precedenti.

Dopo un’ambiguità viene richiesto un checkpoint appena possibile e il canale Market si riconnette con il backoff esistente. I delta non possono ripristinare il book; serve un nuovo snapshot completo, non più vecchio dell’ultimo timestamp osservato. Sono possibili gap e non viene ricostruito lo storico perso. I fingerprint non vengono scritti nel checkpoint. Il checkpoint conserva soltanto, per i token configurati, il più recente timestamp ammissibile, inclusi i delta validi che non cambiano quantità. Dopo riavvio è necessario un nuovo snapshot almeno di quel timestamp. Il primo avvio su un checkpoint precedente recupera solo il timestamp disponibile del book salvato. Un book marcato ambiguo è escluso dalla risposta snapshot; si espongono solo lo stato e i metadati diagnostici. Nessun feed aggiuntivo, nessuna credenziale, ordine o richiesta Simmer.

```sh
node --test integrations/polymarket-public/public-stream.test.mjs integrations/polymarket-public/public-stream-replay.test.mjs
```
