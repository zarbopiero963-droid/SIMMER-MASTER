# P2 — consultazione privata Simmer, riepilogo contabile per venue

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Tranche P2 della sola lettura. Non è un gateway di trading, non integra il
router esecutivo o altri provider, non abilita modalità LIVE, scritture,
firme, ordini, wallet o strategie. Nessun server HTTP, esposizione pubblica,
servizio permanente o certificazione autentica/H24.

## Contratti ufficiali

Riscontri documentali del 24/12/2026:
[GET agents/me](https://docs.simmer.markets/api-reference/get-agent-me)
e [GET portfolio](https://docs.simmer.markets/api-reference/portfolio),
con limiti documentati in [API overview](https://docs.simmer.markets/api/overview).
Il primo restituisce l'identità dell'agente corrente; il secondo distingue
i bucket contabili per venue e supporta un filtro `venue`. Non si usa
l'aggregato misto, né i campi legacy, per derivare una situazione della venue.

## Avvio locale esplicito, non automatico

```text
python -m simmer_master.multiprovider.simmer_owner_summary_stdio --venue polymarket --credentials-file /PRIVATE/PATH/credentials.txt
```

Alternativa: `--venue kalshi`. Nessun default, SIM, all, fallback o
selezione remota. Il file deve essere esplicitamente selezionato, assoluto
e privato: 0600, in una cartella 0700 dello stesso utente. Contiene solo due
righe, con questi nomi esatti (valori di esempio), al massimo 4096 byte:

```text
Simmer key: CHIAVE_SIMMER
Agent ID: ID_AGENTE
```

Non inserire segreti o ID in argomenti, nomi di file, variabili di ambiente
o log. Il runtime richiede il supporto di O_NOFOLLOW e le verifiche di
proprietà, modalità, dimensione e formato del loader esistente; usare
un percorso e un filesystem sotto il controllo esclusivo del proprietario,
senza modifiche concorrenti. Non si presume che questi controlli proteggano
contro un amministratore ostile o un filesystem manipolato. Non è un
meccanismo di autenticazione di client MCP remoto: l'accesso a STDIO
è riservato al processo locale autorizzato dal proprietario.

Controllo locale del file, senza contattare il provider: `--check-private-read SIMMER_OWNER_ACCOUNTING`
([guida](PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

## Tool

Solo `sm_simmer_owner_identity_read` e
`sm_simmer_owner_accounting_read`, entrambi senza parametri. Ogni lettura
verifica nuovamente `agents/me` sullo stesso oggetto credenziale e controlla
l'uguaglianza del pin locale. Un'identità mancante, malformata o diversa
nega il riepilogo prima della seconda richiesta. L'ID non viene restituito;
se il portfolio include esplicitamente `agent_id`, deve essere valido e
corrispondere al medesimo pin; l'assenza del campo è ammessa dallo schema
documentato. Un campo presente ma nullo, malformato o discordante nega
l'intero risultato. La risposta dichiara soltanto il match con il pin, non una certificazione
dell'identità della persona o dei permessi finanziari.

Il riepilogo restituisce esclusivamente il bucket della venue selezionata:
saldo, P&L, numero di posizioni, esposizione aggregata e, quando restituiti,
stato P&L stale e as_of (timestamp ISO 8601 con offset, formato delimitato).
Le quantità contabili sono stringhe decimali esatte con limiti di
rappresentazione, il conteggio è intero non negativo. Non si inferiscono
unità, freschezza, fondi spendibili, autorizzazioni o raccomandazioni.
Stati MISSING e NULL sono distinti da VALUE anche in caso di zero.
Per `pnl_source` si conserva soltanto lo stato presenza/null/mancante:
il testo non viene divulgato. Nessuna somma fra venue, storico di ordini,
posizioni individuali, campi liberi o payload grezzi. Le due letture non
sono uno snapshot atomico.

## Confini di trasporto

Soltanto GET su HTTPS verso l'origine fissa Simmer, con TLS verificato,
senza redirect o proxy/configurazione ambientale; ogni richiesta usa un
nuovo client senza cookie precedenti. Nessuna rotta, host, conto o venue
proviene dai parametri del tool. Limite 1 MiB per risposta non compressa,
deadline asincrona per ogni richiesta di 12 s e timeout HTTP per fase di
I/O. JSON duplicato o valori non validi sono rifiutati. Nessun retry,
massimo due richieste per tool, serializzazione e intervallo minimo di
2 s dalla fine di una chiamata al suo successore; i due GET della stessa
consultazione possono essere consecutivi. Un 429 blocca entrambe le
funzioni almeno 60 s, rispettando Retry-After. Budget separati per rotta,
in finestre mobili monotone di 60 s: massimo 6 tentativi portfolio e
30 agents/me, inclusi tentativi falliti. Il budget portfolio è verificato
prima di iniziare una consultazione e ciascuna rotta è addebitata prima
dell'invocazione del trasporto. I limiti documentati Free sono un tetto
locale, non una conferma delle quote effettive del conto: rispettare
eventuali limiti specifici più restrittivi. Nessun servizio alternativo,
nessun x402. Budget e cooldown sono per processo, non persistenti né
distribuiti; non certificano la quota globale. Non riavviare o creare
altri processi per aggirarli, compreso Retry-After dopo i riavvii.
Guard finanziaria preesistente preservata. Ogni valore effettivamente
proiettato dal provider è controllato nella sua rappresentazione JSON
finale: la presenza integrale di una credenziale o del pin, anche come
sottostringa (o coincidenza innocua), nega l'intera risposta. Le etichette
statiche locali e i segnaposto null/mancante non derivano dal provider.
Errori sanitizzati senza payload, pin, credenziali o messaggi del provider.

Output `execution=DISABLED`, `certification=NOT_RUN`. Fixture esplicitamente
identificate `ISOLATED_FIXTURE`. Test SDK e STDIO con dati sintetici o
trasporto sostituito: nessuna prova autentica, nessuna credenziale reale
o chiamata a Simmer per questo sviluppo. P2 resta residua.
