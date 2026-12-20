# SX25 — verifica degli esempi Quickstart e Realtime

19/12/2026. Due fonti Markdown lette per intero e conformi ai digest di acquisizione. Confronto statico, nessun esempio eseguito.

## [SX-DOC-027 — Quickstart](https://docs.sx.bet/developers/quickstart.md)

| Sezione | Evidenza e criterio |
|---|---|
| Prerequisiti, URL, dipendenze, account | SDK generici HTTP/typed data/Centrifuge, non un SDK SX con parità garantita. URL di produzione negli esempi: non riusare i frammenti senza ambiente esplicito, incluse origini REST, WS e token. API key e firmatario hanno ruoli diversi. Non trattare il suggerimento di tenere segreti in file come politica del progetto; nessuna acquisizione. |
| Proxy e fondi | Provisioning UI/API, lettura proxy e lettura saldo: deployed, controllato e spendibile non sono sinonimi. Deploy e trasferimento sono mutazioni, esclusi dall'audit. |
| Catalogo cURL/JS/Python | Campioni prendono il primo risultato mainline e non dimostrano copertura paginata o gestione lista vuota; mercato non equivale a quota eseguibile. |
| Book cURL/JS/Python | Richiesta REST in prospettiva taker, lista vuota per un lato senza profondità. La visualizzazione percentuale nei due esempi è coerente con la scala dichiarata, ma usa conversioni in virgola mobile; conservare i valori originali nei percorsi contabili. Il book WebSocket è invece in prospettiva maker: non trasformare due volte. |
| FOK JS/Python | Entrambi generano e confrontano l'identificatore atteso, ma accedono al payload di esito assumendone la forma di successo. Output/digest uguale non certifica fill, fondi bloccati, settlement o assenza di esecuzione dopo perdita della risposta. Una quota vista prima non garantisce ancora profondità. FOK non è rollback del batch. |
| Stream JS/Python | Token rinnovabile, book completo, canale account legato al subject non al proxy. L'esempio stampa pubblicazioni, non qualifica integrità H24, né replay o allineamento REST. Il Quickstart descrive un suffisso errato come silenzioso, il Realtime documenta rifiuto 103: preservare come divergenza, non come prova di assenza eventi. |

## [SX-DOC-048 — Realtime overview](https://docs.sx.bet/developers/realtime-overview.md)

| Sezione | Evidenza e criterio |
|---|---|
| Panoramica e canali | Separati book, top, tape, fixture/score, mercato, attività account e RFQ. La tabella panoramica non sostituisce le reference dei singoli canali. Indirizzo account con checksum nei due esempi; manca prova della sessione autorizzata. |
| Lifecycle, global feed | Stato client e stato sottoscrizione distinti: connected non significa subscribed o dati freschi. I due esempi global consumano array, non costituiscono replay completo né proiezione universale. |
| Book JS/Python | Snapshot e pubblicazioni sono completi; confronto delle versioni lessicografico nel singolo mercato. Gli esempi hanno stato condiviso/singolo: occorre isolamento per profilo, mercato e generazione per un collector multiplo. Il seed REST dopo sottoscrizione illustrato dagli esempi è diverso dall'ordine della frase introduttiva della guida; il pattern specializzato ha precedenza progettuale, ma non è una certificazione. |
| Ordini JS/Python | Il dedup con tag opzionale vive in memoria e non è dimostrato quando il tag manca. Durante il reseed asincrono, entrambi azzerano la mappa dopo la GET: possono perdere pubblicazioni giunte nell'intervallo. Esempi a pagina singola e REST solo ordini attivi: assenza non ricostruisce il motivo terminale. Test richiesti: race seed/evento, ripresa con e senza history, paginazione, tombstone e riconciliazione degradata. |
| Auth/error/recovery | 401/403 terminali nel callback d'esempio, 429/5xx transitori; distinguere errori subscribe (100/101/102/103/106/108/109/111) da disconnect. 2500/3010 demandano esito al successivo recovery, 3500–3999 terminali secondo guida, 3008 slow consumer riconnettibile. Non dedurre perdita contabile dal solo codice, né dare per garantita la ricostruzione dallo snapshot. |

**Riuso nel piano E:** R103 / R103-RECOVERY per seed, freshness e separazione per ambiente; SX-V3-READ per convalida contratti dati e quote; SX-V3-ORDER/MP-LEDGER per terminalità e riconciliazione; SX-MCP e futura SX-TORONTO-CERT non ereditano automaticamente un PASS. Nessuna variazione al numero di PR.

**Contatori:** 154/154 del corpus Markdown fisso REVIEWED_BY_SECTION, 154/154 NOT_RUN operativamente. Non è il 100% dell'audit generale: restano 23 articoli esterni di regolamento, verifiche trasversali, roadmap e revisione indipendente.
