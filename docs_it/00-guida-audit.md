# Guida italiana alla documentazione Simmer

Prima scheda redazionale della traduzione progressiva. È una sintesi originale, non la riproduzione integrale della documentazione del fornitore. Revisione riferita alle versioni nell'audit. Per default, enum e struttura dei campi fa fede la fonte indicata, ma le discrepanze tra superfici restano aperte finché non verificate.

## Dove iniziare

1. [Indice ufficiale](https://docs.simmer.markets/llms.txt) per la mappa dei contenuti, poi [OpenAPI](https://docs.simmer.markets/openapi.json) per parametri, schemi e risposte.
2. [Panoramica REST](https://docs.simmer.markets/api/overview) per autenticazione, quote ed errori. La quota effettiva non si deduce dal nome del piano o dalla semplice presenza di un tool.
3. [SDK Python](https://docs.simmer.markets/sdk/overview) e [tool MCP](https://docs.simmer.markets/plugins/mcp-tools) per capire differenze di copertura, campi ed esecuzione. Non sono specchi uno a uno di REST.
4. [Mercati e venue](https://docs.simmer.markets/venues) e [guida ordini](https://docs.simmer.markets/trading-guide) per distinguere meccaniche di simulazione, ordini accettati e fill confermati.
5. [Rischio](https://docs.simmer.markets/risk-management) e [webhook](https://docs.simmer.markets/api-reference/sdk-webhooks/create-webhook) per distinguere il flusso di notifiche da un'azione effettiva e un feed interno da uno pubblico.

## Termini che non vanno confusi

- **SIM effettivo**: operazione su saldo virtuale lato Simmer, da provare con ID ed esiti riletti. Non è un'esecuzione di mercato reale.
- **Dry-run**: preview, eventualmente basata sui prezzi autentici disponibili, ma senza modifica del saldo. Un risultato valido qui non dimostra che l'esecuzione supererà le stesse verifiche.
- **Paper locale / fixture**: replay controllato, utile per test negativi e concorrenza. Non è evidenza di esecuzione remota SIM.
- **Ordine accettato**: può essere pendente, parzialmente eseguito o senza fill; l'ID da solo non prova l'acquisto o il cashout.
- **Outcome NO**: esito complementare secondo le regole del mercato binario; non presumere che sia un lay equivalente su un exchange.
- **PRE-MATCH / LIVE**: fase informativa dell'evento sportivo dovuta a tempi verificati, diversa dal permesso di trading reale. Lo sviluppo futuro rimane solo SIM.
- **Piano Free/Pro/Elite**: distinguere accesso al singolo endpoint, quantità giornaliere e soglie/minuto. Nessuna autorizzazione implicita di upgrade.

Per i prossimi fascicoli italiani: mercato e inventario; schema ordine/esito; portafoglio e commissioni; controllo rischio/eventi; client e permessi. Qualsiasi traduzione di testo originale esteso è subordinata alla relativa licenza; una licenza del codice non vale automaticamente per tutte le pagine del sito.
