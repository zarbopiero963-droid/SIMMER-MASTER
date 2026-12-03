# MASTER DECISIONI DEL PROPRIETARIO

## SM-DEC-0001 · Simmer Pro e wallet gestito

- **Stato:** ACTIVE fino a esplicita revoca del proprietario.
- **Data e provenienza:** 3 dicembre 2026, istruzione diretta di Piero Zarbo nella conversazione di progetto ChatGPT (UTC+01:00).
- **Baseline immutata:** [Roadmap V3.1 congelata](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0078ab90310c6bcb4ac3f9d722b2bad818f95b/MASTER_ROADMAP.md). Questa decisione è un addendum, non riscrive il commit congelato né rimuove capacità.
- **PR interessate:** PR01–PR26; verifiche trasversali Free/Pro/Elite. In particolare PR05–PR10 (idempotenza, ordini, portafoglio, esposizione), PR12 (multi-agent/strategia), PR13 (confine wallet e riscatto reale), PR15–PR18 (gateway, collaudo e operatività), PR19–PR26 (wallet, firma, P&L, settlement, venue e gate finanziari).
- **Tracciabilità:** [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2) · [Roadmap](MASTER_ROADMAP.md) · [Governance](roadmap/GOVERNANCE.md) · [Matrice piani](PLAN_REQUIREMENTS_MATRIX.csv) · [Schede esecutive](roadmap/pr_specs).

### Testo della decisione autorizzata

