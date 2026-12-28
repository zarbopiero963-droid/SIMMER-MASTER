# SIMMER MASTER · READ, SIM e LIVE

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

## Contratto verificato nella documentazione

- [Get Agent Me](https://docs.simmer.markets/api-reference/get-agent-me)
  documenta un identificativo e un booleano di configurazione del provider.
  L'identità letta, anche con flag assente o non conforme, non autorizza
  un'altra rotta, l'accesso a un wallet, o un ordine.
- [Trading Venues](https://docs.simmer.markets/venues) separa il capitale
  virtuale della venue `sim` dalle venue con denaro reale. La venue si
  specifica per operazione, quindi il flag dell'agente non è il selettore MCP.
- [Positions](https://docs.simmer.markets/api-reference/positions) e
  [Portfolio](https://docs.simmer.markets/api-reference/portfolio) documentano
  filtri per venue. Portfolio può contenere campi legacy, totali e bucket
  multipli: filtrare la richiesta non basta; occorre validare anche risposta,
  ownership e valuta, senza usare totali multi-venue.
- [Briefing](https://docs.simmer.markets/api-reference/briefing) e
  [Context](https://docs.simmer.markets/api-reference/context) non entrano
  nella lista effettiva di letture sicure. Il solo verbo GET non è una garanzia.

## R29: cosa fa il codice

La diagnostica Colab esegue un unico GET e mostra soltanto l'ID valido e
categorie redatte. `sm_agent_status` richiede chiave e pin configurati
e proietta un hash dell'identità, non dati finanziari. Nessun servizio o
account è modificato. La selezione esatta dei profili SIM/LIVE è separata
dall'autorizzazione: il portafoglio attuale accetta solo `SIM/sim`.
Selezionare un profilo LIVE nel codice non fornisce alcuna capacità di rete
o finanziaria. Il Test Center separa la lettura di salute/identità
dalla prova SDK sul portafoglio SIM. I gate delle operazioni restano chiusi. I test usano fixture e non certificano la risposta di Simmer.

## Gate prima di estendere il runtime

1. Confermare in sola lettura, con autorizzazione, l'identità di un agente
   abilitato a LIVE e poi provare, separatamente, le rotte senza effetti
   documentati su cui ownership, valuta e venue sono verificabili. Negare
   risposte ambigue e non usare fallback a `all` o a venue reali.
2. Vincolare le autorizzazioni operative a profilo, agente e venue, fuori
   dagli argomenti MCP. Per portafogli, contabilità, checkpoint, ricevute
   e idempotenza usare namespace distinti per modo, venue, agente e wallet;
   verificare che nessuna entrata, cache o recovery attraversi i namespace.
   Il selettore R29 non implementa ancora questa separazione end-to-end.
3. Provare isolamento e revoca in modo indipendente. Per test con operazioni SIM
   serve autorizzazione specifica. Nessuna prova finanziaria LIVE in questa fase
   e nessuna attivazione LIVE senza certificazione e autorizzazione esplicita.
   Non cambiare impostazioni dell'account per far passare un test.
