# R24 · Confine MCP privato (qualificazione locale)

[SM-DEC-0011 e sequenza](../../roadmap/UNIVERSAL_PORTABILITY.md) · [F09](../../MASTER_GAP_REGISTER_FOLLOWUP.md#master-gap-register--follow-up-funzionale).

Il profilo canonico HTTPS conserva un'audience esplicita, distinta
dall'ASGI in loopback. Non accetta Host/Origin esterni, cookie o sessioni,
non installa un listener pubblico, e non determina l'identità da header
inoltrati. L'introspezione conferma issuer/subject/audience/scadenza e
simmer:read a ogni richiesta, senza cache del successo; qui è una fixture.
La revoca impedisce nuove richieste: non annulla un handler già in corso.
Discovery e invocazione nel profilo canonico espongono solo sm_get_health.
SIM e LIVE non vengono raggiunti; STDIO e profilo locale restano distinti.

Limiti a memoria costante e con tetto configurabile (bucket di ammissione
prima dell'introspezione, poi bucket condiviso dall'unico grant configurato).
Una richiesta rifiutata prima dell'introspezione non consuma il bucket
del grant. 429 indica quando ritentare. I budget sono per listener,
non per valore del bearer o IP, e si azzerano al riavvio: il deploy
multi-worker richiede ancora un budget condiviso o un vincolo single-worker.
Le risposte ASGI canoniche riportano un X-Request-ID deciso dal server;
gli ID JSON-RPC del client non vengono sovrascritti. Per tool/call lo stesso
ID alimenta il risultato e, solo se esiste un provider attivo autorizzato,
la ricevuta già prevista. Nessun bearer nel contesto o nella ricevuta.

I test R24 esercitano HTTP e TLS su loopback, con certificato effimero
validato dal client, rifiuto di certificato non fidato e nessuna fiducia
negli header proxy. L'ASGI richiede HTTPS in modalità diretta e continua
a non configurare né avviare un listener pubblico. Il burst autenticato
di 24 mantiene compatibili tre cicli MCP ravvicinati: il primo tentativo
CI, con burst di 12, aveva restituito 429 nel test R20 preservato.
TLS distribuito, identità dell'operatore, revoca da un issuer reale, profili
dei client, connettori/tunnel, no-dispatch sotto provider autentico e privacy
dell'hosting richiedono qualifica separata. Questo non è un deploy e non
certifica ChatGPT o OpenClaw. F09 resta aperta, HRM-05 OPEN/NOT_RUN,
collaudi autentici 0/24, LIVE OFF.
