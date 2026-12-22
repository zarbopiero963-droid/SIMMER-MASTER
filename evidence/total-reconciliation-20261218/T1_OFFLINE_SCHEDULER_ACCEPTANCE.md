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

## Checkpoint incrementale SQLite v4

Lo stato temporale è ora atomico con ricevuta e journal. Per ogni revisione, il checkpoint lega stato, digest della ricetta, ultimo slot, campione e traccia. Il digest rileva incoerenze accidentali dello stato e della coda del journal: **non è una firma o una prova antimanomissione di tutto lo storico**. Il database deve stare in una directory privata e fidata. Un checkpoint mancante o incoerente con una storia preesistente blocca nuovi slot; non inizializza nuovamente ONCE. Solo una migrazione v3 crea un marker esplicito, consente una singola ricostruzione verificata delle al massimo 512 righe storiche e revoca vecchi lease/grant. I nuovi stream non hanno quel limite di replay: la valutazione usa lo stato corrente e il journal continua a conservare la traccia.

**49/49 test mirati** (19 scheduler, 23 R1, 7 R101). Il test supera il limite storico con 520 campioni più uno dopo riapertura, 521 chiamate di valutazione complessive e ricevuta iniziale conservata. Test di migrazione v3, limite del solo prefisso storico, checkpoint assente, incoerenza della coda, crash con ONCE. La prova compressa non misura tempo reale, stabilità H24, uso prospettico del disco o contabilità. Il ciclo temporizzato locale e la separazione contabile/outbox restano aperti.

## Ciclo temporizzato locale su sorgente esplicitamente sintetica

Il ciclo non attiva implicitamente scheduler, revisioni o grant. Valuta più strategie configurate sullo stesso campione mantenendo lo scope e le identità; la revoca durante la raccolta impedisce le nuove ammissioni della strategia revocata. Lo stato temporale del ciclo viene aggiornato anche se mancano campioni, per non ammettere un successivo orologio regressivo. Dopo raccolta si controllano di nuovo orologio, stop, cutoff e freschezza; input duplicati/invalidi o eccezioni non vengono ritentati automaticamente. Nessun recupero implicito degli slot mancanti. Il ciclo produce solo report non eseguibili.

**57/57 test mirati locali** (27 scheduler/ciclo, 23 R1, 7 R101); il ciclo usa orologio e sorgente sintetici in test riproducibili. Verificati due strategie stesso mercato, slot mancante, revoca e stop durante raccolta, scadenza osservazione, clock rollback e assenza di retry. Non dimostra ancora contabilità/riserva di liquidità, esecuzione PAPER completa, feed autentico o permanenza H24. Nessuna pubblicazione MCP.

## Collector ripristinabile → ciclo sintetico

Il ponte usa il collector ripristinabile già esistente, esclusivamente con profilo `local/FIXTURE`. Mantiene il timestamp sorgente e l'identità sequenziale; non retrodata o rinnova la freschezza con il polling. Se i campi della quotazione non hanno lo stesso istante sorgente, l'istante non è rappresentabile in millisecondi, manca freschezza o la continuità è sconosciuta, non consegna un campione al ciclo. Nessuna equivalenza tra snapshot fresco e recupero di tutti gli eventi. Una correzione mirata del collector conserva la diagnosi UNKNOWN dopo conflitto, errore temporale o overflow, preservando GAP anche dopo uno snapshot fresco. Test: collegamento collector→scheduler, delta con timestamp diversi, staleness, gap, conflitto risolto fra due poll, riavvio senza reidratazione dei dati e rifiuto profilo Toronto. Il bridge di prova non certifica un feed di provider né la riattivazione dopo una perdita di continuità.

**86/86 test mirati locali:** 33 T1, 23 R1, 7 R101, 9 collector recovery, 12 collector base, 2 collector STDIO. Nessuna prova finanziaria, nessun invio, nessuna certificazione H24. Restano separazione quote/posizioni e outbox locale: il runtime R101 preesistente attribuisce un token ad una singola strategia, mentre l'AttributionLedger usa scope/strategia/posizione distinti. Non chiamare il runtime R101 dal ciclo: richiede un protocollo di attribuzione di liquidità e contabilità atomico prima di qualsiasi simulazione con esiti eseguiti.

