# Trasporto ordini SIM del provider: qualifica e attivazione

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Questo percorso riguarda il saldo virtuale nativo di Simmer, non una simulazione locale né un ordine LIVE. Il trasporto di fixture rimane separato. L'avvio standard non abilita la scrittura. Il profilo proprietario STDIO opt-in ha un percorso provider condizionale; il listener HTTP non lo espone. Vedi la [direttiva nativa](SIM_NATIVE_ARCHITECTURE.md). Non si può abilitarlo con una variabile d'ambiente, una chiave generica, un valore `real_trading_enabled` o un risultato `dry_run`.

## Contratto di invio

- Origine HTTPS ufficiale e percorso fisso `POST /api/sdk/trade`. La venue è sempre il valore letterale `sim`; non ci sono wallet, firme, redirect, fallback, reinvii o costruzione del client SDK.
- BUY usa un importo virtuale esplicito, SELL un numero di quote. Una vendita per quantità consente di chiudere una parte; la chiusura totale deve usare solo la quantità effettiva della posizione SIM.
- Identificativo idempotente deterministico e claim durevole prima del dispatch. Un errore dopo il claim lascia l'esito incerto: interrogare il registro in sola lettura, senza reinviare e senza dedurre il rifiuto dall'assenza di righe.
- Attesa della risposta: 30 s, come indica la [guida del provider](../docs_acquired/Errors___Troubleshooting.md) per i trade. Il 28/12 il provider ha impiegato circa 7 s solo per registrare un BUY; con la precedente attesa di 10 s l'esito risultava incerto pur essendo eseguito. L'errore di un esito incerto porta il motivo (`cause`): un codice fisso e, per una risposta non compresa, il nome del campo; mai il suo contenuto. Oggi lo registra soltanto l'evidenza della certificazione: journal e server MCP non lo conservano.
- Le quote vendute si confrontano come numeri JSON in doppia precisione: una diversa ultima cifra dello stesso numero non è una vendita maggiore.
- Non attribuire al saldo virtuale una commissione non osservata, neanche se la guida descrive SIM senza commissioni. Non adottare prezzo post-trade come prezzo di esecuzione. La riconciliazione richiede un legame univoco fra richiesta, operazione, trade, agente e posizione, e controlli indipendenti sulle variazioni di saldo e quote.
- Il parser verifica i campi effettivamente ricevuti. Un campo assente o ambiguo non va ricostruito dal payload in uscita. Le schede archiviate per [Trade](../docs_acquired/Trade.md) e [Get Trades](../docs_acquired/Get_Trades.md) non specificano uno schema JSON per HTTP 200: la forma delle risposte reali e il riscontro contabile restano da qualificare.

## Criteri prima della prima scrittura

1. Confermare in modo autorevole che BUY e SELL virtuali su Free sono disponibili con la pausa invariata e mai instradati a venue reali (risposta di Simmer Support del 15/12/2026, registrata in #88: la pausa non si applica a SIM; il flag reale è `sdk_real_trading_enabled`, che il preflight esige `false` — vedi [PR-A](PR_A_SIM_LIVE_HARD_BLOCK.md)); verificare che la garanzia copra l'identità e i permessi utilizzati. Non usare l'assenza di saldo reale come controllo.
2. Collegare il meccanismo qualificato senza introdurre opzioni di bypass; verificare isolamento, attivazione, SDK/avvio, timeout, riavvio e assenza di replay sullo SHA esatto sottoposto a revisione.
3. Solo dopo, registrare saldo e posizione iniziali, aprire al minimo consentito, leggere ID e registro SIM delimitato, chiudere parzialmente se supportato e poi interamente, verificare residuo zero e riconciliare saldo, commissioni e P&L. Se la risposta è incerta, fermarsi e riconciliare in sola lettura.

Riferimenti di implementazione: [Python SDK 0.27.3](https://github.com/SpartanLabsXyz/simmer-sdk/blob/f973118b5931bc8f2f38a4972fba5375bb25508b/simmer_sdk/client.py#L2869-L3158), [MCP 3.5.13](https://github.com/SpartanLabsXyz/simmer-sdk/blob/fe049c2a6318bac4bbe36265cf4d05936d0d3c25/mcp/src/trade-primitives.ts#L22-L145), [analisi del percorso precedente](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/87#issuecomment-7599424679).

Test sintetici e collaudo operativo sono due registri distinti. Non promuovere HRM-11/13 finché il ciclo virtuale non produce ricevute autentiche e revisione indipendente.