> SIMMER MASTER — CONFIGURAZIONE OPERATIVA INIZIALE
>
> Mantieni integralmente lo sviluppo delle 26 PR previste dalla roadmap V3.1, senza eliminare alcuna funzionalità.
>
> La configurazione operativa iniziale deve essere compatibile con il piano Simmer Pro da 19 USD/mese.
>
> Wallet
>
> - Utilizzare come configurazione predefinita il wallet gestito direttamente da Simmer.
> - Consentire a più agenti e strategie di utilizzare il wallet Simmer condiviso, nei limiti supportati dal provider.
> - Separare contabilmente operazioni, esposizione, rischio e risultati di ciascun agente.
> - Gestire il capitale condiviso evitando sovrapposizioni, doppie allocazioni e conflitti tra agenti.
> - Implementare integralmente le funzionalità wallet delle PR19–PR26, mantenendo disabilitate quelle relative ai wallet privati e ai wallet dedicati per singolo agente.
> - Rendere queste funzionalità attivabili successivamente tramite configurazione e autorizzazione esplicita, senza riscrivere il software.
>
> Compatibilità operativa
>
> Verificare tutte le funzionalità rispetto ai piani Free, Pro ed Elite, indicando chiaramente quelle disponibili con il piano Pro.
>
> Il software deve supportare SIM e LIVE con il wallet gestito Simmer, senza richiedere obbligatoriamente wallet esterni o dedicati.
>
> La modalità LIVE deve rimanere disabilitata fino alla certificazione finale e alla mia esplicita autorizzazione.
>
> Non acquistare abbonamenti, non effettuare depositi e non utilizzare denaro reale durante lo sviluppo.
>
> Prosegui autonomamente fino alla PR26, senza interrompere il lavoro per questo mandato integrativo.
>
> SIMMER MASTER — MASTER DECISIONE DEL PROPRIETARIO
>
> Configurazione operativa iniziale: Simmer Pro e wallet gestito
>
> Registra integralmente questa decisione nel documento ufficiale MASTER DECISIONI DEL PROPRIETARIO su GitHub, nella MASTER ISSUE e nei riferimenti pertinenti della roadmap V3.1.
>
> Questa decisione è permanente e vincolante fino a mia esplicita revoca.
>
> 1. Sviluppo integrale
>
> - Confermo lo sviluppo completo di tutte le 26 PR.
> - Nessuna funzionalità deve essere eliminata, ridotta o rinviata a una futura roadmap.
> - Le PR19–PR26 devono essere sviluppate integralmente.
>
> 2. Configurazione operativa predefinita
>
> La prima versione operativa di SIMMER MASTER deve utilizzare:
>
> - Piano Simmer Pro da 19 USD/mese.
> - Wallet gestito direttamente da Simmer.
> - Modalità SIM.
> - Modalità LIVE, attivabile esclusivamente dopo certificazione e mia autorizzazione.
> - Più agenti e strategie sul wallet gestito Simmer, nei limiti effettivamente supportati dal provider.
>
> 3. Funzionalità inizialmente disabilitate
>
> Devono essere implementate, collaudate dove possibile in sicurezza, ma disabilitate per impostazione predefinita:
>
> - Wallet privati.
> - Wallet esterni.
> - Wallet dedicati per ogni agente.
> - Gestione autonoma delle chiavi private.
> - Firma autonoma tramite wallet esterni.
> - Funzionalità che richiedono obbligatoriamente il piano Elite.
>
> La futura attivazione deve essere possibile tramite configurazione e autorizzazione esplicita, senza modifiche strutturali al software.
>
> 4. Gestione del capitale condiviso
>
> Implementare:
>
> - Contabilità separata per agente e strategia.
> - Budget personalizzati.
> - Limiti di esposizione individuali e globali.
> - Profitto e perdita per agente.
> - Prenotazione del capitale disponibile.
> - Prevenzione della doppia allocazione.
> - Gestione della concorrenza tra agenti.
> - Riconciliazione centralizzata del wallet Simmer.
>
> La separazione contabile interna non deve essere presentata come separazione effettiva dei fondi in wallet indipendenti.
>
> 5. Compatibilità Simmer Pro
>
> Verificare e documentare per ogni funzionalità:
>
> - Disponibilità Free, Pro ed Elite.
> - Compatibilità SIM e LIVE.
> - Compatibilità con wallet gestito Simmer.
> - Eventuali limitazioni API.
> - Rate limit.
> - Numero di agenti consentiti.
> - Limiti operativi e finanziari.
> - Eventuali dipendenze da wallet esterni o dedicati.
>
> L'obiettivo è ottenere la massima operatività possibile con il solo piano Pro da 19 USD/mese, senza promettere funzionalità non supportate dal provider.
>
> 6. Vincoli permanenti
>
> - Nessun acquisto automatico di abbonamenti.
> - Nessun deposito automatico.
> - Nessun trading reale durante lo sviluppo.
> - LIVE disabilitato fino alla certificazione finale e alla mia esplicita autorizzazione.
> - Nessuna nuova spesa.
> - Nessuna riduzione della roadmap.
> - Nessuna interruzione dello sviluppo autonomo.
>
> 7. Registrazione ufficiale
>
> Assegna a questa decisione un identificativo univoco nel registro MASTER DECISIONI DEL PROPRIETARIO.
>
> Registra:
>
> - Testo integrale della decisione.
> - Data e provenienza dell'autorizzazione.
> - Stato ACTIVE.
> - PR interessate.
> - Requisiti di implementazione.
> - Criteri di collaudo.
> - Riferimenti incrociati alla roadmap V3.1.
>
> Pubblica il commit su GitHub e comunicami il link permanente e lo SHA.
>
> Verifica la conformità delle PR già integrate e correggi eventuali incompatibilità nelle successive PR, senza perdere il lavoro completato.
>
> Continua autonomamente fino alla PR26, senza attendere ulteriori conferme ordinarie.
>
> Questa decisione integra la roadmap V3.1 e prevale sulle precedenti disposizioni incompatibili relative alla configurazione operativa iniziale, senza revocare i vincoli di sicurezza. Appena trascrivi dimmelo ed continua con il lavoro in autonomia

### Requisiti attuativi e collaudo

