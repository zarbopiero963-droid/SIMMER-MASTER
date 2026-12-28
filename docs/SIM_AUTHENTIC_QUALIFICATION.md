# R33 · Qualifica del DEMO SIM via MCP

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Perimetro: HRM-11/13 e schede PR-09/10/19/21 della [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88). La #87 è integrata su develop: non ha attestato scritture autentiche né modificato la pausa.

1. Qualificare le condizioni di scrittura esplicita `venue=sim` con l'agente e il bearer già autorizzati. Se la pausa non ammette SIM o non esiste una prova ufficiale di eccezione, la prova dispositiva resta bloccata. Non mutare la pausa, non introdurre fallback o requisiti di acquisto.
2. Verificare che un esito ambiguo non venga ritentato. Riconciliare solo un ordine con legame certo a mercato, esito, agente, record del registro Simmer e intento locale; risultati mancanti o indisponibili non valgono come zero.
3. Una volta qualificato il percorso, eseguire BUY YES/NO e SELL parziale/totale su un campione dinamico, solo $SIM entro saldo e limiti effettivi. Per ogni caso conservare risposte, saldo iniziale/finale, importo e quantità, posizione, commissioni e P&L, identificativo e voce del registro. Conservare valori sensibili in privato e pubblicare evidenze redatte.
4. Registrare SHA, CI e revisione indipendente. Dichiarare esecuzione autentica soltanto con ricevuta del provider e riconciliazione verificata. Alla partenza della PR: zero scritture SIM, LIVE OFF, nessun nuovo HARD REAL.

## Ricevuta di invio persistente (non riconciliazione)

Quando il provider restituisce una ricevuta valida di invio nel percorso STDIO, il gateway conserva in una directory privata solo il riferimento hash del provider, l'operazione, il digest dell'intento, il digest dello scope del journal e lo SHA del codice. Verifica che il tentativo sia stato consumato prima di scrivere. Il journal riserva l’hash della ricevuta a una sola operazione per agente e conserva i riferimenti in conflitto anche quando il file della ricevuta non è pubblicato. Il ripristino portabile per ispezione mostra lo stato operativo ma non rivalida le ricevute. Riferimenti in conflitto rendono inconcludenti entrambi i tentativi anche dopo riapertura dello stesso journal. Le ricevute storiche prive dell’indice restano leggibili quando il journal non conosce conflitti; il codice non certifica l’unicità di quel pregresso. Una ricevuta diversa per lo stesso tentativo non sovrascrive quella salvata; il codice Python può riaprire la ricevuta locale per operazione e intento senza esporre l’ID grezzo; non è uno strumento MCP. Se manca una ricevuta valida, l'operazione resta ambigua: il sistema non ritenta né la promuove a esecuzione confermata. L'esistenza della ricevuta non prova l'esecuzione, non collega automaticamente una riga di registro e non sostituisce la riconciliazione del saldo.

## Riscontro del registro, senza modifica dello stato

Il metodo Python locale `EvidenceStore.observe_sim_trade_reference` rilegge una ricevuta già registrata e cerca il suo identificativo hash in una sola pagina del registro SIM, con agente autenticato, UUID di mercato e finestra UTC esplicita di massimo 24 ore. Verifica mercato, esito, azione e quantità disponibile (mai superiore alle quote richieste in una SELL). Una corrispondenza segnala soltanto il legame con la voce osservata; una pagina incompleta, una quantità ignota o una mancata corrispondenza non provano un rifiuto. Non espone l'identificativo grezzo, non ritenta alcun ordine, non aggiorna il journal e non certifica saldo, posizione, P&L o commissioni. Non è esposto via MCP.

Il confronto contabile Python `compare_sim_accounting` usa il nucleo monetario comune: distingue $SIM e quote del singolo esito, controlla separatamente delta di saldo e posizione BUY/SELL con aritmetica esatta e usa soltanto una commissione effettivamente osservata. Una voce o una commissione mancante non valgono zero, nemmeno se il provider omette posizioni minime. Non attesta l'origine o la cronologia delle osservazioni, non calcola P&L in assenza del costo d'ingresso e non aggiorna lo stato di un ordine.

`observe_sim_accounting` raccoglie in Python, senza invii, saldo e posizione SIM in due letture distinte con autenticazione dell’agente, hash dell’intento e orari UTC locali. Non presume che le due letture siano atomiche o che la causa del delta sia l’ordine. Preserva uno zero solo quando il provider lo riporta nella posizione dello stesso mercato ed esito; una riga omessa resta sconosciuta. Non salva né espone la rilevazione via MCP.

`EvidenceStore.capture_sim_accounting` aggiunge una ricevuta con
proiezione contabile e fase osservata, legate al digest dell’intento.
Richiede un intento `PREPARED` prima del tentativo oppure un tentativo
`AMBIGUOUS` con ricevuta persistente di invio per la fase successiva.
Rilegge il checkpoint prima e dopo le due GET; se lo stato cambia durante
la lettura, non pubblica la ricevuta. I file owner-only sono distinti per
fase e per origine fixture/provider, e non sovrascrivono una proiezione
diversa. Gli importi esatti restano nella directory privata e non vanno
pubblicati. Conservare separatamente il riferimento SHA-256 per riaprire
la prova con `read_sim_accounting`; il digest non è una firma del provider.
Il metodo non emette un verdetto, non attesta un riempimento o la causa
del delta, e non cambia lo stato del journal.

