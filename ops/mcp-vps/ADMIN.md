# Profilo locale amministrativo (U-98-ADMIN)

Profilo separato dal server MCP HTTPS di sola lettura. Non è un OAuth server,
non registra client in remoto e non modifica l'allowlist del gateway esistente.
Nessun adattatore provider o strumento di scrittura finanziaria è incluso; LIVE
è rifiutato indipendentemente da qualunque scelta del client.

## Confine di fiducia e avvio

Eseguire con un account di servizio locale dedicato. L'operatore assegna un
launcher fisso per client: il client remoto o non fidato non deve poter
modificare argomenti, account Unix, file, processo, o avviare un proprio
launcher. Chi possiede la shell dello stesso account è entro il confine
amministrativo; il nome del launcher non è un'autenticazione remota.
Conservare il database SQLite in una directory privata (0700), file 0600,
senza montarla nel gateway HTTPS o esporla ai client. Non passare token al CLI.

```sh
python -m simmer_master.mcp.admin_stdio --db /path/private/admin.db --client client-a mcp --role admin
python -m simmer_master.mcp.admin_stdio --db /path/private/admin.db --client owner panel
python -m simmer_master.mcp.admin_stdio --db /path/private/admin.db --client owner panel --confirm ID
```

| Ruolo affidato dal launcher | Propone grant/revoche | Conferma in locale | Audit | Letture con grant |
|---|---|---|---|---|
| owner, pannello in terminale | via launcher admin | sì, dopo visione dei dettagli e digitazione ID | sì | via launcher autorizzato |
| admin | sì | no | no | sì |
| auditor | no | no | sì | sì |
| operator | no | no | no | sì |

La proposta scade dopo due minuti, si consuma una sola volta e non conferisce
alcun accesso. Il grant ha scadenza esplicita, senza wildcard: account, agent,
strategy, venue, mode, tool, client devono coincidere in una stessa riga.
La revoca confermata è atomica con l'audit e vale dal successivo controllo,
anche in una sessione STDIO già aperta; non annulla letture già autorizzate.
Audit: metadati locali di proposta ed esito, non credenziali o corpi provider.

## Dashboard ed export

`sm_admin_dashboard` legge soltanto dati verificabili da un file locale
indicato dall'operatore con `--observation`; non conta un file assente,
non privato, invalido o riferito a un altro scope come servizio sano.
Contratto proprietario: oggetto con `scope` (tutte le dimensioni tranne tool e
client), `service_health` UP/DOWN, `observed_at`, `last_feed_at` (anche null),
`restarts`. Timestamp Unix in secondi; dopo 60 secondi l'osservazione del
servizio è marcata obsoleta. La misura del processo vivo e il collegamento al
supervisore di produzione richiedono il collaudo HARD-FINAL; nessun esito
autentico è rivendicato.

`sm_admin_ledger_export` usa solo un account del ledger locale esplicitamente
legato dal launcher (`--ledger` + `--account-key`, chiave canonica di
`Account.key()`). Per il totale di portafoglio si richiede esplicitamente
`agent=account-level` e `strategy=account-level`: un grant per una singola
strategia non mostra il totale dell'account. Non aggrega valuta, provider o
modalità. Il totale ed il saldo riservato vengono letti dallo stesso snapshot
SQLite; l'export include provenienza, scala e saldo disponibile/riservato.

L'abilitazione riguarda soltanto le capacità locali esposte da questo profilo:
non è un grant Simmer, non modifica impostazioni account, non spegne strategie
già in esecuzione e non sostituisce il kill switch o i gate provider. Un pannello
web remoto, il lifecycle OAuth end-to-end, l'accesso ChatGPT/Claude, e
attivazioni LIVE non sono certificati da questa implementazione.

### Enforcement sul dispatcher MCP esistente

Il lanciatore locale può selezionare `diagnostics --account ID --agent ID
--strategy ID --venue ID` al posto di `mcp`, con gli stessi argomenti globali.
Questa configurazione isola il dispatcher proprietario esistente e abilita
esclusivamente `sm_sdk_adapter_status` in OFFLINE. Il tool compare e viene
invocato solo con un grant esatto; dopo revoca scompare e la stessa sessione
riceve diniego. Il profilo non costruisce un trasporto provider.

| Criterio | Implementazione del candidato | Verifica |
|---|---|---|
| DAG 09: ruolo e sette dimensioni | Valutazione esatta per dashboard, export e diagnostica; nessuna concessione implicita | Test locali di isolamento e diagnostica STDIO |
| DAG 09 e #98: conferma, audit, revoca | Proposta MCP; conferma operatore su terminale; commit atomico; ricerca grant ad ogni chiamata | Replay/expiry/concorrenza; MCP già aperto |
| DAG 09: LIVE OFF | Rifiuto mode LIVE; nessuna integrazione con mutatori LIVE | Test negativo locale |
| M17: dashboard, report/export | Osservazione locale esplicita e saldi con provenienza nel ledger | Fixture e ledger locale; HARD-FINAL per stato produzione |
| #98: controllo di ogni tool/categoria operativa e revoca delle strategie in esecuzione | Non coperto universalmente: altri gateway invariati, kill switch esistente resta separato | Non verificato |
| #98: pannello remoto e OAuth effettivo per client esterni | Nessuna estensione del profilo read-only #122 | Non verificato |
