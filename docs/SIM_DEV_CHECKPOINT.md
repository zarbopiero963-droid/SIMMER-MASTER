# Coda di sviluppo e checkpoint della PR #90

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Questa coda non esegue nulla da sola. Le routine di sviluppo possono riprendere la prima voce reversibile e non bloccata usando checkout isolato, prove offline e revisione indipendente. Non sono routine di trading. PR #90 unica PR operativa; #88 è il riferimento di governo.

## Ripresa senza doppioni

1. Rileggere head, stato, CI e ultimo checkpoint ufficiale della PR #90. Se c'è già una tranche in revisione o se l'head cambia, non sovrapporre scritture: riprendere sull'head pubblicato dopo la verifica.
2. Scegliere una sola modifica atomica e reversibile; usare fixture di scrittura, SDK/MCP fissati e un workspace separato, senza collegare credenziali reali per le prove offline. Nessun avvio di runner potenzialmente esecutivi.
3. Prima della pubblicazione: confrontare tree locale/remoto, risultati mirati e revisione indipendente. Aggiornare solo con fast-forward condizionato allo SHA verificato, mai forzare, mai aprire una seconda PR o aggiornare master direttamente.
4. Registrare diff, SHA, test, regressioni, eventuali limiti o stop e CI sullo stesso SHA. Se una fase è bloccata, non ripeterla senza evidenza nuova: prendere un'attività indipendente.
5. Fermarsi su richiesta del proprietario, chiusura della PR oppure esaurimento delle attività compatibili. Nessuna promozione HARD REAL senza evidenze richieste.

| Ordine | Tranche | Condizione di chiusura |
| --- | --- | --- |
| 1 | G21, riconciliazione SIM | Verifica correlazione ordine/gamba e saldi/quote esatti su fixture; distinguere timeout, partial, missing e duplicato. Nessuna compatibilità batch senza contratto di idempotenza e prove per gamba. |
| 2 | G19/G20, letture native verificabili | Verificare le query, campo venue/identità e assenza di effetti. Wallet/redeem esecutivi non autorizzati; mantenere la revisione locale distinta. |
| 3 | G22/G23, ripresa e checkpoint | Testare restart e dedup delle fixture; nessuna attivazione di webhook esterni o collector. |
| 4 | G24, parità ingressi | Verificare configurazione esplicita e CLI/STDIO/HTTP dove autorizzati; evitare nuovi gateway equivalenti. |

**Checkpoint corrente:** matrice 24/24 disponibile; GET posizioni SIM delegata all’SDK nel profilo già opt-in; policy HTTPS di G22 valutata una sola volta su filtri già analizzati. Non certifica la scrittura SIM o la continuità H24. Nessun ordine, pausa invariata, LIVE OFF, piano Free, budget €0 e FUTODDS separato.

**Prima ripresa programmata (slot 00:00 UTC):** G21 corregge la riconciliazione batch su fixture. Le quantità dopo fill sono confrontate alla precisione del wire con i limiti della singola gamba autorizzata, senza passare dalle unità a sei decimali o dal tetto del motore di ordini fixture. Mantiene separati ACK, assenze, rifiuti, parziali e fill; conserva scope, correlazione e rifiuto dei duplicati. Nessun trasporto batch. Prossimo G21: collegare il riscontro contabile ai singoli stati già persistiti, sempre su fixture; non promuovere gli ACK e non riprovare esiti ambigui.

**Seconda ripresa programmata (slot 02:00 UTC):** G21 lega le osservazioni batch fixture a chiave, digest, operazione e scope del journal, e richiede una ricevuta già riservata alla stessa gamba, non conflittuale. Legge un solo snapshot SQLite, anche dopo riapertura, senza cambiare checkpoint o ritentare. ACK e assenze restano sconosciuti; un fill fixture può coesistere con un tentativo registrato come ambiguo. Il saldo netto e le commissioni per gamba non sono ancora modellati in questo confronto. Nessuna chiamata Simmer.

