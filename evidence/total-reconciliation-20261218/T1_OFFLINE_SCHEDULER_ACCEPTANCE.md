# T1 / 58 · Runtime autonomo locale, piano di accettazione

Base `19ab6dc9335ba50d7600f595adfd81376d4dddb4`; #101, #88, #97 e DAG approvato. B1 #156 è integrata e CI post-merge verde. Questa prima tranche è un piano, non un risultato H24.

| Controllo | Evidenza minima richiesta |
|---|---|
| Input ammessi | Snapshot sintetici, mercato e profilo LOCAL/PAPER espliciti. Niente adattatori provider, client MCP, endpoint, credenziali, rete o firma. |
| Identità/versione | Valutare solo strategia/versione con binding e autorizzazione locale espliciti. Bozze e sola conferma B1 non avviano job. Separare account, namespace, strategie e mercati. |
| Tempo e dati | Cutoff esclusivo; rifiuto dati mancanti, futuri, stantii, fuori ordine o senza continuità verificabile. Nessun recupero implicito o fallback. |
| Ripresa | Checkpoint e decisioni persistenti; prova arresto prima/dopo commit e restart. Nessuna riattivazione implicita, nessun invio o conversione automatica del risultato. |
| Protezioni | Kill switch e revoca prima di ammettere nuova attività; le incertezze vanno riconciliate, non reinviate. Verificare retry, scadenze, stop e concorrenza. |
| Separazione | Più strategie sullo stesso esito: quote/posizioni/limiti distinti; non duplicare consumo. Outbox locale deduplicata e tracciabile, non dispatcher. |
| Verdetto | Test offline positivi/negativi, ripetizioni, controlli delle registrazioni, CI e revisione indipendente sullo SHA esatto. Autenticità e H24 restano non certificate. |

Stato: DELIMITATO, IMPLEMENTAZIONE NON AVVIATA IN QUESTO COMMIT. Nessun rilascio o abilitazione. U40, M1, HRM-05 e certificazioni esterne distinte.

## Prima tranche software

SQLite privato con ammissione di soli campioni sintetici e ricevute terminali non eseguibili. Scope owner/account locale, grant per istanza/strategia/revisione, lease esplicito, revoca, cutoff e watermark; una scrittura per slot. **5/5 mirati**. Nessuna valutazione R1, scelta revisione attiva, crash subprocess, integrazione collector, outbox operativo, quote finanziarie o ledger, H24 o prova esterna ancora dimostrata.

## Seconda tranche software

Selezione esplicita di una sola revisione per strategia e lease. Configurare una revisione non la seleziona. Cambio di revisione o ritiro revocano i grant preesistenti; tornare alla revisione precedente non li riabilita. Il riavvio non eredita la selezione. Le ricevute storiche sono consultabili nello stesso scope anche a scheduler spento e non costituiscono nuove ammissioni. La migrazione da schema sperimentale v1 conserva le evidenze ma revoca i grant e lascia il lease spento.

Prova subprocess: arresto immediatamente prima del commit, nessuna ricevuta; arresto dopo commit ma prima della risposta, una sola ricevuta recuperabile senza riattivare lo scheduler. Test concorrente: ammissione e revoca si serializzano, nessuna nuova ammissione dopo la revoca. **8/8 mirati**. Valutazione delle regole R1, ciclo scheduler, contabilità e H24 ancora non dimostrati.

## Verifica riproducibile schema e inventario

Test specifico sulla transizione v1 → v3: ricevuta preesistente conservata, lease spento, selezione da rifare e grant precedente negato anche dopo nuova selezione. **9/9 test mirati**. Il censimento dei moduli è rigenerato dal codice, non aggiornato manualmente.

### Confine da rispettare nell'integrazione R1

