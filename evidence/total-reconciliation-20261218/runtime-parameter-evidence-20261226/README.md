# Indice supplementare delle evidenze runtime (#230)

Il censimento storico #230 resta immutato, ancorato allo SHA sorgente
`8dd6568c2d1c6e18caa3d0612d46f5dea24661a1`: 291 moduli, 620 candidati,
294 analizzati staticamente e 326 classificati ma non verificati funzionalmente.
Le colonne storiche runtime NOT_RUN non vengono riscritte. L'[indice supplementare
CSV](../MODULE_PARAMETER_RUNTIME_EVIDENCE_20261226.csv) è riferito a main
`152e2705d928b1f439ebce29d09dcc35d19f573d` e identifica i candidati originali
tramite coppia percorso+ordinale, hash sorgente e blob Git, SHA effettivo della
prova, tipo di prova, commento con revisione indipendente e artefatti. La [matrice
storica](../MODULE_PARAMETER_REVIEW_20261225.csv) resta autorevole per gli altri
campi di definizione, persistenza, unità e stato storico; nessuna duplicazione
integrale o attribuzione di nuovi ID.

## Evidenze campionate

| Tranche | Fonte (SHA) | Scenari / candidati storici | Rapporto indipendente | Artefatti |
|---|---|---|---|---|
| 1 Soglie e diagnostica | `638d38d848edd65325bdeb9588492ddfd86c9bb3` | 29 / 3 + 1 routing mock soltanto | [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8092279044) | [01](01-thresholds/) |
| 2 Invarianti locali | `638d38d848edd65325bdeb9588492ddfd86c9bb3` | 21 / 5 | [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8092467724) | [02](02-invariants/) |
| 3 Diagnostica e metadati | `152e2705d928b1f439ebce29d09dcc35d19f573d` | 25 / 4 | [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8092963625) | [03](03-diagnostics/) |
| 4 Clock e limite Toronto read-only | `152e2705d928b1f439ebce29d09dcc35d19f573d` | 16 / 2 | [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-8093126553) | [04](04-http-readonly/) |
| Delta inventario #235 (separato) | `d6163afe6aa9545e891b2988a7959683702e5428` (tree integrato identico) | 15 / fuori dal censimento storico | [#235](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/235#issuecomment-8092817476) | [05](05-inventory-delta/) |

Totale quattro tranche: **91 asserzioni/scenari, 14 candidati storici con
`SYNTHETIC_BEHAVIOR_SAMPLE`, 1 `MOCK_ROUTING_ONLY`** e 1 riga
`SOURCE_REFERENCE_ONLY` (HTTP misto generico, non rieseguito). Non contare gli
scenari come parametri, né sommare i 15 del delta al totale storico. Ogni
parametro invariabile resta una protezione tecnica non modificabile. Per le
altre righe non si modifica lo stato NOT_RUN storico in assenza di prova
separata. Le revisioni indipendenti attestano gli artefatti e le asserzioni
conservate nei perimetri indicati, non una riesecuzione indipendente universale.
I guard Python non sono una sandbox di sistema; non certificano autenticazione
reale, HTTPS, listener, provider, Windows, produzione o funzionamento H24.
L'etichetta `counter_snapshot_detached` nel probe originale indica soltanto
forma e conteggio overflow dello snapshot, non mutazione di una copia (rilievo
indipendente già registrato). I valori di soglia provati in mock non sono una
prova di carico alla scala massima reale.

## Delta strutturali successivi

#231 e #232 hanno aggiornato il censimento strutturale (291 file invariati),
#235 ha introdotto un'opzione amministrativa `record_inventory` (default
False, solo nuova release Linux), `verify_inventory` (percorso e pin SHA-256
indipendente, non autorizza rimozione), e limiti di sicurezza dell'inventario.
Il censimento strutturale riconosce due letterali numerici e l'argomento
opzionale, non tutte le espressioni: [audit delta](https://github.com/zarbopiero963-droid/SIMMER-MASTER/pull/235#issuecomment-8092776809).
Le 15 prove del delta verificano specificamente profondità 64/65 e ricevuta
16384/16385 byte su fixture; cap ridotte per conteggio/totale/file/sidecar. Non
verificano i limiti default a piena scala (20000 voci, 2 GiB, 256 MiB/file,
16 MiB sidecar), i limiti nome/link/path/fdinfo o Windows. Non derivare un nuovo
totale dal 620 storico; si aggiornerà con una riconciliazione dedicata.

## Riproducibilità (solo fixture sintetiche)

Ogni directory conserva i file letterali esaminati: `probe.py`,
`guard/sitecustomize.py`, `guard.log`, `result.json`, `SHA256SUMS`.
Verificare il manifest nella propria directory con `sha256sum -c SHA256SUMS`.
Utilizzare un checkout **esatto** della fonte indicata, dipendenze già presenti
in ambiente separato, Python 3.12, directory temporanee private, ambiente
ripulito da ogni credenziale. Non eseguire su dati reali, servizi, provider o
release del proprietario. La configurazione fittizia non contiene dati di
account. I numeri, le stringhe dei test, le etichette delle categorie e il
marker bearer sintetico negato non sono credenziali reali.

Le prove originali hanno utilizzato un `PYTHONPATH` composto dalla directory
`guard`, da `src` del checkout e, solo per 02, anche `tests`, con `GATE_LOG`
indirizzato a un nuovo file temporaneo. Argomenti dei probe: 01/02 nessuno;
03/04 il percorso del checkout esatto; 05 il percorso di `ops/portable/install.py`
del candidato esatto. Conservare output di eventuali riesecuzioni **fuori**
dalle evidenze originali. Il guard blocca varie primitive Python, non tutte le
forme di I/O nativo. Nessuna installazione di servizio, apertura di porta,
connessione al provider o disposizione finanziaria fa parte del protocollo.

L'indice non modifica DAG, unità, codice applicativo o stato di certificazione.
LIVE OFF · MAINNET WRITE OFF · budget reale €0.
