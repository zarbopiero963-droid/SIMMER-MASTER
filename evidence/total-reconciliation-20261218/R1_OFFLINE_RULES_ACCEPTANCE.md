# R1 · prima tranche offline
Base **52666ec244de75eb0bdb4080c05a99fff6b165f8**, unità 56 del DAG e issue #101.
Questa prova non dimostra l'operatività MCP, il funzionamento H24 o la certificazione di un provider.

| Superficie | Risultato verificabile |
|---|---|
| Compilatore v1 | AST dichiarativo e immutabile; catalogo campi del chiamante con tipo e freschezza; limiti di profondità, nodi, arità, lista e numero decimale; nessun esecutore di espressioni |
| Condizioni | AND, OR, NOT annidati; EQ, NEQ, GT, GTE, LT, LTE, BETWEEN inclusivo, IN, NOT_IN; testo, booleano, decimali esatti senza float |
| Dati non disponibili | Provenienza temporale UTC; valori mancanti, invalidi, futuri e obsoleti → UNKNOWN; UNKNOWN non viene negato in TRUE; traccia deterministica ordinata per ogni condizione valutata |
| Replay | Nuova funzione Python offline per tape validato, mercato esplicito, rami con priorità dichiarata, osservazioni dal solo record corrente; UNKNOWN di un ramo con precedenza blocca la decisione; un solo segnale virtuale a riga |
| Causalità | Riutilizza il simulatore di esecuzione esistente con quote strettamente successive alla decisione; cutoff esclusivo su osservazioni, simulazione e valutazione delle posizioni |
| Contabilità | Fee e slippage applicati dal simulatore esistente; gross P&L = marked P&L netto + commissioni, quindi dopo slippage; golden oracle indipendente con net +12 e gross +14 |
| Riproducibilità | Digest della strategia compilata (versione, rami, azione simulata, quantità, scadenza, tipi e soglie di freschezza), tape e report; alterare dati futuri cambia il digest del tape, non le decisioni o i mark al cutoff |
| Isolamento | Nessun nuovo tool o scope MCP, nessuna rete, credenziale, scrittura sul provider, invio esecutivo o attivazione |

Aperti dentro R1 e **non dichiarati completati**: FOR, ONCE, CROSS ABOVE/BELOW,
IF/THEN/ELSE come state machine esplicita, replay con stato temporale condiviso
e tracciamento di regole di uscita/protezione complesse oltre ai rami prioritari
della prima tranche. Questa tranche è limitata a campi osservabili sulla tape
corrente, un mercato e BUY/SELL esclusivamente virtuali nel replay. Non sostituisce
B1 (bozze), T1 (server/scheduler autonomo) o M1 (superficie MCP).
Il limite del report offline è verificato prima dell'elaborazione; non tronca
silenziosamente segnali o tracce. Il digest certifica identità riproducibile, non
l'autenticità del dato dichiarato dal mittente della tape.

Test mirati: `PYTHONPATH=src python -m unittest discover -s tests -p 'test_r1_strategy*.py'`.
Compatibilità: `PYTHONPATH=src python -m unittest discover -s tests -p test_r101_backtest.py`.
