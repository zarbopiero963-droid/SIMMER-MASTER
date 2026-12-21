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

### Profilo operativo locale esplicito (unità 09)

Il launcher STDIO ammette l'opzione congiunta
`--sim-operational-admin-db`, `--sim-operational-admin-client` e
`--sim-operational-admin-account` solo sulla corsia SIM già autorizzata.
Il gestore locale decide il client. Il namespace account locale coincide con
il pin dell’agente (non attesta un ID account del provider). Agente e strategia vengono
dal permesso o grant già verificato della corsia, non dagli argomenti MCP.
La modalità è SIM, la venue è sim e il trasporto è quello Simmer già fissato.
In questo profilo sono governati `sm_sim_order` e
`sm_sim_close_position` quando presenti nel registry. Nessun altro tool
viene ammesso automaticamente; la diagnostica e il pannello restano
profili separati. Un launcher di strategie provider SIM privo del binding completo è rifiutato.
Il percorso manuale con il proprio intento e autorizzazione rimane indipendente.

| Caso richiesto | Gate locale #125 e criterio di estensione |
|---|---|
| Strategia attiva | Registro strategia e grant amministrativo valgono entrambi a ogni nuova ammissione; per altri worker, prova di stop dei nuovi effetti nel rispettivo gate strategia. |
| Operazione asincrona | Verifica dopo l'ultimo await esplicito di preparazione, prima dell'ammissione del trasporto. |
| Retry/cooldown | Il trasporto corrente non ritenta; ogni futuro tentativo deve rivalutare il grant nel gate del worker. |
| Prima dell'invio | Il pin del grant è riletto nella transazione di ammissione, serializzata con la revoca; Il lock privato del grant resta aperto durante il tentativo HTTP limitato; nessuna transazione SQLite resta aperta durante la rete. |
| Più client | Sessioni contemporanee con identità launcher distinte non condividono il grant. Il test client remoti resta nell'unità 16 / gate per client. |
| Riavvio | Revoca e audit SQLite persistono; non si rigenera un grant al restart. |
| Scadenza | Scadenza controllata sia al pin sia al momento dell'ammissione. |
| Sessione precedente | La revoca nega dispatch futuri e fa fallire un pin già acquisito ma non ammesso, anche con una nuova concessione identica. |
| Isolamento | Account, agente, strategia, venue, modo, strumento e client esatti; provider Simmer fisso, nessun fallback. Altri adattatori richiedono binding e prova nel loro gate. |
| Audit | Revoche e ammissioni registrate nel ledger amministrativo; stato di invio conservato separatamente dal Journal. |

Se la revoca è confermata durante un tentativo ammesso, il pannello
restituisce `PENDING`, registrato in modo persistente: da quel momento ogni
nuova ammissione con il grant è negata. Il proprietario può ripetere la
conferma dello stesso ID dopo il tentativo limitato o il riavvio; la revoca
risulta completata soltanto quando il lock del grant è libero. Il lock è
locale alla VPS Linux e rilasciato dal sistema operativo alla fine del
processo. Nessuna transazione SQLite resta aperta durante la rete.

L'audit associa l'ammissione al riferimento locale opaco del Journal,
senza implicare atomicità tra i database o conferma di invio. Uno scope
`READ_ONLY` separato consente `sm_operation_status` per i riferimenti
correlati dello stesso client, agente e strategia. La riconciliazione resta
in sola lettura, senza reinvio o liquidazione automatica. Il kill switch
rimane indipendente; le operazioni manuali già autorizzate mantengono il proprio
percorso. Le prove impiegano fixture offline; non certificano grant su
strategie H24 future, OAuth remoto, provider aggiuntivi o LIVE.

È consentito un solo grant operativo valido per scope esatto (inclusi client
e strumento). I duplicati storici simultaneamente validi non autorizzano
invii. Una sostituzione è negata mentre una revoca è pendente o un grant
scaduto ha ancora un tentativo in corso. Controllare scope, scadenza e stato
nella conferma della revoca: il pannello mostra anche gli identificativi,
le scadenze e gli stati dei grant equivalenti che saranno revocati.

Il campo `claim_recorded` distingue un'ammissione amministrativa dalla
registrazione della presa in carico riuscita nel Journal; nessuno dei due
dimostra un invio HTTP. Soltanto la seconda può autorizzare il recupero del
client. Un arresto tra claim e registrazione lascia il tentativo incerto:
niente reinvio; il proprietario usa i registri autorizzati per verificarlo.
Su un DB preesistente con duplicati, revocare un grant operativo ritira
tutti gli equivalenti dello stesso scope: la conferma attende il rilascio
dei relativi tentativi, anche scaduti. I launcher governati devono usare
lo stesso DB amministrativo privato e i relativi lock locali. Gli
orari sono rilevazioni in secondi, non un timestamp di rete o commit;
la sequenza del registro ordina attesa, completamento e ammissioni.

La prima conferma della revoca è vincolata agli identificativi mostrati
nell'anteprima: se l'elenco cambia, occorre rivederlo prima di confermare.
Una revoca già accettata e persistita riprende lo stesso perimetro dopo il
riavvio, anche se la proposta è scaduta. Le revoche PENDING di versioni
precedenti prive dello snapshot devono essere riviste dal proprietario.
ACTIVE indica eleggibilità, non ammissione: un tentativo equivalente
ancora in corso può impedirla anche prima che la revoca sia PENDING.
