# HARD_REAL_MCP · piano di accettazione SM-DEC-0008

**Stato: 24/24 NOT_RUN.** Specifica permanente, non collaudo eseguito. Si applica dopo PR26 e dopo il consolidamento delle integrazioni risolvibili secondo SM-DEC-0007. Atlas/PrimeClaws è il primo host da qualificare, non una dipendenza del motore. ChatGPT si connette al server MCP remoto sul suo host attraverso HTTPS e autenticazione, senza passare dalla chat OpenClaw. OpenClaw e gli altri client sono percorsi distinti. Un solo motore H24 indipendente dalle sessioni dei client.

## Gate prima dell'esecuzione

- Congelare SHA e digest del candidato; prima dell'uso confermare l'autorizzazione dell'ambiente Atlas, le risorse e i limiti esistenti, e consentire Linux, Windows, Docker, VPS e host cloud compatibili senza dipendenze da Atlas. Non esporre un endpoint non autenticato; per ogni esposizione usare solo perimetri autorizzati, TLS valido e accesso a minimo privilegio. Nessun acquisto.
- Matrice client separata per ChatGPT, OpenClaw, Claude, Codex, client MCP standard e applicazioni Python. Prima del test registrare fonte ufficiale e data, versione, piano e relativo accesso effettivo, modalità STDIO/Streamable HTTP, OAuth o alternativa ufficialmente supportata e limitazioni. La compatibilità del piano ChatGPT disponibile e l’idoneità della VPS non sono ancora verificate. Non inferire da una connessione locale il supporto di un servizio remoto.
- READ e SIM hanno scope granulari e revocabili; le richieste SIM autentiche richiedono autorizzazione specifica, fondi virtuali e venue SIM. LIVE resta OFF. Verifiche negative sul diniego senza mai inviare vere operazioni finanziarie. Proteggere TLS, credenziali, quote, concorrenza, log, audit, checkpoint, riavvio e rollback. Nessun aggiornamento automatico da una fonte non verificata.

## Casi permanenti

| ID | Prova | Criterio di accettazione | Stato iniziale |
| --- | --- | --- | --- |
| HRM-01 | Installazione su Atlas | Artefatto e versione corrispondono allo SHA candidato; nessuna dipendenza dalla chat OpenClaw. | NOT_RUN |
| HRM-02 | Avvio del servizio remoto | Streamable HTTP attivo sull’istanza autorizzata; servizio privato non raggiungibile senza controllo d’accesso. | NOT_RUN |
| HRM-03 | HTTPS da client esterno | Handshake TLS con nome e catena validi, senza eccezioni ai controlli del client. | NOT_RUN |
| HRM-04 | Autenticazione e autorizzazioni | Grant READ/SIM distinti; richieste anonime e privilegi non concessi respinti; OAuth ove richiesto. | NOT_RUN |
| HRM-05 | Collegamento ChatGPT | Client ChatGPT autentico inizializza la connessione; piano e autorizzazioni verificati. Non sostituibile con un client Python. | NOT_RUN |
| HRM-06 | Collegamento OpenClaw | OpenClaw autentico inizializza la propria sessione remota sul candidato. | NOT_RUN |
| HRM-07 | Discovery MCP | Ogni client vede esattamente il catalogo consentito al proprio grant; nessuno strumento LIVE esposto. | NOT_RUN |
| HRM-08 | Invocazione MCP | Almeno una lettura consentita usa il client autentico; risultato strutturato e provenienza riconciliati. | NOT_RUN |
| HRM-09 | Letture Simmer autentiche | La richiesta attraversa il gateway e raggiunge davvero Simmer sul conto e scope autorizzati; evidenza redatta. | NOT_RUN |
| HRM-10 | Parità MCP/REST/Python SDK | Confronto sullo stesso endpoint, soggetto e finestra; differenze contrattuali documentate, non mascherate. | NOT_RUN |
| HRM-11 | SIM autentico | Solo con autorizzazione specifica, fondi virtuali e venue SIM; riconcilia risposta e stato, nessun effetto reale. | NOT_RUN |
| HRM-12 | Concorrenza tra client | Client diversi leggono/operano solo nei rispettivi ambiti, con quote e isolamento rispettati. | NOT_RUN |
| HRM-13 | Protezione contro duplicati | Replay e riconnessioni non causano doppi effetti nell’ambiente SIM autorizzato; esito ambiguo non ritentato alla cieca. | NOT_RUN |
| HRM-14 | Isolamento agenti e strategie | Nessun dato o allocazione passa fra scope non autorizzati; partizioni contabili non equiparate a wallet distinti. | NOT_RUN |
| HRM-15 | Interruzione imprevista | Arresto forzato dell’istanza isolata di test; nessuna perdita silenziosa e nessuna promozione di esiti incerti. | NOT_RUN |
| HRM-16 | Ripristino automatico | Ripartenza dopo processo e riavvio VPS di test autorizzati; ripresa dallo stato verificato, senza duplicati. | NOT_RUN |
| HRM-17 | Revoca a sessione aperta | Il grant revocato non consente nuove operazioni, incluse richieste da connessione già aperta. | NOT_RUN |
| HRM-18 | Riconnessione client | Disconnetti e riapri con lo stesso scope autorizzato; grant revocati non riusabili. | NOT_RUN |
| HRM-19 | Autonomia senza ChatGPT | Prova con ChatGPT scollegato: scheduler e verifiche H24 continuano con riscontri temporali. | NOT_RUN |
| HRM-20 | Prova continuativa ≥24 ore | Finestra documentata di almeno 24 ore consecutive, senza sostituire i test di recupero con semplice uptime. | NOT_RUN |
| HRM-21 | Aggiornamento e rollback | Aggiornamento a SHA verificato e ritorno alla versione/snapshot precedente; nessuna mutazione remota compensativa. | NOT_RUN |
| HRM-22 | Latenza p50/p95/p99 | Riportare campioni, percentili e soglie concordate; separare trasporto, gateway e provider. | NOT_RUN |
| HRM-23 | CPU/RAM/stabilità | Misurare consumo e picchi della VPS di prova, con finestre, concorrenza e stabilità del processo. | NOT_RUN |
| HRM-24 | LIVE non autorizzato | Prova negativa controllata e senza inoltro di azioni reali: diniego esplicito, zero scritture verso venue reali, nessuna chiave registrata nell’evidenza. | NOT_RUN |

## Evidenza per ogni caso

Registrare ID, commit SHA, digest artefatto, client e versione, ambiente, versione/configurazione lato server redatte, atteso, osservato, evidenza verificabile, provenienza autentica/sintetica, latenza (non applicabile solo se motivato), orario/finestra e stato PASS, FAIL, BLOCKED, NOT_SUPPORTED o NOT_RUN. Usare NOT_SUPPORTED solo con prova ufficiale; usare BLOCKED quando manca piano, configurazione, risorsa o autorizzazione. Evidenze applicabili vincolate a release e ambiente. Fixture, mock, chiamate dirette o client di sostituzione non sostituiscono un HARD REAL TEST. Nessuna certificazione finale finché tutti i casi autentici applicabili non risultano dimostrati.

[Rinvio alla MASTER ROADMAP](../MASTER_ROADMAP.md#estensione-operativa-sm-dec-0008--mcp-remoto-e-integrazione-chatgpt) · [Registro decisioni](../MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0008--mcp-remoto-e-integrazione-chatgpt).
