# CW-INV2 — controllo inverso V3-07–16

Base main 8e0814ad2b0eba6c7163de25e9c28dea3fe97648. [Traccia](V3_07_16_INVENTORY_REVERSE_TRACE.csv): 189 righe fonte, di cui 53 join REST per metodo/path e 106 simboli esatti nel pin SDK. Le altre includono contratti, componenti, nomi storici o tool: non sono tutte funzioni mancanti. La V3-13 è trasversale e non ha righe tool proprie: non è esclusa dalla riconciliazione. Lane e nomi dei file sorgente non hanno valore di autorizzazione o certificazione.

| Scheda | Requisiti distinti da preservare e prova candidata |
|---|---|
| V3-07 | Chiusura parziale e totale 2/2 casi idonei entro tolleranza predefinita; zero fill dedotti da ACK. 102-C/DEMO-SIM-RELEASE per SIM Piero; C111-OWNSIM per PAPER; doppio settlement e payout virtuale da distinguere da riscatto. |
| V3-08 | Esiti disgiunti, Others/quote/fee, zero esiti ambigui considerati esaustivi. Allocazione e preview catalogo non provano esecuzione per leg. R101-RUNTIME locale; FU-98-B2 condizionale e R104-EXACT-DUTCH specifico Kalshi. |
| V3-09 | TIF per modalità, cancel/fill race, scadenze, zero overfill e duplicati, risultati per leg. Lo storico cita rollback batch come caso di test: Simmer non lo promette. Conservare il test negativo di assenza rollback, recovery per leg e blocco reinvio cieco. FU-98-B1/B3/B4. |
| V3-10 | Lettura soglie, trigger fuori scope zero, kill switch verificato, default discordanti e dati stantii. Trigger non equivale a fill o supporto scrittura. FU-98-B7-PROJECTION per lettura, FU-98-B5+B6 solo dove supportati e R101-RUNTIME per stop locali. |
| V3-11 | Idempotenza/replay, gap, backpressure, provenienza e autenticità notifiche. Zero duplicati e zero credenziali esposte; provider webhook non deducibile da stream interno. R103/R103-RECOVERY; chiamate di registrazione e invio di test non equivalgono a letture. |
| V3-12 | Isolamento dei namespace e delle strategie, concorrenza, quote per chiave. Due identità provider sono un caso storico subordinato a piano e mandato, non autorizzano creazione o uso QA in una prova Piero; test offline isolato in MP-LEDGER-ATTR/R101-RUNTIME e amministrazione U-98-ADMIN. |
| V3-13 | Default deny e owner per ogni categoria sottoposta a gate; nessuna firma, broadcast, collegamento reale o spesa. U-98-ADMIN e HARD-FINAL per controllo/prova; nessuna implementazione finanziaria implicita. |
| V3-14 | Tre replay stessi input e digest, zero drift non spiegato, zero rete in modalità offline. Dati autentici di sola lettura ove autorizzati sono confronto, non PASS SIM. R101-BACKTEST; esperimenti ospitati restano separati. |
| V3-15 | Registry allowlist, schema e discovery per tutti gli strumenti esposti, zero stdout non JSON e zero tool non approvati. FU-98-B7/FU-98-A: avvio/terminazione, env e launcher; niente promozione da presenza statica. |
| V3-16 | Qualificare ogni client dichiarato per versione e trasporto con chiamata effettiva; separare auth failure, scope e rollback sessione. U-98-INSTALL/HRM-05, poi gate per capacità. Un client qualificato non trasferisce il risultato a un altro. |

Nessuna nuova certificazione e nessuna aggiunta al DAG in questa tranche. Seguono V3-17–26, controllo #88 e consolidamento.