| Area | Requisito e prova |
| --- | --- |
| Profilo iniziale | Pro + wallet gestito come default di progetto; SIM predefinito. Il profilo Pro non è un acquisto né prova di entitlement. Nessuna dipendenza obbligatoria da wallet esterni. |
| Piano e modalità | Per ciascuna capacità registrare Free/Pro/Elite, SIM/LIVE, gestito/esterno/dedicato, costo, quota, agenti, limiti e sorgente datata. Verificare entitlement osservati senza dedurli da un 403; classificare quanto non accertato. |
| Capitale | Una fonte centrale per saldo, prenotazioni ed esposizione; attribuzione per coppia agente/strategia e riconciliazione con ricevute del wallet condiviso. Test con richieste concorrenti sullo stesso saldo: zero doppie allocazioni, zero sforamenti individuali o globali, somma delle partizioni riconciliata con il totale. |
| Recovery | In caso di timeout o esito ambiguo, mantenere la riserva finché l'esito non è riconciliato; riavvio e retry non duplicano riserve, P&L o movimenti. Testare chiusure parziali, rilasci e riconciliazione separata SIM/LIVE. |
| Wallet e autorizzazione | PR19–PR26 integre. Privati/esterni/dedicati, chiavi/firma autonoma e sole capacità Elite: implementazione e prove sicure, default OFF, con attivazione separata lato server e verifica di autorizzazione ed entitlement. L'assenza del piano non è una ragione per omettere il codice o simulare un PASS. |
| LIVE | Supporto progettato per wallet gestito dove confermato dal provider; default OFF e fail-closed. Testare il rifiuto senza attestazione della certificazione finale e senza autorizzazione esplicita del proprietario, anche in caso di override client, configurazione incompleta o cambio account. Nessuna prova con denaro reale durante lo sviluppo. |
| Evidenze | Collaudi software ordinari sul ramo di sviluppo. SIM autentico/OPENCLAW e audit fine ciclo non equivalgono a fixture. Nessun acquisto, pagamento per superare una quota, deposito o distribuzione in produzione. |

**Riferimenti provider:** [FAQ Simmer](https://docs.simmer.markets/faq) e [API overview](https://docs.simmer.markets/api/overview). La FAQ documenta Pro a 19 USD/mese con 10 agenti e cita wallet per agente nel livello Elite; non prova portata e permessi effettivi del wallet gestito per uno specifico account/venue. Separazione contabile interna ≠ segregazione dei fondi. Non trasferire al profilo iniziale dati, quote o capacità di una venue non verificata.

### Verifica di compatibilità iniziale delle PR già integrate

Verifica documentale e statica sul [ramo di sviluppo a PR08](https://github.com/zarbopiero963-droid/SIMMER-MASTER/tree/f2409df43247651882333a31856d48571b29b5d4); non è un collaudo con un account Pro.

| PR | Riscontro | Azione prevista |
| --- | --- | --- |
| PR01–PR04 | Baseline e integrazioni di lettura non richiedono wallet esterni; non provano quota, permessi o capacità di un account Pro. | Conservare i controlli; aggiungere l'evidenza distinta per piano e modalità lungo le PR pertinenti e nel collaudo finale. |
| PR05 | Il journal separa scope e idempotenza, ma **non** prenota un saldo centrale tra agenti. Uno scope locale non è un wallet separato. | Riutilizzare il journal; introdurre un ledger comune con riserva transazionale e concorrenza verificata in PR10/12/19–22. |
| PR06 | Il percorso ordini è SIM-only e la rete di scrittura non è attivabile via CLI. Il permesso corrente di un singolo intento non è un gestore multi-agent. | Preservare il limite durante lo sviluppo; applicare prenotazione e riconciliazione centralizzate prima di ogni percorso condiviso, senza rendere obbligatorio un wallet esterno. |
| PR07 | Portafoglio e cashout sono circoscritti a SIM; letture aggregate senza contratto di proprietà/credenziale osservato restano bloccate. | Non usare totali aggregati per attribuire fondi o P&L a singoli agenti. PR12/19–23 aggiungono attribuzione, ripartizione e riconciliazione, con scope provider espliciti. |
| PR08 | Correct Score e Dutching sono anteprime locali senza invio. La spesa stimata non è un impegno di capitale. | Riservare il budget solo in un percorso esplicitamente autorizzato; riconciliare ogni gamba e non inferire atomicità o riuso del saldo dopo timeout. |

**Conclusione:** nessun obbligo precedente di usare wallet privati/dedicati è stato rilevato nei flussi integrati. Il profilo Pro con budget condiviso gestito non è ancora implementato né certificato. Le lacune sopra rimangono condizioni di accettazione delle successive PR e del collaudo finale; non riducono le 26 PR e non cambiano la sequenza.
