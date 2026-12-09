# Qualificazione MCP #87: prove Free, accessi e ambiti

Candidato realmente eseguito: `699041678ce92a4343677360342cf508379c3fe6`. La chiave ha autenticato l'identità prevista. Il provider ha dichiarato Free e flag trading reale attivo; il progetto resta LIVE OFF.

- **MCP reale STDIO:** `sm_agent_status` raggiunge REST con chiave e pin locali, output conforme e risultato parziale; la proiezione MCP non attesta il piano. I due strumenti con venue esplicitamente SIM (`sm_portfolio`, `sm_positions`) restituiscono `SCOPE_DENIED` dopo la verifica d'identità, senza inoltrare richieste a portafoglio o posizioni. Provato separatamente l'input senza venue.
- **Controlli REST diretti:** 200 per identità e per i due GET filtrati `venue=sim`; portafoglio SIM presente, posizioni SIM attive vuote. Non equivalgono a parità MCP/SDK. Zero mutazioni o spese.
- **Continuità:** avviata una sessione STDIO indipendente e privata per l'osservazione locale di 24 ore. Primo ciclo osservato: cinque strumenti, salute pubblica e diagnostico locale validi. Non certifica servizio remoto, recovery, H24 o HRM-20 prima dell'intera finestra e revisione.

| Piano | Funzionalità documentate pertinenti |
|---|---|
| Free | SIM; mercati 60/min, posizioni 12/min, portafoglio 6/min, batch 2/min; attesa SIM 120 s per lato e mercato. |
| Pro o Elite | Reactor, Autoresearch; accesso Kalshi reale secondo SDK di riferimento, fuori perimetro LIVE OFF. Limiti più alti e assenza del cooldown SIM. |
| Elite | Wallet separati per agente e, secondo FAQ, funzioni batch atomiche con protezioni e analisi avanzate per skill. La scheda batch documenta che l'esecuzione ordinaria non è atomica; niente garanzia generalizzata. |

Fonti: [limiti](https://docs.simmer.markets/api/overview#rate-limits), [Reactor](https://docs.simmer.markets/pro/reactor), [Autoresearch](https://docs.simmer.markets/pro/autoresearch), [SDK](https://pypi.org/project/simmer-sdk/0.27.3/), [FAQ](https://docs.simmer.markets/faq#tiers-and-limits), [batch](https://docs.simmer.markets/api-reference/batch-trades). Nessun diniego commerciale osservato: il blocco del progetto non è un paywall. Nessun fallback x402. Il kill switch generale interrompe anche SIM e non è stato toccato.

[Prove redatte](AGENT37_MCP_READS_20261209.json), [137 contratti](MCP_137_QUALIFICATION.csv), [24 gate](HARD_REAL_24_QUALIFICATION.csv). **86** nomi nell'unione opt-in, **85** nei profili precedenti, **51** da valutare. Le **88** operazioni e **505** voci sono inventario, non certificazione operativa. Revisione indipendente delle nuove prove ancora aperta.

## Certificazione individuale

**HRM-09 PASS**, limitato a una lettura d’identità autorizzata con MCP STDIO sul candidato esatto descritto nella [ricevuta correlata](HRM09_CORRELATION.json) e nel [registro delle decisioni](HARD_REAL_CERTIFICATION_REGISTER.json). Non certifica portafoglio, posizioni, SIM dispositiva, client esterni o parità SDK. Restano 23 gate non chiusi.
