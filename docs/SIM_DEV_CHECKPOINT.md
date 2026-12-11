# Coda di sviluppo e checkpoint della PR #90

Questa coda non esegue nulla da sola. Le routine di sviluppo possono riprendere la prima voce reversibile e non bloccata usando checkout isolato, prove offline e revisione indipendente. Non sono routine di trading. PR #90 unica PR operativa; #88 è il riferimento di governo.

## Ripresa senza doppioni

1. Rileggere head, stato, CI e ultimo checkpoint ufficiale della PR #90. Se c'è già una tranche in revisione o se l'head cambia, non sovrapporre scritture: riprendere sull'head pubblicato dopo la verifica.
2. Scegliere una sola modifica atomica e reversibile; usare fixture di scrittura, SDK/MCP fissati e un workspace separato, senza collegare credenziali reali per le prove offline. Nessun avvio di runner potenzialmente esecutivi.
3. Prima della pubblicazione: confrontare tree locale/remoto, risultati mirati e revisione indipendente. Aggiornare solo con fast-forward condizionato allo SHA verificato, mai forzare, mai aprire una seconda PR o aggiornare master direttamente.
4. Registrare diff, SHA, test, regressioni, eventuali limiti o stop e CI sullo stesso SHA. Se una fase è bloccata, non ripeterla senza evidenza nuova: prendere un'attività indipendente.
5. Fermarsi su richiesta del proprietario, chiusura della PR oppure esaurimento delle attività compatibili. Nessuna promozione HARD REAL senza evidenze richieste.

| Ordine | Tranche | Condizione di chiusura |
| --- | --- | --- |
| 1 | G21, riconciliazione SIM | Verifica correlazione ordine/gamba e saldi/quote esatti su fixture; distinguere timeout, partial, missing e duplicato. Nessuna compatibilità batch senza contratto di idempotenza e prove per gamba. |
| 2 | G19/G20, letture native verificabili | Verificare le query, campo venue/identità e assenza di effetti. Wallet/redeem esecutivi non autorizzati; mantenere la revisione locale distinta. |
| 3 | G22/G23, ripresa e checkpoint | Testare restart e dedup delle fixture; nessuna attivazione di webhook esterni o collector. |
| 4 | G24, parità ingressi | Verificare configurazione esplicita e CLI/STDIO/HTTP dove autorizzati; evitare nuovi gateway equivalenti. |

**Checkpoint corrente:** matrice 24/24 disponibile; GET posizioni SIM delegata all’SDK nel profilo già opt-in; policy HTTPS di G22 valutata una sola volta su filtri già analizzati. Non certifica la scrittura SIM o la continuità H24. Nessun ordine, pausa invariata, LIVE OFF, piano Free, budget €0 e FUTODDS separato.
