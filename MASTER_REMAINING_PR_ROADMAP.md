# MASTER · Roadmap definitiva residua

**Stato: NON DETERMINATA.** SHA del perimetro iniziale:
5f618579e6e2670e592dca27076f9e8cb75700db.
Non si applica alcun tetto numerico. La precedente stima 8–12 non è una
roadmap, né un criterio di completamento. Fino alla pubblicazione
della [riconciliazione integrale](MASTER_RECONCILIATION_REPORT.md) e del
rapporto al proprietario, consentiti solo il lavoro di audit e la relativa
documentazione, non nuove PR funzionali.

La sequenza sarà ricavata da [gap](MASTER_GAP_REGISTER.csv),
[copertura test](MASTER_TEST_COVERAGE.csv), [collaudi autentici](MASTER_CERTIFICATION_MATRIX.csv)
e matrice operativa. Per ogni tranche futura si indicheranno dipendenze,
capacità/contratti/moduli, gate, test/retest, evidenze, prerequisiti e
autorizzazioni, comprese le PR esclusivamente dedicate a sicurezza,
test, integrazione, recovery, infrastruttura e certificazione.

## Vincoli di precedenza già evidenziati, senza numerare PR

- Isolamento dei possibili effetti provider e identità/scoping precedono
  ogni lettura autenticata, così come i limiti di piano precedono ogni
  prova su un account. La modalità LIVE o l'uso di denaro reale non sono
  autorizzati.
- Letture di mercato, regole evento, unità e fee documentate precedono
  la verifica dei calcoli, delle anteprime e dei residui dopo eseguiti;
  le azioni SIM eventualmente applicabili seguono un gate separato.
- Prenotazione, idempotenza e riconciliazione precedono qualsiasi
  prova SIM con effetti, cashout e lavorazione di batch.
- Recupero locale e protezioni dei trasporti precedono installazione,
  H24 e collaudo di client/host autorizzati; i collaudi autentici non
  sostituiscono le dieci HARD offline.
- Report indipendente e controllo di completezza vengono prima di
  qualsiasi successiva richiesta di promozione. I 24 casi rimangono
  NOT_RUN finché non soddisfano i propri prerequisiti.

Queste sono dipendenze di sicurezza e di prova, **non** una sequenza
definitiva di implementazioni o una suddivisione in PR.
