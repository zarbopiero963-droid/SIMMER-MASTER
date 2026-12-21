# R101 — configurazione locale, non operativa

L'operatore assegna un database locale privato a un solo scope esatto
(provider, ambiente virtuale e alias account) e fornisce esplicitamente le
azioni ammesse dal profilo. Nessuna autorizzazione è dedotta dal nome del
provider. Gli alias e gli input non devono contenere credenziali.

Il modello dichiarativo accetta riferimenti sport/competizione/mercato,
condizioni di ingresso/uscita in congiunzione, azioni esplicite e parametri
interi (basis point per prezzi e frazioni, unità virtuali, intervalli in
secondi). Non esegue espressioni o codice utente. Campi sconosciuti,
primitive non supportate e limiti inconsistenti vengono rifiutati.
Manuale, assistita e sperimentale sono provenienze della configurazione;
la sperimentale non è selezionabile per start/resume.

Create e duplicate creano un draft. Edit in draft/suspended conserva
la versione precedente; compare confronta due versioni. Start seleziona
un draft; suspend e resume modificano soltanto lo stato amministrativo.
Archive accetta draft/suspended. Remove lascia una tombstone e lo storico;
non esegue liquidazioni. Ogni modifica richiede versione, stato e revisione
attesi. Audit e modifica sono nella stessa transazione.

Il compositore MCP locale ha uno scope fisso lato server, è di sola lettura
per default e può accettare scritture **di configurazione** soltanto con
opt-in lato operatore. Non è collegato a un runner, al ledger, a servizi
remoti o alle credenziali. Il namespace non è un confine contro chi può
modificare il file sul filesystem. Non esporre il compositore su un
trasporto remoto senza autenticazione/autorizzazione dedicate.
Backtest, scheduler, operazioni PAPER e prove provider sono unità distinte.

## Avvio locale

```sh
python -m simmer_master.strategy_config_stdio --database /percorso/privato/strategie.db \
  --provider local --environment paper --account fixture --action entry --action exit
```

Per inizializzare un nuovo archivio o consentire mutazioni amministrative,
avviare esplicitamente con `--allow-local-config-changes`. Il profilo di
lettura non crea file; scope, schema e capacità vengono verificati in
ogni transazione. Uno store scambiato con un account/capacità diversi non
viene adottato. Verificare backup/restore con il processo fermo; questa
API non coordina sostituzioni di file durante transazioni già aperte.
La contesa SQLite è limitata a 250 ms, con errore esplicito, non con
retry automatico; l'handler MCP non esegue SQL sul loop delle richieste.

`sm_strategy_config_read` offre get, compare, history e validate:
validate usa la stessa regola di salvataggio senza persistenza. History
accetta cursore `after` (0 all'inizio) e `limit` da 1 a 100; usa il
primo campo dell'ultimo record come cursore successivo. Ogni voce di audit
include revisione e, quando applicabile, ID/versione origine. `schema_version`
su disco è distinto dalla versione della singola configurazione.

Il sottoinsieme U13 ammette soltanto azioni dichiarative entry ed exit e
condizioni numeriche sui quattro campi descritti dallo schema. Le
congiunzioni incompatibili sono respinte. Stop-loss, take-profit,
cashout, dutching e indicatori nominati non vengono accettati con
parametri fittizi: estensione riservata alle unità successive.
