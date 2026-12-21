# U22 — SX-RFQ: isolamento QA e dipendenze aperte

Unità 22 del DAG, issue #115. Il solo pacchetto QA esplicito, non installato nel
bootstrap MCP normale né in HTTP, espone due schemi/handler alternativi:
`sm_sx_rfq_qa_maker` e `sm_sx_rfq_qa_taker`. Per ogni binding fidato ne viene
esposto uno solo. Il processo locale usa dati sintetici e non dispone di un
trasporto di invio, firme, ordini, azioni contabili o scritture.

| Elemento | Evidenza offline | Stato autentico |
|---|---|---|
| Feed `parlay_markets:global` | Forma parent, token, gambe ordinate con lati booleani, pseudonimo non restituito; assenze documentate di request size e chain version conservate | NOT_RUN |
| Parent esistente | Hash, gambe e token corrispondenti; conto, profilo, chain Toronto e scope QA vincolati; fonte esplicita di secondi Unix, scadenza esclusiva e freschezza della fotografia | NOT_RUN |
| Maker | Vista `GTC` e commissione maker esclusivamente dai dati sintetici del conto | TOR-RFQ-MAKER NOT_RUN |
| Taker | Vista `IOC`/`FOK` e commissione taker dal conto; nessuna scelta o promessa di fill/maker specifico | TOR-RFQ-TAKER-EXISTING NOT_RUN |
| Quote | Conteggio osservato dalla fixture parent, anche zero; non è promessa di liquidità, accettazione o esecuzione | NOT_RUN |
| Creazione lato bettor | Nessuno schema o handler | TOR-RFQ-BETTOR-CREATE contratto pubblico non verificato |
| VOID/PUSH | Esplicitamente irrisolto, nessuna contabilizzazione | NOT_RUN |
| TOR-SINGLES | Nessun cambiamento prodotto da questa unità | NOT_RUN, prerequisito dei gate RFQ |

Il clock e la soglia di freschezza sono valori di scenario fissati nel bootstrap,
non parametri MCP o orari acquisiti dal feed. La scadenza viene dal parent, mai
dedotta come ricezione del messaggio + 60 secondi. `requestSize` resta un dato
informativo, non un tetto; `chainVersion` non abilita reti o ambienti. La commissione
sul profitto è una frazione esatta per ruolo: campo mancante resta sconosciuto,
null esplicito dalla fixture significa zero. La fixture non calcola la riscossione
né dimostra l'effettiva tariffa Toronto. Nessun fallback e nessuna route UI.
Questi strumenti non attestano un'identità reale, l'abilitazione del provider o
la disponibilità del parent su Toronto. Attivazione operativa solo dopo i
rispettivi gate del proprietario, senza riutilizzare il bootstrap di QA.

Riferimenti ufficiali: [canale](https://docs.sx.bet/api-reference/channel-parlay-requests),
[parent](https://docs.sx.bet/api-reference/parlay-markets),
[ruoli](https://docs.sx.bet/developers/parlays), [lato maker](https://docs.sx.bet/developers/market-making-parlays),
[TIF](https://docs.sx.bet/developers/time-in-force) e [commissioni](https://docs.sx.bet/developers/fees).
[Analisi e divergenze](SX_BET_RFQ_FEE_RECONCILIATION.md);
[gate](E_SX_TORONTO_SUBGATE_DEPENDENCIES.csv).