L'orientamento della regola non è un ordine e non deve diventare consumabile dal dispatch. Prima di ammettere operatori temporali, salvare in un'unica transazione gli input accettati oppure uno stato versionato equivalente, la traccia e l'eventuale consumo ONCE. Lo stato deve essere legato a scope, mercato e revisione esatta. Dimostrare parità con R1 su sequenze di input ordinate, aggiornamenti mancanti, UNKNOWN, riavvio e retry dopo risposta persa. Non inizializzare FOR/CROSS/ONCE a stato vuoto dopo un crash; non accettare gli snapshot scartati come storia della regola. Qualsiasi storia non verificabile blocca la decisione. Contabilità sintetica e integrazione del ciclo rimangono non implementate in questa tranche.

## Componente di valutazione comune al backtest

L'arbitraggio del backtest R1 usa ora lo stesso componente offline predisposto per il futuro journal T1: storia aggiornata anche nelle regole non selezionate, UNKNOWN blocca le priorità inferiori e non è un ELSE, ONCE si consuma soltanto se selezionato. Il test ricostruisce uno stream tramite gli stessi input iniziali e dimostra che ONCE resta consumato. **37 test mirati verdi:** 21 R1, 9 scheduler, 7 backtest R101; invariate le prove contabili del replay. Il test non è un riavvio del runtime: il journal transazionale degli input, il binding al digest della revisione e l'uso dallo scheduler restano da realizzare.

## Journal transazionale delle decisioni sintetiche

Il journal v3 tiene input e traccia nello stesso commit della ricevuta. La ricetta esplicita deve corrispondere al digest configurato per mercato e revisione. A ogni nuova ammissione il valutatore ricostruisce un prefisso ordinato, confronta le tracce già salvate e rifiuta storia incompleta. Uno slot saltato interrompe FOR/CROSS senza ripristinare ONCE. Limite della prova di replay: 512 righe per revisione, arresto esplicito senza troncamento né reset allo scadere; non è il modello definitivo per un servizio H24. Nessun ordine, quantità eseguibile o dispatch viene esportato dalla traccia. Provati riapertura, recupero di ONCE, scope, replay identico, quotazione modificata, ricetta incompatibile e slot mancante. Resta da provare un arresto di processo a cavallo del commit che include il journal (il test preesistente riguarda le ricevute semplici), oltre al ciclo temporizzato e alla separazione contabile.

## Verifiche aggiuntive del journal

Prova subprocess con ONCE: interruzione prima del commit non lascia né ricevuta né riga journal; interruzione dopo il commit prima della risposta lascia entrambe. Il nuovo processo non eredita il grant; dopo abilitazione e grant nuovi, ONCE resta consumato. Prove aggiuntive: migrazione v2→v3 con conservazione delle ricevute e vecchi lease/grant negati; journal pieno senza scritture extra; una traccia storica incoerente blocca nuovi slot. **44/44 mirati** (16 scheduler, 21 R1, 7 R101). Nessun provider coinvolto.

Per passare dalla prova a un ciclo prolungato, eliminare il replay dell'intera storia a ogni tick: conservare un checkpoint temporale versionato e legato al cursore e alla ricetta, atomico con la nuova riga e con l'evidenza, senza perdere la traccia storica. Confrontare checkpoint e replay su FOR, CROSS, UNKNOWN, ONCE, buchi, revoca e arresti; non inizializzare nuovamente lo stato quando il checkpoint non è verificabile. Nessun verdetto H24 deriva da questa prova.

## Stato temporale serializzabile (non ancora collegato al journal SQLite)

Formato JSON v1 legato alla condizione compilata esatta: istante UTC canonico, inizio e fine FOR, ultimo campione CROSS e watermark anche dopo un'interruzione, ONCE già consumato. Il ripristino non restituisce autorizzazioni né una scelta pendente; un nuovo campione deve avanzare il tempo. Percorsi, tipi, orari e digest incompatibili sono respinti. **46/46 test mirati** (16 scheduler, 23 R1, 7 R101); il ripristino è comparato con valutazione ininterrotta e ricostruzione dal prefisso. Il journal usa ancora il replay integrale limitato. Il passo successivo è persistere lo stato col cursore e digest della ricetta, atomico con la prova, verificandone il legame con la coda del journal e la migrazione; non sostituire uno stato mancante con uno vuoto.
