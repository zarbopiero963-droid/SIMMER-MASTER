# Guida operatore — consultazione e integrità diagnostica locale

**Tranche del manuale, non manuale definitivo del programma.** Descrive
soltanto le verifiche di integrità e lo storico diagnostico privato. Non è
una procedura di installazione, attivazione, collegamento ai provider o
certificazione reale. LIVE OFF, nessuna operazione finanziaria.

## Cosa consultare

Il piano locale `simmer-master-product-ops plan` descrive il perimetro del
codice senza accedere a configurazioni, registri o rete. La sezione
`health_inbox` distingue le azioni di consultazione da quelle che
modificano lo stato locale, le condizioni di piattaforma e i limiti.
La presenza di una voce nel piano non dimostra l'installazione,
il permesso di accesso, la disponibilità dello storico o il funzionamento
del servizio. Non è una scansione del computer.

| Necessità | Comando di sola lettura | Risultato |
| --- | --- | --- |
| Esaminare lo storico conservato | `health-inbox-report` | Snapshot completa |
| Controllare il numero di incidenti | `health-inbox-summary` | Conteggi per tipo, stato e capacità |
| Cercare uno specifico episodio | `health-inbox-query` | ID, tipo, stato e conferma; filtri AND |
| Verificare una copia privata | `health-inbox-verify-backup` | Schema, conteggio e SHA-256 corrispondente al pin fidato |

Le opzioni e i requisiti della directory sono nella
[scheda C18](HEALTH_INBOX_PRIVATE.md). L'inizializzazione, la conferma,
la risoluzione e la creazione/ripristino di copie sono azioni diverse, non
parte della consultazione. Un conteggio zero significa nessun record
corrispondente **nella snapshot valida letta**, non che il servizio sia
sano o che non siano mai avvenuti incidenti.

## Come interpretare gli errori

| Esito | Significato | Cosa fare |
| --- | --- | --- |
| `HEALTH_INBOX_UNSUPPORTED_PLATFORM` | Il backend privato non è supportato dalla piattaforma | Non interpretare come storico vuoto; Windows rimane da qualificare |
| `HEALTH_INBOX_NOT_INITIALIZED` | Registro non inizializzato | Non creare né sostituire automaticamente uno storico che potrebbe contenere dati da recuperare |
| `HEALTH_INBOX_FILE`, `HEALTH_INBOX_DIRECTORY`, `HEALTH_INBOX_IO` | Controllo privato o lettura non riusciti | Conservare i dati, verificare percorso e proprietà in modo privato; non allentare i permessi |
| `HEALTH_INBOX_INVALID` | Schema/contenuto non valido | Conservare la copia originale; non riparare o cancellare automaticamente |
| `HEALTH_INBOX_BACKUP_PIN` | Pin non valido o digest non coincidente | Non ripristinare; confrontare con il digest indipendente già conservato |
| `HEALTH_INBOX_BACKUP_LAYOUT` | La directory non contiene esattamente il backup previsto | Non eliminare file per far passare il controllo; identificare la copia corretta |

La ricerca per data non è disponibile: lo schema1 non salva timestamp.
La consultazione è locale POSIX; la pubblicazione/ripristino delle copie è
implementata nel perimetro Linux descritto nella scheda C18. Il
backend Windows, l'applicazione installata, il report automatico al rientro,
MCP e H24 restano da verificare separatamente.

## Verifica del manifest senza installazione

La modalità di verifica del manifest già documentata nella
[scheda R26](../ops/portable/README.md) non crea una release quando non viene
indicata una destinazione. Il pin SHA-256 atteso deve essere già stato
acquisito da una fonte indipendente e fidata.

In caso di errore di verifica l'uscita è 2, senza risultato JSON. Il codice
`WHEELHOUSE_VERIFICATION_FAILED` è deliberatamente redatto. I due motivi
fissi preservati sono `Invalid wheelhouse directory` e
`Manifest SHA-256 mismatch`. Il primo segnala una directory non conforme,
il secondo un digest diverso da quello atteso. Non correggere il pin
ricavandolo dal pacchetto non fidato, seguire link o allentare controlli.

La CI Windows dell'artefatto dimostra il comportamento del verificatore nei
casi di test previsti; non attesta un'installazione completa Windows,
provenienza della distribuzione, eseguibile finale o servizi reali.

## Evidenze e limiti

Tranche di riferimento: [#302](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/302)
(verifica manifest), [#303](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/303)
(consultazione locale), [#304](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/304)
(verifica copie). Consultare il rapporto e la CI sullo SHA effettivo prima
di considerare una tranche verificata. Non pubblicare percorsi privati,
record, pin o segreti nei log condivisi. Nessun avvio, modifica dei servizi,
collegamento esterno o operazione sui provider è previsto da questa guida.
