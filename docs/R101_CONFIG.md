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
