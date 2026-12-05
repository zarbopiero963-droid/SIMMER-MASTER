# R18 · Recovery e portabilità del replay isolato

Riferimenti: [dossier SM-DEC-0010](../reconciliation-0010/dossier/RESIDUAL_WORK.tsv),
[PR17](../../roadmap/pr_specs/PR17.md), [piano operativo](../../DEPLOYMENT_PLAN.md),
[rilievo Atlas V32-A8](../../audit/MASTER_NON_CONFORMITA.md), [F02](../../MASTER_GAP_REGISTER_FOLLOWUP.md).

`python -m simmer_master.ops.qualification` usa solo fixture versionate incluse nel pacchetto.
Avvia un figlio che termina con una transazione non committata, verifica che resti solo
la ricevuta già salvata, scarta uno snapshot con digest errato, confronta lo stato dello
snapshot con il journal originale in pausa e riparte su una copia. Su 12 contese nello
stesso slot ottiene un solo progresso; lo slot precedente non viene ripetuto. Controlla
che la copia originale non cambi e rimuove soltanto la propria directory temporanea.
Uno snapshot oltre la dimensione supportata dal ripristino non viene pubblicato.
La suite permanente verifica anche la pulizia dopo un'eccezione del processo supervisore,
senza cancellare risorse estranee. Non prova la pulizia dopo l'arresto forzato del
supervisore stesso: non eliminare directory di altri processi per pattern.

CI lega le prove al commit: Linux (suite complete e watchdog locale), Windows
(restart tramite wrapper nativo e rollback) e immagine Docker non root con rete
disabilitata e root filesystem in sola lettura (qualificatore su tmpfs). Il
build dell'immagine usa la base identificata per digest, registrata nell'artefatto.
Nessuna installazione su VPS, nessun job finanziario, nessuna scrittura Simmer.
Il caso A8 è riprodotto per il qualificatore, non chiuso globalmente.
F02 (riarmo del journal finanziario) e HARD_REAL_MCP sono ancora aperti.

## Soak autentico e rollback: gate successivo, non eseguito

R20 deve fissare commit, digest del pacchetto, profilo READ, manifest, versione
runtime, budget di risorse e soglie concordate. R21, soltanto dopo autorizzazione
all'installazione in ambiente privato: avviare senza sessione ChatGPT, registrare
heartbeat e contatori persistenti per almeno 24 ore consecutive, raccogliere CPU,
RAM, disco, stato watchdog, gap e duplicati. Eseguire arresto forzato/riavvio e
rollback come prove separate salvo protocollo che preservi e attesti la finestra
completa. Conservare journal e ricevute, confrontare digest e checkpoint prima
di ogni ripartenza; non riarmare operazioni ambigue e non usare l'esito del
replay come certificazione del provider o del client remoto. LIVE resta OFF.

### Regressione Windows rilevata dalla prima CI

Il checkout Windows ha convertito in CRLF il tape PR14 protetto da SHA-256;
il runner ha correttamente rifiutato il file. I due tape distribuiti sono
ora marcati `-text`: i byte immutabili vanno preservati, non normalizzati
dal loader o accettati ignorando il digest. Il test esegue entrambe le
fixture anche dal pacchetto installato su Windows.