In STDIO il flag esplicito `--sim-provider-accounting` abilita la raccolta
privata per l’intento SIM non-dry-run già qualificato; è disattivato per
default e non concede permessi. BUY e SELL acquisiscono la rilevazione
prima della claim durevole e la seconda solo se l’ack è già sul disco.
Se la prima cattura fallisce il percorso non procede alla claim; se la
seconda fallisce conserva l’ack e restituisce lo stato pendente con
avviso. Due letture distinte per fase, con verifiche di identità; nessun
dato contabile aggiuntivo nei risultati MCP. Un’interruzione dopo il
salvataggio della prima osservazione può lasciare una prova già
presente: non sovrascriverla né presumere che sia lecito ritentare.
Il flag non verifica il registro, non riconcilia saldo o commissioni
in automatico e non prova l’esecuzione autentica.

`read_sim_accounting_pair` recupera due ricevute già registrate, con
riferimenti hash distinti per fase, e verifica intento, account, mercato,
esito, denominazioni e orari UTC locali non sovrapposti. Restituisce
due osservazioni contabili, non un verdetto. La sequenza locale non
dimostra il momento del fill, l'assenza di operazioni concorrenti o la
causa delle variazioni; prima di una riconciliazione serve ancora il
riscontro del registro e degli importi effettivi. Nessun aggiornamento al
journal o nuovo invio.

`compare_sim_trade_observations` confronta il delta di posizione con le
quote della riga del registro legata all'hash della ricevuta. La riga
deve ricadere nominalmente tra la prima lettura della posizione e l’inizio della seconda osservazione. Il registro deve coprire l’intero intervallo dalla fine della prima GET del saldo alla fine della seconda GET della posizione, incluse entrambe le letture della posizione. Un’operazione concorrente sullo stesso esito in quel tratto rende il confronto inconcludente. I timestamp sono confrontati al nanosecondo. Il clock locale non è sincronizzato
con il provider in questa prova: la coincidenza temporale non dimostra
causalità. Il costo del registro non è assunto lordo o netto e le
commissioni non sono presunte nulle. Il riscontro del saldo resta
sconosciuto. La funzione restituisce solo un riscontro parziale e non
cambia lo stato, pubblica strumenti o invia ordini.

`--sim-provider-accounting` conserva separatamente anche l’indice
locale delle due ricevute complete, con i due hash, scope, intento
e hash dell’ack già persistito. È immutabile nella stessa directory
privata; non contiene saldi, quote o identificativi grezzi. Dopo il
riavvio `reopen_indexed_sim_accounting` verifica l’indice contro
l’ack del journal e controlla i due preimage contro i digest salvati.
Indice assente, incompleto o modificato non prova nulla. Una
riscrittura coerente di tutti i file da parte del proprietario non
è esclusa: questa è custodia locale, non una firma o un ancoraggio
indipendente. Nessun nuovo strumento MCP, invio, retry o verdetto.

La funzione locale in sola lettura
`compare_indexed_sim_trade_observations` recupera indice e ricevute,
poi confronta la posizione con una pagina di registro SIM entro una
finestra dichiarata. Se la custodia non passa, non legge il provider.
Non elenca le ricevute, non è uno strumento MCP, non scrive nel
journal e non conclude saldo, commissioni o esecuzione.

Il controllo aritmetico del lifecycle riceve dall’osservatore il numero di occorrenze della transazione nel registro completo per l’intervallo. Respinge conteggi mancanti o diversi da uno. In BUY il valore confrontato con la richiesta è l’addebito totale, lordo più commissione, mentre in SELL il valore è il numero di quote. Lo stato di riempimento totale richiede anche lo stato `filled` proveniente dall’osservazione. Questo percorso qualifica solo input normalizzati e resta in sola lettura.

Il cashout verifica saldi, quote e commissioni esatte anche con un contesto Decimal ridotto. La costruzione dell’adattatore verifica l’abbinamento locale del trasporto e delle credenziali. Il preflight provider avviene prima di leggere la posizione e di nuovo ai confini dell’intento e dell’invio.

## Limiti cumulativi e confronto dopo la ricevuta

Alla creazione con `issue_sim_strategy_grant` impostare facoltativamente `total_buy_sim` in valuta virtuale e `total_sell_shares` in quote. Restano necessari i rispettivi massimali per ordine. Il journal somma esattamente le richieste acquisite, anche dopo timeout o riavvio. La revoca impedisce nuovi tentativi. I grant precedenti conservano i limiti originari.

Con `--sim-provider-accounting`, dopo il salvataggio della coppia di osservazioni, STDIO rilegge l’indice e consulta una pagina dello storico SIM filtrata per agente, mercato e intervallo UTC. In `warnings`, `matched` indica una variazione di quote coerente e `mismatch` una discordanza. Una pagina incompleta, operazioni concorrenti o dati indisponibili impediscono di concludere il confronto. Conservare il journal e le ricevute per il riesame senza ripetere il POST. Lo stato rimane `pending` perché la pagina non certifica l’addebito netto o il ricavo, la commissione e il P&L.

Prima di attivare budget cumulativi aggiornare tutti i processi. I nuovi ID budget_b_, budget_s_ e budget_bs_ identificano rispettivamente BUY, SELL ed entrambi. I lettori precedenti li rifiutano. Revocare e riemettere eventuali grant cumulativi sperimentali creati con 1589de7 prima di usare versioni miste.
