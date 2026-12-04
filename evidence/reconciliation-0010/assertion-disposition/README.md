# SM-DEC-0010 · Ultime 216 relazioni d'asserzione

Sullo SHA `5f618579e6e2670e592dca27076f9e8cb75700db` sono stati
riesaminati puntualmente i riferimenti già raccolti per 160 simboli SDK
non client e 56 voci non REST/SDK. Ogni riga conserva fonte di prova,
asserzione positiva, limite o prova negativa e criterio residuo.

- [160 SDK](SDK_FAMILY_ASSERTIONS.tsv): 89 helper senza un test provider
  diretto applicabile; 49 senza asserzione esatta; 19 con prova locale
  correlata e 3 con solo diniego. Nessuna prova SDK su provider.
- [56 altre voci](OTHER_INVENTORY_ASSERTIONS.tsv): 26 correlate/sostitutive,
  11 esatte statiche o di componente, 8 esatte su fixture MCP, 5 esatte
  di diniego MCP, 4 documentali, 2 senza asserzione esatta (x402).
  L'assenza di prove di pagamento non giustifica prove autentiche a pagamento.

Il verificatore collega solo ID esatti di metodi già osservati nel CI
del codice. Non esegue nuovamente i metodi né effettua chiamate autentiche.