## Registro terminale consultabile, senza coda di invio

La ricevuta e il journal atomici già esistenti sono la fonte del report, non una seconda coda con stato di consegna. Lettura paginata per scope/strategia/revisione, limite della pagina esplicito, estremo superiore di una ricevuta già registrata e continuazione per slot: nuovi slot non entrano nella stessa consultazione. La lettura non rinnova grant, non attiva il runtime, non restituisce ordini o parametri di dispatch; include input sintetici e traccia delle regole. Test di paginazione con append tra due pagine, riavvio a scheduler spento, ripetizione della lettura e isolamento. Il registro non è una contabilità né una prova di invio/notifica: la riserva condivisa delle quantità e il ledger multiprovider rimangono da raccordare, senza aggirare i confini del runtime offline.

## Identità dell'osservazione sintetica condivisa

Due regole sullo stesso mercato nello stesso scope devono osservare lo stesso fatto. Il controllo avviene nella transazione di ammissione: se per lo stesso timestamp sorgente e mercato esiste già un journal con identificativo campione o valori canonici differenti, la nuova ammissione è negata con SHARED_OBSERVATION_CONFLICT. Non dedurre liquidità ulteriore da una seconda rappresentazione dello stesso istante. Due strategie autorizzate possono registrare separatamente lo stesso input coerente; gli altri account restano isolati. Migrazione v4→v5: indice per scope/tempo, lease e grant precedenti invalidati, storico e checkpoint conservati. Il test copre conflitto, riapertura, grant nuovo, input coerente e isolamento account. Non rappresenta ancora una riserva o consumo di quote, un fill, un saldo o una posizione.

## Attribuzione di capacità locale non monetaria

Schema v6: una registrazione esplicita, esclusivamente di quantità fixture (non denaro), è legata ad una ricevuta sintetica già salvata. Chiave scope/strategia/revisione/slot/campo, con riferimento al journal. La verifica di lease, selezione, grant originale e sua scadenza, cutoff, slot, freschezza, coerenza di input e somma delle quantità già registrate si svolge nella stessa transazione SQLite. Uno stesso campo di quantità dello stesso mercato/timestamp/account non può essere allocato oltre il valore sintetico osservato; replay identico non aggiunge una seconda registrazione, replay con quantità differente è respinto. Dati mancanti, conflitti, revoca e restart negano nuove registrazioni; la lettura storica separata per strategia rimane possibile. La migrazione non genera registrazioni dal passato. Test concorrenza 6+6 su capacità 10, completamento residuo 4, lettura 6 e 4 distinte, campo indipendente, revoca e riavvio, grant sostitutivo non autorizza la ricevuta precedente.

Questo registro non è un duplicato del ledger monetario MP: conserva soltanto capacità astratta di un **singolo** campione fixture; non esegue né registra fill o posizioni, né rinnova capacità del mondo reale. Non lo esponiamo via MCP o adapter, non converte regole in ordini e non dimostra consumo continuativo della liquidità attraverso campioni differenti. La separazione delle posizioni e l'integrazione con il ledger/simulatore PAPER richiedono ancora evidenza distinta. Nessun provider coinvolto.

## Verifica trasversale: separazione del report e contabilità storica fixture

La prova `test_scheduler_evidence_is_separate_from_historical_fixture_accounting` usa due database temporanei distinti. Le due strategie registrano capacità sintetica 6+4 su 10; il ledger resta a saldo astratto 100, riserva 0 e quote 0. Solo attraverso input storici fixture espliciti e indipendenti dalla valutazione, il ledger preesistente registra due attribuzioni sul medesimo mercato/esito e sul medesimo identificativo di posizione: 6 e 4 quote. La ripetizione delle ricevute non le raddoppia; una ricevuta storica di chiusura riferita alla prima strategia lascia 0 e 4. Dopo riapertura le attribuzioni rimangono distinte e il report T1 rimane non eseguibile; nessuna conversione automatica del report in intenti o richieste.

