# R31  ·  Fasi del laboratorio Colab
     
Aprire `labs/colab/SIMMER_LAB_UNICO.ipynb` in Colab dal commit esatto
riportato in GitHub. La prima cella è inerte per impostazione predefinita.
Non modificare manualmente il codice, non incollare credenziali nel notebook
e non usare il tasto *Esegui tutto* per mescolare fasi.

| Fase | Cosa fa | Stato |
| --- | --- | --- |
| `rest-letture` | Identità obbligatoria e GET allowlist, massimo un elemento per pagina prima di dettaglio/storico; un nuovo tentativo skill leaderboard; report cumulativo | Verifiche offline del runner e osservazioni precedenti redatte |
| `private-readiness` | Elenca le 31 letture sensibili, incluse quattro candidate legate al pin, con blocco motivato | Non eseguibile; ownership, contratto e perimetro da qualificare |
| `sim-readiness` | Riporta prerequisiti; non carica credenziali, non dispone di trasporto mutante | Non eseguibile; autorizzazione esplicita e isolamento della venue necessari |
| `websocket-readiness` | Riporta lo stato senza connessione | Contratto provider non verificato |
| `sdk-inventory` | Riporta le 88 funzioni di primo livello del sorgente SDK fissato, con classificazione statica; esito autentico NOT_RUN | Nessuna invocazione automatica di funzioni interne, di firma o di scrittura |
| `mcp-inventory` | Riporta tutti i 137 contratti canonici e la distinzione tra package, osservazione diretta e parità | Nessuna connessione MCP o promozione HRM |
| Celle MCP/SDK | Modalità separate, con report indipendente | Validazione locale, scope e gate esistenti invariati |

L'evidenza cumulativa precedente al nuovo lotto comprende 16 operazioni
REST tentate su 88 e 5 PASS a schema completo. Le osservazioni del terzo
lotto sono fissate per SHA-256 nel generatore. Il notebook non prova di
nuovo gli esempi pubblici già documentati; l'identità va comunque
ricontrollata prima di una sessione autenticata. Un HTTP 200 senza
schema ufficiale non viene marcato PASS a schema. Un dato storico
resta separato dai nuovi campioni. I 137 schemi canonici MCP e la
discovery in locale non equivalgono a 137 invocazioni autentiche.

Il checkpoint è privato, firmato con i segreti del runtime e non
compatibile tra revisioni. Non caricarlo in chat o su GitHub. Condividere
solo il JSON redatto. Queste fasi non accedono a Drive né eseguono
ordini o mutazioni: gli ambienti SIM, permanenza H24, client remoti e
ripresa VPS non sono certificati da questo pacchetto.

## Tranche R32: MCP HTTP pubblico

Nello stesso notebook, l'ultima cella parte solo su conferma separata.
Installa il candidato R32 esatto e avvia per il test un server nativo
Streamable HTTP su loopback, con un token locale effimero e scope
`sm_leaderboards`. Fa una sola richiesta pubblica con `limit=1`,
valida la proiezione e la ricevuta, e offre un JSON redatto. Non legge
Colab Secrets, non ripete gli altri lotti REST, non pubblica dati e
non certifica ChatGPT remoto o i 24 collaudi HRM. La compatibilità con
rete e runtime Colab va provata separatamente.
