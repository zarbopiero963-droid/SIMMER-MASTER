# U23 — SX-MCP: profilo isolato e letture V3

Unità 23 (BASE) del DAG, issue #115. Il binder esplicito, non installato
nel gateway STDIO/HTTP ordinario, riusa Registry e SXV3Read. Non contiene
un trasporto di rete; il test usa processi STDIO locali tramite SDK MCP e
risposte sintetiche deterministiche. L'host fidato sceglie i callback, il
profilo Toronto, l'identità di conto/portfolio/valuta e gli scope.
I parametri MCP non possono sostituirli. Il callback pubblico deve essere
privo di credenziali, quello privato deve essere limitato al conto
prestabilito e nessuno deve seguire redirect. Non è provata la sicurezza
di un futuro trasporto effettivo, né la provenienza delle credenziali.

| Superficie | Risultato software | Riscontro autentico |
|---|---|---|
| Catalogo, dati pubblici e metadata | 12 tool, chiamabili anche senza Account | NOT_RUN |
| Dati mercato con scope | 6 tool esposti solo con MARKET_DATA_READ | NOT_RUN |
| Letture account | 6 tool esposti solo con ACCOUNT_READ | NOT_RUN |
| Book corrente | Vista opzionale del singolo book iniettato nel profilo/account autorizzato; clock fidato (non dai parametri) e livelli assenti se non freschi, nessuna sottoscrizione o fallback | NOT_RUN |
| Singola | Solo ispezione di uno scenario sintetico di U21, fissato dall'host; no mutazione del ledger o accettazione di ordini/fill via RPC | TOR-SINGLES NOT_RUN |
| Wallet/Safe | U20 separata, non entra negli scope del profilo base | NOT_RUN |
| Multiple RFQ | U22 resta opzione isolata e non è importata/caricata dal profilo base | Gate RFQ per ruolo NOT_RUN; niente rotta UI-only |
| Client esterni | L'SDK locale verifica soltanto il contratto di processo STDIO | HRM-05 e certificazione Toronto per superficie client NOT_RUN |

Per la vista del book l'adattatore U19 usa una chiave opaca e deterministica
ricavata dall'identità canonica completa (compresi portfolio e valuta),
non il solo ID nativo. Il binding controlla anche mercato ed evento; un
cambio dell'identità del book dopo il bootstrap viene negato.

I 24 schemi generano input per operazione dal contratto fissato di U18;
la validazione semantica resta nel rispettivo adattatore. Il test copre
esattamente le stesse operazioni e non promuove le altre 36 nel pin OpenAPI,
le lacune U18 (es. risposta solo envelope) o quelle di connettività.
L'output MCP è un involucro esplicito
(source=ISOLATED_BACKEND, reference_environment=TORONTO, operation, data).
Non si riscrive il contratto provider; solo in questo involucro eventuali
numeri JSON con frazione/esponente sono resi stringhe decimali esatte
senza conversione binaria/arrotondamento, stringhe native e interi restano
tali. Una risposta con chiavi tipiche di credenziali, firma o autenticazione
viene rifiutata, non stampata. Un errore non riporta il corpo upstream.
Non si espongono firma, cancellazione, invio, rete LIVE, token o operazioni
finanziarie. Nessuna prova del provider, abilitazione di client o contabilizzazione.

Fonti: [DAG](E_EXECUTION_DAG_CANDIDATE.csv),
[mappa U18](SX_V3_READ_OPERATION_MAP.csv),
[sottogate Toronto](E_SX_TORONTO_SUBGATE_DEPENDENCIES.csv),
[scenari U21](SX_V3_ORDER_U21_OFFLINE.md),
[superficie RFQ QA](SX_RFQ_U22_OFFLINE.md),
[permessi provider](https://docs.sx.bet/developers/api-key-permissions).
