# HRM-05 · Prerequisiti ChatGPT, non un test

SHA del perimetro: 5f618579e6e2670e592dca27076f9e8cb75700db. Fonte ufficiale
OpenAI: [Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt),
consultata 2026-12-04.

La configurazione del server personalizzato è dal web, non dall'app mobile.
Il supporto completo documentato è per workspace Business ed Enterprise/Edu
con i permessi previsti; Pro è indicato per connessioni con scope di
lettura/fetch. Non inferire da questi piani l'accesso di un account specifico,
né dal collaudo Python in locale la compatibilità ChatGPT. Plus non è elencato
come configurazione supportata in questa fonte. Confermare piano, workspace,
ruolo e possibilità reale prima di usare HRM-05; non acquistare né cambiare
piano. Se non verificabile in modo autorizzato, registrare il blocco concreto.
HRM-05 è NOT_RUN. I test HRM-19/20 di autonomia senza client non dipendono
dalla connessione ChatGPT e restano NOT_RUN separatamente.

## Decisione del proprietario, 21 dicembre 2026

[Conferma registrata in #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7909686131): l'account ChatGPT Plus del proprietario ha già aggiunto e usa Agent37 MCP. Stato dell'account: **OWNER_CONFIRMED**. Il piano Plus non è un impedimento per questo account; non chiedere una nuova conferma e non estendere il risultato ad altri account o a SIMMER-MASTER. La nota storica sopra descrive la fonte consultata nel 2026-12-04 e non prevale su questa evidenza specifica.

| Client / superficie | Abilitazione account | Collegamento SIMMER-MASTER | Uso da smartphone |
|---|---|---|---|
| ChatGPT web (Plus del proprietario) | OWNER_CONFIRMED, Agent37 MCP in uso | NOT_RUN | NOT_RUN; distinto dalla configurazione web |
| Claude web (stessa priorità) | Da verificare per l'account; [istruzioni ufficiali](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | NOT_RUN | NOT_RUN; distinto dalla configurazione web |

Per ciascun client registrare separatamente: issuer e risorsa, OAuth/discovery, scopes, `tools/list`, `tools/call` in sola lettura, revoca, scadenza, riconnessione, persistenza dopo riavvio e comportamento mobile. Lo stato complessivo HRM-05/U17 resta NOT_RUN. Nessuna esposizione prima dell'approvazione della configurazione finale; non richiedere un upgrade per il solo fatto che l'account è Plus.
