# U40 HARD-FINAL · separazione dei profili e limiti del rilascio

**Perimetro:** verifica offline di un candidato installato in un Linux isolato.
Non è una seconda certificazione HARD REAL e non è il manuale di rilascio U41.
Il workflow non usa account, chiavi o SDK Simmer; non installa su Agent37 o
sulla VPS del proprietario, non apre porte, non usa provider, non avvia un
servizio permanente e non scrive SIM/DEMO/Toronto/LIVE.

## Scenari verificati dal programma

1. Candidato installato nella nuova venv da wheelhouse, poi eseguito senza
   egress nel namespace Linux, con HOME nuovo e senza SDK Simmer. L'effettivo
   MCP STDIO senza plugin non espone strumenti del provider e nega una
   chiamata diretta. Non scambia l'assenza del plugin con un fallback.
2. Stesso candidato con profilo degradato e una risposta **fixture** 503
   dal normale percorso GET dello strumento salute. Il chiamante vede un
   errore esplicito, non dati alternativi; nessun tool mutativo viene esposto
   in quel profilo. La matrice SIM/LIVE della suite resta un gate distinto.
3. PAPER locale: due strategie in conti isolati usano lo stesso token
   sintetico; la seconda strategia nello stesso conto non ottiene una
   seconda titolarità. La prova non attesta la gestione simultanea di
   più titolari sullo stesso asset in uno stesso conto. Un parziale uscita
   viene riconciliato senza toccare l'altro conto o la posizione manuale
   indipendente. Un arresto forzato durante il matching non lascia una
   ricevuta parziale; al riavvio il replay dell'intento già registrato non
   duplica la scrittura locale. Il vero client SDK STDIO legge stato e
   audit nel profilo PAPER e nega modalità SIM/LIVE e strumenti di scrittura.

Il JSON del candidato attribuisce questi risultati a `OFFLINE_FIXTURE` e
allo SHA passato dal workflow. Esito negativo fuori dal namespace obbligatorio;
assenza di egress verificata con interfacce, tabella e una destinazione di
documentazione che deve essere irraggiungibile nel namespace. Questa prova
non usa mock per il trasporto STDIO, ma usa mock/fixture per i dati e l'outage:
riferire entrambi quando si cita il risultato. Non attesta durata H24,
deploy pulito su VPS owner, riavvio del sistema host, connettori remoti,
trasporto pubblico OAuth o recovery con doppio writer.

## Registro dei 24 gate

[HARD_FINAL_U40_PROFILE_MATRIX.csv](../../evidence/total-reconciliation-20261218/HARD_FINAL_U40_PROFILE_MATRIX.csv)
riproduce la base storica senza mutarla: **9 PASS storici, 2 BLOCKED, 13
NOT_RUN**. Non sono verdetti del candidato nuovo. La colonna del candidato
ha **zero PASS autentici**; le fixture, le evidenze precedenti e le condizioni
di riqualifica sono in colonne distinte. Controllo riproducibile:
`python -B ops/hard-final/qualifications.py --check`.

- #77 / U17: account ChatGPT Plus del proprietario abilitato a MCP,
  collegamento reale specifico non provato; ChatGPT e Claude separati,
  nessuna pubblicazione autorizzata. La prova OAuth con due grant di
  laboratorio non è un test reale del connettore.
- #115 / U24: Toronto ha letture reali e una prova WS circoscritta
  (#143/#146); variazioni e replay mancanti nel campione, H24 non provato.
- Simmer #102/102-C: letture Piero Agent storiche ristrette al proprio
  perimetro. Nuovo mandato e letture effettive del run sono prerequisiti
  per ogni corrispondente prova autorizzata. Nessuna riscrittura su U40.
- Polymarket #150/#151: letture e riconnessione WS autentiche campionate,
  nessuna prova di risoluzione terminale. PAPER ha negato l'ammissione
  del campione senza hash WS; non fabbricare hash provider, né dedurre
  eseguibilità o H24 dall'osservazione. Il dato resta leggibile.
- Kalshi Demo U36/U37: prerequisiti di ambiente/credenziali e gate
  operativi non qualificati. Il catalogo pubblico/fixture non li sostituisce.
- #124: prova precedente offline A→B→A, non un deploy completo di questa
  versione o una certificazione OAuth/ledger sulla seconda VPS.
- Il dimensionamento Agent37 e la disponibilità di una porta aggiuntiva
  restano distinti dai gate software. Non si apre alcuna porta in U40.

## Prova complementare su runner Linux puliti

`u40-portability.yml` usa tre runner effimeri Ubuntu 24.04 con systemd:
A, B e un host di ritorno A' con boot ID distinto. A e A' installano
la base #150, B installa il candidato #152 con le medesime dipendenze
sigillate. Le wheel espongono digest applicativi distinti, sono confrontate
con i moduli Python dei rispettivi commit e l'import della venv verifica
la presenza o assenza dei due moduli introdotti con #151.
La supervisione è reale; il processo fixture usa una rete privata. Prima di
trasferire lo stato si mette in pausa e si maschera il servizio sorgente,
verificando che non possa ripartire. Il gate di ripristino respinge il
trasferimento senza prova di fencing. B avanza lo stato, A' riusa la
release A e recupera lo stato avanzato senza una seconda ricevuta. I
checksum attestano integrità di questi artefatti CI, non firme o
protezione contro un amministratore malevolo.

In ogni passaggio il vero MCP STDIO ispeziona il ledger locale fittizio
con scope ristretto. L'export deve coincidere con saldo, riserve, valuta
e precisione; il report legge un'osservazione sintetica dichiarata, e
non va chiamato telemetria di produzione. Non si trasferiscono credenziali
o grant privati reali. La prova tra versioni resta offline e non è un ritorno sulla
medesima macchina A, deploy sulla VPS owner, esposizione, book pubblico
ammesso a PAPER o prova unica di 24 ore. Gli esiti delle tre fasi sullo
SHA esatto restano prove offline e non autorizzano il merge di U40 se
gli altri requisiti E-03/M17 sono aperti.
