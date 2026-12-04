# SM-DEC-0010 · Evidenza test ↔ funzionalità, tranche 01

Perimetro esatto: 5f618579e6e2670e592dca27076f9e8cb75700db. Il
[ledger CI](../runtime/README.md) lega le esecuzioni ai metodi; questa
tranche aggiunge cosa verificano, casi positivi e negativi, provenance,
scenari mancanti e prossime prove. Non aggiunge né modifica test applicativi.

- **258/258 indicizzati** sul sorgente pin: percorso, metodo, righe esatte,
  SHA-256 del file, riferimenti sintattici alle asserzioni e menzioni dirette
  di tool. Gli indizi AST non risolvono chiamate indirette, non dimostrano
  semantica e non generano collegamenti dichiarati come verificati.
- **258/258 riesaminati semanticamente** su sorgente: ordine SIM, anteprima,
  portafoglio, cashout/settlement, Correct Score, Dutching maximin e ledger
  multi-agent. Per ogni metodo riesaminato c'è una riga di
  [review curata](../../../audit/test_semantics/priority-01.tsv); zero rimangono
  Tranche seguente: [34 casi REST/SDK/catalogo](../../../audit/test_semantics/priority-02.tsv).
  Tranche 03: [39 casi MCP, autorizzazioni e recovery](../../../audit/test_semantics/priority-03.tsv).
  Tranche 04: [27 casi commissioni, mercati combinati e venue](../../../audit/test_semantics/priority-04.tsv).
  Tranche 05: [35 casi wallet, conferme e rimborsi](../../../audit/test_semantics/priority-05.tsv).
  Tranche 06: [31 casi ordini, rischio, eventi e replay](../../../audit/test_semantics/priority-06.tsv).
  Tranche 07: [49 casi residui, handoff, prova di rilascio, matrice e Dutching legacy](../../../audit/test_semantics/priority-07.tsv).
  TO_REVIEW. I casi positivi o negativi non distintamente esercitati sono
  indicati come tali o come casi di controllo, non promossi a PASS aggiuntivi.
- Incrocio di **505 chiavi** (367 inventario, 137 canonici, 1 supplemento):
  28, 62 e 1 rispettivamente con uno o più collegamenti espliciti a questa
  tranche. I collegamenti sono parziali/sintetici, non “funzionalità completa”.
  Le altre chiavi rimangono TO_REVIEW, non automaticamente “senza test”.
- Nessuna autentica evidenza provider in questa tranche; 24 HARD_REAL_MCP
  NOT_RUN. Le azioni suggerite per provider/remote sono subordinate ai gate
  e alla roadmap futura, non ordini da eseguire durante l'audit.

Rigenerare con `python audit/test_assertion_review.py --out /tmp/0010-test-review`.
I CSV derivati sono verificati da SHA-256 e CI, mentre i dati curati e gli
script rimangono versionati. Si distinguono sempre gli stati della matrice
di implementazione da quelli dell'incrocio coi test.

Il CSV separato CERTIFICATION_SOFTWARE_PREREQUISITES collega test software
preliminari a 22 dei 24 casi HARD_REAL_MCP. Non sono prove sostitutive:
lo stato autentico resta NOT_RUN per tutti e 24. Per esempio, un'
inizializzazione Streamable HTTP in loopback non è una connessione HTTPS
esterna; un test di riavvio subprocess non è un riavvio VPS qualificato.
