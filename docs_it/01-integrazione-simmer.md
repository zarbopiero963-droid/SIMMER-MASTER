# Guida italiana — contratti di integrazione e prove

Questa è una guida originale per leggere le superfici di Simmer, non una traduzione integrale del materiale del fornitore. Le fonti appartengono ai loro titolari; una licenza del codice non vale automaticamente per tutte le pagine.

## Come scegliere il canale

- **REST:** consultare la [specifica OpenAPI](https://docs.simmer.markets/openapi.json) per parametri e risposta, poi la [guida API](https://docs.simmer.markets/api/overview) per autenticazione, accessi e quote. Due endpoint con nomi simili possono avere campi e costi diversi.
- **SDK Python:** controllare firma e valori predefiniti nella versione fissata di [simmer-sdk](https://github.com/SpartanLabsXyz/simmer-sdk), non soltanto negli esempi. In lettura usare un client senza materiale wallet e un perimetro di rete limitato.
- **MCP ufficiale:** il [riferimento](https://docs.simmer.markets/plugins/mcp-tools) distingue consultazione pubblica e funzioni legate a chiave/piano. Un client che scopre il tool non conferma che lo possa utilizzare, né che esponga tutte le opzioni REST.
- **Webhooks ed eventi:** un [webhook](https://docs.simmer.markets/api-reference/sdk-webhooks/create-webhook) avvisa, non certifica un fill. Non è stato identificato un contratto WebSocket pubblico Simmer nell'indice verificato: il futuro feed del progetto va dichiarato come interno, con fonte e modalità di acquisizione riconoscibili.

## Cosa significa “verificato”

Un dry-run reale parla col servizio ma non movimenta il saldo; un replay parla con dati o ledger locali. Per provare un'operazione **SIM effettiva** serve un account virtuale autorizzato, rischio e budget espliciti, osservazione prima/dopo e riconciliazione indipendente di posizione, quantità e saldo. Un ordine accettato, un evento in arrivo o una risposta 200 non bastano. Se cade la connessione dopo l'invio, prima si rileggono gli esiti e solo dopo si decide come riprendere: reinviare alla cieca può duplicare l'azione.

Se manca l'autorizzazione, si indica `BLOCKED_AUTHORIZATION`; se manca un piano verificato, `BLOCKED_PLAN`; se non esiste un contratto pubblico sufficiente o il comportamento nativo resta ambiguo, `BLOCKED_PROVIDER_CONTRACT`. Nessuno dei tre equivale a un test superato. Costi e quote vanno letti dalla [FAQ](https://docs.simmer.markets/faq) e confermati, quando autorizzato, per la chiave e rotta effettive.
