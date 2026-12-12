# Qualificazione futura OpenClaw / PrimeClaws–Atlas

Stato del piano: **NOT_RUN**. Non certifica la macchina PrimeClaws, il deployment Atlas, l'accesso a Simmer, alcun piano o un trade. Non attivare installazioni, connettori, account, job H24, scritture SIM o upgrade attraverso questo documento.

## Inventario e confine

Prima di una prova futura, rilevare nel runtime previsto e registrare versione e SHA disponibili di OpenClaw, versione Node/OS/immagine PrimeClaws, profilo Atlas dedicato, identità del gateway pseudonima, trasporto effettivamente supportato, versioni SDK/MCP, commit di SIMMER MASTER, digest della configurazione redatta, piano/scope effettivi e finestra UTC. Dati non osservati: `UNKNOWN`, non versione ricostruita dalla documentazione. Distinguere il gateway OpenClaw che **consuma** server MCP dalla modalità `openclaw mcp serve` che espone un bridge OpenClaw: quest'ultima non è il percorso da qualificare.

Fonti: [Client MCP OpenClaw](https://docs.openclaw.ai/tools/mcp), [API Simmer](https://docs.simmer.markets/api/overview), [OpenAPI](https://docs.simmer.markets/openapi.json), [venue Simmer](https://docs.simmer.markets/venues), [SDK](https://docs.simmer.markets/sdk/overview).

Usare un profilo Atlas di staging isolato. Limitare sia sul gateway sia sul server i tool esposti: filtro di client non è controllo di sicurezza sufficiente. Nessuna chiave raw nei prompt, nel repository, nei transcript, nelle config di esempio o variabili di wallet; il server usa una credenziale Simmer autorizzata attraverso il gestore segreti e l'agente non la vede. Niente credenziali reali o wallet; vietare passthrough REST/URL arbitrari, host diversi, redirect con Bearer e x402. Ogni sessione mantiene approvazione separata e revocabile; niente grant durevoli per la prova di scrittura.

## Configurazione da verificare sulla release installata

[OpenClaw documenta](https://docs.openclaw.ai/tools/mcp) `mcp.servers.<name>` e la definizione da Settings → MCP. In STDIO definire `command`, `args`, `cwd`; il comando deve risolversi nell'ambiente del gateway e stdout deve contenere soltanto il protocollo. In Streamable HTTP usare `url` HTTPS e `transport: streamable-http`; non mescolare command/args/env e URL/header. Approvare e isolare hostname e credenziale del gateway. `toolFilter.include` deve essere un allowlist esatto. Scope della sessione impostato al minimo, verificato con i tool visibili e con diniego effettivo lato server. Nessun esempio con un URL di staging ipotizzato.

Sulla versione installata, verificare la disponibilità di `openclaw mcp doctor <name> --probe` con i riferimenti della stessa release; usare il probe solo da ambiente approvato. Una configurazione salvata non prova la connessione; il probe con `initialize`, notifica di inizializzazione e `tools/list` prova discovery, non la chiamata a Simmer e non prova che tutti i trasporti siano disponibili. Non variare configurazione, versione o trasporto senza nuovo artefatto. PR15/PR16 espanderanno la qualificazione completa del gateway/STDIO e Streamable HTTP; le prove mirate PR02/PR06 restano distinte.

## Gate PR02 — prima lettura autentica tramite Atlas

1. Validare discovery e schema di un solo tool di lettura preautorizzato del gateway di staging. Il nome effettivo proviene dal contratto della PR, non da mock o dal nome di un tool upstream. Nessuna azione mutante deve comparire o partire.
2. Far invocare realmente il tool da Atlas/OpenClaw e correlare trace, timestamp UTC e request ID di una lettura Simmer autenticata, per esempio `GET /api/sdk/agents/me` in scope. Evitare di restituire l'intero payload all'agente; scegliere campi consentiti (piano/quote e identità pseudonima) e uno schema di uscita minimo. L'endpoint health pubblico è un controllo supplementare, non sostituto della richiesta Bearer.
3. Eseguire lettura REST diretta **indipendente** con un verificatore autorizzato nel medesimo perimetro e confrontare identità/quote e provenienza. SDK read-only complementare libera da wallet e con credenziale approvata, se supportata dalla versione: annotare equivalenza/limiti del mapping, non imporre default inventati. Esito attuale: `NOT_RUN`.
4. Negativi in fixture: token assente, scaduto, wrong scope, schema/rate drift, 429/Retry-After, timeout, origine inattesa e risposta non JSON. Non provocare intenzionalmente quote del fornitore. In staging reale solo controlli non invasivi approvati. Nessuna prova fallita ripiega su mock, dati cache o endpoint pubblico dando PASS.

## Gate PR06 — precisamente una scrittura SIM

Caso futuro `OC-SIM-06-BUY-ONE`, dopo PR01, PR02 e recovery PR05, con account virtuale dedicato e approvazione esplicita per **un solo invio**. Prima della prova stabilire il budget virtuale massimo e confermare che il provider accetti un importo di **1 SIM** sull'evento di collaudo; non aumentare l'importo se non supportato. Non inventare mercato, quote, ID o risposta.

| Campo | Valore pianificato / condizione |
|---|---|
| Identità e finestra | `{sim_account_pseudonym}`, `{atlas_staging_profile}`, `{approval_ref}`, `{expires_at_utc}`, solo scope di lettura + singolo test SIM |
| Mercato | `{market_id_verified}` letto direttamente da Simmer, aperto, idoneo in SIM e senza altre attività concorrenti; non un valore segnaposto al runtime |
| Intenzione singola | `{intent_id}` locale univoco, `{correlation_id}`; usare `idempotency_key={intent_id}` nel contratto MCP; non presumere un header HTTP di idempotenza accettato da Simmer |
| Operazione | `POST /api/sdk/trade` via tool ristretto dopo approvazione; `market_id={market_id_verified}, action=buy, side=yes, amount=1, venue=sim, dry_run=false, idempotency_key={intent_id}`. Unità virtuale postulata solo dopo verifica preflight. Nessun campo shares o instradamento implicito. |
| Risposta attesa, non osservata | Stato valido e ID operazione effettiva, con fill/reject esplicito, quantità e prezzo da rileggere. `response_observed=NOT_RUN`. |
| Saldo/posizioni osservati | `before=NOT_RUN; after=NOT_RUN; match=NOT_RUN`. |
| Uscita/cleanup | Nessun SELL o cleanup automatico in questo caso a un solo invio; eventuale cleanup SIM è un caso separato da approvare. |

Sequenza di prova:

1. Congelare snapshot indipendenti REST di portafoglio, posizioni, saldo, trade e mercato. Leggere eventuali equivalenti via SDK read-only per corroborare, registrando timestamp/limiti. Tenere distinti cap locale e quota provider. Idempotenza: riservare atomicamente una sola intenzione, scope vincolato a mercato/lato/importo; controllo scadenza e journal duraturo prima di qualunque POST.
2. Eseguire prima preview autentica con `dry_run=true` e verificare invarianti del saldo; la preview non conta come una scrittura. Il tool di test si abilita soltanto alla finestra approvata; stesso input e varia solo `dry_run=false`. Una sola richiesta di scrittura lato gateway; niente tentativi automatici su timeout, 429 o risposta incerta.
3. Verificare un effetto server **indipendente** da MCP: rileggere portfolio, positions e trades via REST, osservando esattamente un trade correlato, direzione/mercato/valuta virtuale, quantità e variazione di saldo tra gli snapshot. Complemento SDK indipendente in sola lettura ove accessibile; se SDK non espone un campo, registrare il limite, mai sostituire la verifica REST con risposta MCP. Usare tolleranza predefinita per arrotondamento; etichettare fee sconosciute. Una submission/evento o un delta non riconciliato non passano.
4. Se la conferma arriva ma manca evidenza del fill, o cade la rete dopo invio, marcare l'intenzione `UNKNOWN_COMMIT`: installare blocco persistente, ricaricare il journal, riconciliare in sola lettura con riferimento e finestra, evidenziare eventuale necessità di intervento. Nessun retry, nuovo intent o compensazione automatica; mandare l'esito al proprietario prima di nuove scritture.
5. Revocare il grant monouso, rimuovere tool dalla sessione e verificare diniego. Non cancellare ledger. Esito attuale `NOT_RUN`. Requisiti non soddisfatti: `BLOCKED_AUTHORIZATION` per credenziale/approvazione, `BLOCKED_PLAN` solo se entitlement non disponibile e dimostrabile, `BLOCKED_PROVIDER_CONTRACT` per supporto/semantica SIM non verificabile.

## Negativi, recovery e benchmark

- Fixture duplicate e concorrenti con stesso ID e con ID diverso ma grant identico; timeout dopo commit, errore prima dell'invio, restart gateway/processo, profilo o mercato errati, schema/venue/dry_run mancante, somma fuori budget, holder del grant non autorizzato, token revocato, URL/redirect e tool vietato. Mancanza di input non deve ereditare default upstream. Dimostrare egress zero per rifiuti prima dell'invio; non usare un ambiente reale come test negativo.
- In staging, reperire restore point di configurazione e stato precedente. Dopo restart solo lettura, nessuna scrittura riaccodata. Gate negativo passa se l'operazione non autorizzata rimane negata anche se il client omette o manipola annotazioni; telemetria consente identificazione dell'intento senza segreti.
- Benchmark separati per initialize/tools/list, lettura MCP→REST, lettura diretta REST, SDK read e recovery. Applicare ricetta e budget del [piano test](../../TEST_MASTER_PLAN.md): repliche, warm-up, p50/p95/p99 per fixture, n e intervallo/timeout dichiarati, quote provider e sample size. Per singola scrittura SIM si misura solo latenza osservata e tempo alla riconciliazione; nessun percentile, loop o stress test sulle scritture provider.
- Artefatto accettazione: manifest UTC/upstream/versioni e config hash, trascrizioni MCP redatte, richieste/risposte REST e SDK redatte, correlazioni di saldo/trade, file benchmark, log restart/deny ed esiti per gate. Evitare chiavi, header, URL di claim, identificativi raw e reasoning sensibile. Il verificatore indipendente deve poter incrociare file e digest senza usare la credenziale.
