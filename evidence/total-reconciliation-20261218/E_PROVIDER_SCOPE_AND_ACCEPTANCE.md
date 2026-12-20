# E-BOUND1 — Confini dei provider e casi di accettazione

Base esaminata: `main@8e0814ad2b0eba6c7163de25e9c28dea3fe97648`, mandato #113 e contratti #103/#104. Il [DAG candidato](E_EXECUTION_DAG_CANDIDATE.csv) è la proposta corrente; il [piano precedente](E_MASTER_PR_EXECUTION_PLAN.csv) resta evidenza storica, non una seconda sequenza da eseguire. È in attesa di correzioni, revisione e approvazione del proprietario. Non si aggiungono PR in questa tranche.

## E-01: ownership primaria, non doppia implementazione

| Unità | Include | Esclude | Output riusato |
|---|---|---|---|
| C111-INDEP | REST pubblico Polymarket diretto, catalogo, identificativi, snapshot del book e storico accessibile | Socket, replay, matching PAPER, routing via Simmer e ordini | Binding pubblico e snapshot per POLY-WS-PAPER |
| POLY-WS-PAPER | Socket Market/Sports dove qualificati, normalizzazione, recovery e riconciliazione con REST; alimentazione PAPER/esposizione di sola lettura | Secondo adattatore REST o implementazione duplicata del motore PAPER; produzione, ordini e fallback | Riusa C111-INDEP, R103-RECOVERY, C111-OWNSIM |
| R104 | Letture REST dirette Kalshi, profili/identità, separazione produzione/Demo; SDK di lettura soltanto dove documentato e pertinente | Sottoscrizioni, scritture, liquidazione tokenizzata, esecuzione via Simmer | Identificativi, catalogo e snapshot per R104-WS e R104-DEMO |
| R104-WS | Connessioni e sottoscrizioni dirette, permessi, delta/gap/checkpoint, provenienza; profili distinti | Ordini Demo, implementazione REST, servizi Solana | Fonte eventi diretta riusata da R104-DEMO |
| R104-DEMO | Ciclo applicativo Demo consentito, binding MCP e qualifica; nessun invio finché non autorizzato | Secondo catalogo REST/secondo collector; produzione; tokenizzazione | Gate Demo a monte degli esatti, non evidenza che siano offerti |
| R104-EXACT-DUTCH / R104-TOKEN-LEGACY | Esatti Demo e dutching per leg in una corsia; continuità DFlow/Solana separata e condizionale nell'altra | Nessuna dipendenza dal tokenizzato per il Demo; nessuna disponibilità degli esatti dedotta dal catalogo generico | Evidenze per mercato, ambiente e capacità |

## E-03: scenario #113 su VPS pulita

1. Installazione da clone pulito su VPS Linux supportata, senza OpenClaw/Agent37, account, chiave o SDK Simmer nel profilo comune. Bloccare e osservare l'egress verso Simmer; registrare versione, SHA e inventario delle componenti senza segreti.
2. Da MCP collegato per la sola inizializzazione, scegliere un mercato pubblicamente disponibile da una fonte diretta, verificare book e freschezza. Nell'ambiente PAPER avviare due strategie sullo stesso esito e con parametri coincidenti, ma intenti distinti. Eseguire un cashout parziale **solo PAPER** della prima. Controllare che le quote della seconda e le eventuali quote manuali non cambino.
3. Chiudere i client e riavviare il processo. Verificare che posizioni, quote, ordini, saldi, journal, parziale e attribuzione siano ricostruiti esattamente; zero ordini esterni, zero tentativi verso Simmer a plugin spento. Provare crash fra journal e conferma locale, senza ripetere l'intento ricostruito.
4. Ripetere con l'adattatore Simmer abilitato ma indisponibile (timeout o fault controllato), segnalando la corsia degradata senza interrompere quelle indipendenti e senza sostituzione di fonte. Il controllo di indisponibilità modellato non certifica l'effettiva disponibilità del provider.
5. Eseguire soak isolato di almeno 24 ore senza client AI, con protocollo, soglie e limiti di risorse registrati prima, e risultati separati da ogni prova autentica del provider. HARD-FINAL coordina il caso; installazione, ledger, scheduler e collector portano le rispettive prove, non una nuova unità duplicata.

## E-03: scenario #103 H24 senza chat

- Prima dell'inizio fissare per ciascun provider/feed/ambiente durata minima di **24 ore continuative**, mercati e fasce attesi, budget risorse e soglie numeriche di latenza, freschezza, gap, ritardo di riconnessione e frequenza di campionamento, motivate rispetto al contratto e al carico. Nessuna soglia nota per un feed va implicitamente estesa ad altri. Se le soglie o la copertura non sono fissate prima, esito NOT_RUN, non PASS.
- Evidenza per feed: finestre in UTC, timestamp upstream/ricezione/pubblicazione, connessioni e attività distinte, snapshot iniziale, hash/versione o limite di confronto, lacune e riconnessioni, rivisita REST, risorse e buchi di osservazione. Test attesi: nessun intento d’esecuzione autorizzato sulla base di un book obsoleto; nessun writer doppio; gap non recuperabile esposto come degradato, non trasformato in buchi invisibili.
- I candidati al primo ciclo sono SX-V3-REALTIME → SX-TORONTO-CERT per SX, R104-WS → R104-DEMO per il profilo Demo Kalshi e POLY-WS-PAPER per pubblico Polymarket. La finestra Simmer è distinta e subordinata alla disponibilità delle superfici qualificate; nessuna duplicazione dei controlli storici #111. Ogni corsia autentica necessita autorizzazione pertinente e disponibilità. Il test locale R103/R103-RECOVERY non è una prova H24 di tutti i feed.
- Separare con una matrice canale × MCP/REST/SDK/dashboard/strategie: snapshot, stream se previsto, freshness, dato obsoleto, riavvio e risultato. La raccolta avviene a chat disconnesse; la verifica di lettura dei client avviene prima e dopo o su lato server. Nessun requisito di push verso una chat disconnessa.
- Nessun test eseguito in #114. Completano E-03/F-03 ancora la codifica nel DAG degli archi RFQ per ruolo, le condizioni Safe e la verifica separata dei client reali. Nessun rischio presentato come exploit e nessuna operazione di rete mutativa.
