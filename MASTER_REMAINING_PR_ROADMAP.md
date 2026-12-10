# MASTER · Roadmap residua della baseline verificata

**21 PR pianificate (R01–R21), in sequenza.** Questo è il numero esatto
del piano per il codice esaminato a `5f618579e6e2670e592dca27076f9e8cb75700db`,
non un limite né un conteggio di PR già aperte. Nuove prove del provider
possono cambiare l'applicabilità: registrare e riesaminare esplicitamente
eventuali nuove lacune, senza abbassare il perimetro.

Il [dossier](evidence/reconciliation-0010/dossier/README.md) collega
505 chiavi e 28 voci del registro a un incaricato di lavoro primario;
i 28 record comprendono anche rilievi storici già corretti/riclassificati.
Ogni pacchetto contiene modulo, verifica, gate e dipendenze in
[RESIDUAL_WORK.tsv](evidence/reconciliation-0010/dossier/RESIDUAL_WORK.tsv).
Ordine sequenziale anche per pacchetti tecnicamente indipendenti.
La numerazione R non è il numero assegnato da GitHub.

Prima della prima modifica applicativa, pubblicare il dossier con CI e
consegnarlo al proprietario secondo SM-DEC-0010. Le approvazioni
ordinarie tra PR non sono necessarie. Non si autorizzano alcun nuovo
permesso, spesa, messa in produzione o operazione autentica in questa
roadmap. LIVE OFF.

| PR | Dipendenze | Obiettivo |
| --- | --- | --- |
| R01 | - | Sicurezza, identità, scope e piani |
| R02 | R01 | Parità SDK circoscritta |
| R03 | R01, R02 | Catalogo, prezzi e Correct Score |
| R04 | R03 | Import nativi e duplicazione |
| R05 | R01 | Journal e idempotenza |
| R06 | R01, R05 | Contabilità condivisa e multi-agent |
| R07 | R03, R05, R06 | Ordini SIM circoscritti |
| R08 | R07 | Ordini, batch e cancellazioni |
| R09 | R05, R07 | Portafoglio, cashout e settlement |
| R10 | R03, R08, R09 | Dutching, commissioni e ricalcolo |
| R11 | R01, R06, R09 | Rischio e monitor |
| R12 | R01, R05, R11 | Eventi, webhook e WebSocket |
| R13 | R02, R03, R05 | Tape, replay, skill e ambiente esperimenti |
| R14 | R01, R06 | Wallet, firme e autorizzazioni disabilitate |
| R15 | R09, R14 | Redemption e riconciliazione |
| R16 | R03, R08, R14 | Combo e adattatori venue |
| R17 | R01, R02, R05 | MCP remoto e client |
| R18 | R05, R12, R17 | Portabilità, recovery e rollback |
| R19 | R04, R10, R11, R13, R15, R16, R18 | Dieci suite HARD e copertura |
| R20 | R19 | Gate e candidato immutabile |
| R21 | R20 | Evidenze autentiche e audit indipendente |

### Criterio di completamento

Il collegamento a una PR è responsabilità di implementazione o verifica,
non obbligo di duplicare un helper SDK o attivare una funzione non
autorizzata. Denominatori, prove negative e limitazioni del provider
rimangono tracciati. È obbligatorio mantenere separate simulazioni,
prove software, prova matematica indipendente, autorizzazioni e attività
autentica. Un esito NOT_RUN, BLOCKED o NOT_SUPPORTED non è PASS.
R21 prepara il registro e raccoglie i riscontri autorizzati; non anticipa
un'autorizzazione, non rimuove gate, non rilascia in produzione.

### Estensione: confini operativi SIM/LIVE

R29 separa la lettura dell'identità dal flag provider, senza abilitare
portafogli o operazioni che richiedono ulteriori prove. Il
[piano di isolamento](docs/OPERATING_MODE_BOUNDARIES.md) traccia
selezione esplicita, prove di sola lettura per venue, namespace contabili
e gate indipendenti. La baseline R01–R21 sopra resta storica. LIVE OFF.

## Completamento operativo dopo R31

La baseline e i suoi 21 pacchetti restano tracciati. Non sono un tetto.
Priorità: prima dimostrare invocazioni MCP che attraversano realmente il
gateway e il provider; poi estendere la parità REST/SDK per singola
operazione, le letture private a privilegio minimo e i percorsi SIM
autorizzati. Non abilitare LIVE. Per ChatGPT, OpenClaw e H24 restano
necessarie prove autonome nell'ambiente previsto; non si azzera HRM
con fixtures o dal solo laboratorio Colab.

La prima estensione espone `sm_leaderboards` sulla sola Streamable HTTP
loopback con grant e attivazione provider espliciti. Mantiene il set
predefinito e il perimetro OAuth esterno invariati. Il proxy non inoltra
chiavi provider per questa lettura pubblica e restituisce soltanto la
proiezione tipizzata. Un'osservazione locale non certifica ChatGPT remoto.

Diagnostica R32: la lettura keyless del catalogo, dal runtime cloud e con
il trasporto nativo invariato, si è fermata al DNS prima di HTTP.
Un GET pubblico separato con la configurazione di rete ordinaria del
computer ha restituito HTTP 200: non è una prova del gateway MCP.
Il trasporto ora conserva la fase interna senza diffondere errori grezzi,
host, payload o credenziali. Il suo contratto MCP e la policy di rete
sono invariati; nessun fallback automatico. La prova applicativa
positiva resta da eseguire in un ambiente autorizzato con risoluzione
DNS funzionante; non accredita un caso HARD_REAL_MCP.
