# FU-98-A — conformità MCP locale per profilo (U16)

Ambito: [#98 / FU-98-A](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/98#issuecomment-7811749456),
DAG U16 (U-98-INSTALL e FU-98-B7). Questa prova usa il client MCP SDK
pinnato, un processo STDIO e il server Streamable HTTP su porta transitoria
loopback. Un trasporto deterministico sostituisce ogni connessione Simmer;
anche l'introspezione OAuth è una funzione locale di fixture. Il risultato
non certifica HTTPS pubblico, installazione, client ChatGPT/Claude, autenticazione
reale, REST/SDK/MCP Simmer ufficiali né un'operazione SIM, DEMO o LIVE.

| Profilo | tools/list | tools/call con dati di fixture | Stato previsto |
|---|---|---|---|
| STDIO base | 4 strumenti, schema input/output e flag da pr02 | Salute, input non valido, agent status, briefing, versione, tool non esposto | Salute PASS fixture; validazione/assenza autorizzazione/diniego secondo contratto |
| HTTP LocalGrant loopback base | I medesimi 4 strumenti, medesimo digest | Stessi sei casi, con risultato semanticamente identico a STDIO | Stessa parità; ID richiesta non contrattualmente uguali |
| HTTP profilo OAuth ristretto | Solo salute, digest distinto | Stessa salute e validazione; le altre richieste non sono esposte | Differenza intenzionale: POLICY_DENIED invece del diniego del backend |

La risorsa di discovery viene letta attraverso ciascun trasporto; il digest
è ricalcolato dagli strumenti realmente restituiti. Per ogni chiamata
confrontiamo rappresentazione testuale/strutturata, flag errore e relativo
codice, schema pubblicato dove disponibile e provenienza fixture.

Altre superfici non equivalenti si verificano tramite i collaudi esistenti,
senza aggregarle al denominatore dei profili comparati:

- `tests/hard/test_pr15_stdio.py`: profili STDIO base, composito e score;
  discovery/validazione di tutte le voci esposte ed esecuzione replay fixture.
- `tests/hard/test_pr16_http.py`: configurazioni loopback/OAuth, schema,
  scadenza, ingressi e catalogo esplicito isolato.
- `tests/hard/test_r20_private_profile.py`: scope OAuth health-only e
  sessioni indipendenti in prova locale.
- `tests/test_paper_mcp_stdio.py`: profilo PAPER persistito (sola lettura)
  separato dal gateway principale.
- `tests/test_mcp_profile_registry.py`: tassonomia completa gateway,
  CLI, fixture e PAPER; censimento non equivale a prova wire di ciascuna
  capacità. CLI/Node non rientra nella parità MCP.

Riproduzione dal checkout:

```sh
PYTHONPATH=src:tests python -m unittest discover -s tests -p test_fu98a_conformance.py
```

Registro prove autentiche: **NOT_RUN**. I confronti campo per campo con
provider e le scritture autorizzate rimangono nei gate dedicati; la prova
client reale appartiene a HRM-05. Nessun contratto, allowlist o codice
runtime modificato.