**Confine di accettazione:** questa prova dimostra l'isolamento tra le evidenze del ciclo e la contabilità storica, non il loro collegamento transazionale. `AttributionLedger.reconcile` è atomico all'interno del proprio database, non con il journal T1; `Ledger.reserve/release` non costituisce un regolamento monetario dei fill. Il runtime PAPER preesistente possiede ancora `sr_owned(token PRIMARY KEY, strategy)`, incompatibile con una attribuzione simultanea di più strategie senza un modello separato. Non è lecito assegnare PASS a contabilità P&L, limiti monetari, gestione simultanea di posizioni operative o consumi di book tra campioni differenti sulla base di questa prova. Non si introduce dispatch, invio, né collegamento a un provider. La qualificazione H24 e la catena operativa restano distinte.

## Revisione indipendente preliminare e correzioni

Revisione separata sul candidato `a9e35c2bc2e507162783c28a1c6a636146c9fde6`: 12/12 file verificati con GitHub, CI 2/2 verde (51023395519, 51023395527), 98/98 prove mirate indipendenti. Verdetto intermedio CHANGES REQUIRED, nessun merge.

- B1: un timestamp osservato al cutoff iniziale, dopo raccolta/stop o nel calcolo dell'attesa poteva non entrare nel watermark e consentire un campione successivo con orologio regressivo. Test RED su quattro uscite, oltre alla regressione durante calcolo attesa; correzione: ogni orario letto dal ciclo con lease attivo passa dal fence persistente, prima delle uscite senza nuove ammissioni. La revoca DB resta serializzata; lo stop-event è cooperativo, non una garanzia di latenza di arresto in tempo reale.
- B2: la freschezza del collector al prelievo poteva essere sostituita da una tolleranza più ampia dello scheduler. Test RED: snapshot a 1000ms, collector 100ms, limite scheduler 500ms, ammissione errata a 1100ms. Ora lo snapshot locale conserva la scadenza esclusiva dell'elemento più vecchio del collector (ceil in millisecondi, senza rinnovare il timestamp). L'ammissione e l'allocazione fixture successiva rispettano entrambe le scadenze. Schema v7: relazione source_validity atomica con il journal, conflitti tra scadenze della stessa osservazione negati, storico v6 senza scadenza non viene inventato e non genera nuove allocazioni. Il test copre 1099ms ammesso, 1100ms negato, allocazione negata a 1100ms e collisioni/migrazione. La validità locale non garantisce continuità del provider a tempo reale; nessun invio o operazione.

### Seconda verifica indipendente preliminare B1/B2/B3

Sul candidato `7465e23ee01f7a52dc79b39c6b5b2e3faab56315`: 13/13 blob esatti, 103/103 test mirati indipendenti PASS, RED sul candidato precedente, B1 e B2 corretti. Caso indipendente con campo non utilizzato a 1000,5ms, nuova quota a 1010ms, max_age 100ms: prima scadenza intera 1101ms, ammesso 1100ms, negato 1101ms. Migrazione v6 reale da candidato precedente: hold storico conservato, ONCE latched, grant non ereditato. **CHANGES REQUIRED** per B3: scadenza alterata accidentalmente a NULL poteva rendere una capacità fixture già scaduta nuovamente registrabile; inoltre il report non mostrava lo stato della validità.

Correzione v8: binding di consistenza della riga source_validity con scope, strategia, revisione, slot, timestamp, campione, grant originale e scadenza; stesso commit della prova. Rifiuto dello stesso slot e di nuove allocazioni con binding mancante o incoerente; anche le altre registrazioni della stessa osservazione devono concordare. La lettura delle prove indica BOUND (scadenza esclusiva), EXPLICIT_NO_SOURCE_BOUND (sorgente manuale sintetica), UNKNOWN_LEGACY_OR_MISSING o INCONSISTENT. Da v7 si conserva lo storico ma non si inventa un binding verificato retroattivamente; la migrazione revoca i grant, non cancella quote storiche e non concede nuove allocazioni da prove precedenti. Il digest rileva incoerenze accidentali, **non** è prova antimanomissione o firma e non ri-certifica tutto lo storico R1. Test RED: report senza informazione su source_validity e riga con scadenza alterata; GREEN nuovo binding. Prova di migrazione v7: hold conservato e readback UNKNOWN, nuova osservazione indipendente BOUND solo con lease/grant nuovo. Il report e l'allocazione rimangono non eseguibili. Restano aperti il raccordo contabile transazionale, il P&L, i limiti monetari e la certificazione operativa e H24.