**Terza ripresa programmata (slot 04:00 UTC):** G21 riusa l'aritmetica `reconcile_fill` per confrontare saldo netto, commissione esplicita e variazione delle quote per ogni gamba fixture con ricevuta e tentativo già correlati. Un BUY confronta la spesa comprensiva di commissione con la ricevuta e il budget. Il modello non somma saldi tra gambe, non attribuisce P&L di portafoglio, non aggiorna il journal e non può avviare operazioni. Prossimo: verificare su fixture una sequenza chiusa con basi di costo collegate (non dedurre P&L da una gamba isolata), oppure passare a una tranche di lettura nativa indipendente.

**Quarta ripresa programmata (slot 06:00 UTC):** G21 collega il P&L di una posizione fixture aperta da zero e chiusa completamente al journal. Anche con saldi e quote coerenti, l'esito non è qualificato se una singola conferma esatta manca o se una ricevuta è in conflitto. L'oracolo fixture BUY + due SELL conserva `1.1 $SIM` lordo, `0.3 $SIM` di commissioni e `0.8 $SIM` netto. Nessuna scrittura o chiamata al provider. Prossimo: riprendere le deleghe native di lettura G19/G20 e il registro G22–G24; non ripetere i test di ciclo G21 senza modifiche pertinenti.

**Quinta ripresa programmata (slot 08:00 UTC):** il registro SIM di G16.2 passa da `get_trades(venue="sim")` dell'SDK ufficiale 0.27.3 in profilo opt-in. Mantiene l'identità esplicita sul wire, data/mercato e cursore; risposte miste o incomplete restano invalide e non scatta fallback dopo errore. Il metodo SDK non rientra nei 24 tool del MCP ufficiale; la matrice mantiene lo stesso conteggio. Le regressioni usano solo fixture. Prossimo: verificare CI esatta e valutare le letture native non esecutive di G19/G20, senza ampliare scope o rimuovere gate sulle scritture.

**Sesta ripresa programmata (slot 10:00 UTC):** il confronto fixture sul MCP ufficiale 3.5.13 distingue un ordine `submitted` da un fill, e verifica che la perdita della risposta non produca un secondo POST. Non certifica né la correlazione successiva né l'idempotenza provider: la primitiva MCP non inoltra `idempotency_key`. Nessun cambio al trasporto operativo. Il [contratto ufficiale](https://docs.simmer.markets/api/overview#settings) descrive la pausa account come globale e non documenta eccezioni SIM. Il preflight MCP non consulta l'endpoint impostazioni; la sua osservazione positiva non è un permesso. Restano necessari una modalità SIM ammessa a pausa invariata oppure un ambiente SIM-only ufficiale e una verifica separata dei monitor e della riconciliazione. Le evidenze di sola lettura e i 16 esiti sono registrati nella [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7649561261). Nessun ordine inviato, nessuna promozione HARD REAL o attestazione H24.


**Settima ripresa programmata (slot 12:00 UTC):** due letture ufficiali per il singolo mercato, Gamma per ID o slug e registro Simmer per condition ID. Una lettura Simmer fallita restituisce UNVERIFIED, non ABSENT; non importa né dichiara negoziabile il mercato. Campione passivo Agent37: 12:01:39 UTC, 24 strumenti censiti, LIVE OFF, nessun accesso al provider per il registro locale. Il primo tentativo ha respinto il selettore maiuscolo; esito positivo con la sintassi documentata in minuscolo. Non è una prova H24.


**Tranche successiva G21:** sul MCP ufficiale fissato 3.5.13 il SELL con quantità esplicita 0,125 invia un solo POST al trasporto fixture. La risposta parziale 0,075 viene restituita dal wrapper nativo anche quando dichiara un mercato e un venue diversi. Il test dimostra l'assenza di convalida interna della ricevuta, non che il provider faccia una scrittura sbagliata. Nessuna lettura del journal/ledger dopo l'ACK in questo percorso nativo. Conservare journal, verifica della ricevuta, non ripetizione durante gli esiti ambigui e riconciliazione indipendente. Nessun POST a Simmer, nessuna promozione DEMO; prossimo: collegare il risultato del trasporto al verificatore che preserva scope e idempotenza, sempre su fixture prima della qualifica provider.
