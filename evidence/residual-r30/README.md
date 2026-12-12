# R30 · Riconciliazione delle evidenze per trasporto

Il generatore usa solo file archiviati, senza chiamate Simmer e senza credenziali.
Punto di riferimento: merge R29
`b0c205a02758ab60b5ce2bfd714e033e38184f68`; il riepilogo contiene
le impronte dei singoli input. Non cambia l'archivio OpenAPI o le specifiche.
Non è un importatore automatico di report utente e non promuove i gate.

- [REST](REST_EVIDENCE_R30.csv): 88 operazioni, 14 tentate dal proprietario,
  un campione 200 con schema completo. Le osservazioni a proiezione, i
  risultati vuoti, il timeout non classificato e le rotte non eseguite
  restano distinti, così come i blocchi della nostra politica.
- [MCP](MCP_EVIDENCE_R30.csv): 137 contratti e un supplemento, 85 canonici
  presenti nei pacchetti runtime. Esatta giunzione OpenAPI di 88 operazioni.
  Il collegamento documentale a una lettura REST non costituisce scoperta
  o invocazione MCP. Due riscontri diretti di sola lettura riportati
  dall'utente in Colab: salute pubblica e identità autenticata.
- [Riepilogo](SUMMARY.json): parità SDK non dimostrata; native WebSocket
  bloccato per contratto non qualificato; 24 HRM non eseguiti.
  Nessuna prova per singolo conto/piano o certificazione LIVE.

Per il successivo giro reale, l'osservazione deve essere collegata a
runner, inventario, origine redatta e stato effettivo. Solo dopo
verifica conservare una nuova evidenza distinta, mai riscrivere gli
stati storici. Non includere account, credenziali, richieste o payload.
Un HTTP 403 non distingue automaticamente piano, ruolo, scope o provider.

Riproduzione offline dalla radice:

```sh
python -m audit.r30_transport_evidence --out /tmp/simmer-r30
PYTHONPATH=src:tests python -m unittest discover -s tests/fast -p test_r30_transport_evidence.py
```

LIVE OFF. Nessuna mutazione, spesa, installazione o provider call.
