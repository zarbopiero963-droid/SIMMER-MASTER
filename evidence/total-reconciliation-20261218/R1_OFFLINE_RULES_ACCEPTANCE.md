# R1 · regole e replay offline
Base **52666ec244de75eb0bdb4080c05a99fff6b165f8**, unità 56 del DAG e issue #101.
Questa prova non dimostra l'operatività MCP, il funzionamento H24 o la certificazione di un provider.

| Superficie | Risultato verificabile |
|---|---|
| Compilatore v1 | AST dichiarativo e immutabile; catalogo campi del chiamante con tipo e freschezza; limiti di profondità, nodi, arità, lista e numero decimale; nessun esecutore di espressioni |
| Condizioni | AND, OR, NOT annidati; EQ, NEQ, GT, GTE, LT, LTE, BETWEEN inclusivo, IN, NOT_IN; testo, booleano, decimali esatti senza float |
| Tempo e selezione | FOR su campioni continui, CROSS_ABOVE/BELOW su coppie osservate in sequenza, ONCE per ramo e mercato del singolo replay, THEN/ELSE esplicito, priorità deterministica |
| Dati non disponibili | Provenienza temporale UTC; valori mancanti, invalidi, futuri e obsoleti → UNKNOWN; UNKNOWN non viene negato in TRUE; traccia deterministica ordinata per ogni condizione valutata |
| Replay | Nuova funzione Python offline per tape validato, mercato esplicito, rami con priorità dichiarata, osservazioni dal solo record corrente; UNKNOWN di un ramo con precedenza blocca la decisione; un solo segnale virtuale a riga |
| Causalità | Riutilizza il simulatore di esecuzione esistente con quote strettamente successive alla decisione; cutoff esclusivo su osservazioni, simulazione e valutazione delle posizioni |
| Contabilità | Fee e slippage applicati dal simulatore esistente; gross P&L = marked P&L netto + commissioni, quindi dopo slippage; golden oracle indipendente con net +12 e gross +14 |
| Riproducibilità | Digest della strategia compilata (versione, rami, azione simulata, quantità, scadenza, tipi e soglie di freschezza), tape e report; alterare dati futuri cambia il digest del tape, non le decisioni o i mark al cutoff |
| Isolamento | Nessun nuovo tool o scope MCP, nessuna rete, credenziale, scrittura sul provider, invio esecutivo o attivazione |

## Semantica temporale v1

- FOR parte dal primo campione TRUE, si azzera su FALSE/UNKNOWN o se il
  tempo fra due campioni validi supera `max_gap_s`. La continuità è rispetto
  ai campioni, non una prova dello stato fra le osservazioni. Una campionatura
  può rileggere lo stesso dato finché è fresco secondo il profilo; non prova
  l'arrivo di un nuovo evento. Il replay usa comunque un record per campione.
  WAITING è un esito FALSE noto per la durata ancora insufficiente.
- CROSS richiede due osservazioni valide e temporalmente crescenti;
  raggiungere esattamente la soglia non è un attraversamento. Dopo un gap o
  un dato non utilizzabile serve un nuovo predecessore valido. La più recente
  marca temporale valida resta memorizzata anche quando si perde continuità:
  un evento ritardato non può riavviare il confronto.
- ONCE avvolge la radice della condizione e si consuma solo per il ramo
  effettivamente selezionato. Il latch non si azzera dopo gap, non sopravvive
  a un replay indipendente e non può essere combinato con ELSE.
- ELSE è un'azione simulata facoltativa su FALSE; UNKNOWN blocca sia ELSE sia
  rami a priorità inferiore. Le condizioni dei rami differiti aggiornano
  comunque lo stato e sono riportate sotto `deferred`, senza effetti.
- Tutto è limitato a una tape, un mercato, un set di campi tipizzati e
  azioni BUY/SELL sintetiche nel replay. Non abilita runtime, configurazione
  persistente, grant o percorsi MCP. B1, T1 e M1 conservano quei perimetri.
  L'oracolo commissioni/P&L non è una strategia redditizia o una prova di mercato.

Il limite del report offline è verificato prima dell'elaborazione; non tronca
silenziosamente segnali o tracce. Il digest certifica identità riproducibile, non
l'autenticità del dato dichiarato dal mittente della tape.

Test mirati: `PYTHONPATH=src python -m unittest discover -s tests -p 'test_r1_strategy*.py'`.
Compatibilità: `PYTHONPATH=src python -m unittest discover -s tests -p test_r101_backtest.py`.
