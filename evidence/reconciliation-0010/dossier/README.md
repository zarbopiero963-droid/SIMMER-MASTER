# Dossier di riconciliazione e piano residuo · SM-DEC-0010

**Perimetro verificato:** `5f618579e6e2670e592dca27076f9e8cb75700db`.
**Risultato:** 505/505 chiavi hanno un riscontro sul codice o sul motivo
di mancata integrazione, un livello di prova, requisiti residui e un
pacchetto che ne è responsabile. L'audit è una baseline di lavoro, non
una certificazione operativa e non l'esecuzione delle prove residue.

| Consegna | Evidenza |
| --- | --- |
| Registro e assegnazione | [Registro](../../../MASTER_GAP_REGISTER.csv) · [28 assegnazioni](GAP_OWNERS.tsv) |
| Numero e dipendenze | [21 PR pianificate](../../../MASTER_REMAINING_PR_ROADMAP.md) · [criteri per PR](RESIDUAL_WORK.tsv) |
| Riconciliazione funzionale/test | [Vista per chiave](../master-view/README.md), [criteri](../acceptance-planning/README.md), [assert MCP](../closure-plan/README.md), [SDK client](../sdk-test-mapping/README.md), [ultimi 216 assert](../assertion-disposition/README.md) |
| Certificazione | [24 casi autentici](../../../MASTER_CERTIFICATION_MATRIX.csv), [piano dettagliato](../closure-plan/HARD_REAL_CASE_PLAN.tsv), [dieci suite HARD](../mcp-handlers/HARD_SUITE_REVIEW.tsv) |

Il CSV `MASTER_DOSSIER_505.csv` nell'artefatto CI integra le fonti
immutabili del repository. Contiene esattamente **367 voci di inventario
(88 REST, 223 SDK e 56 altre), 137 contratti e un supplemento**. WebSocket
è esplicito: replay locale e integrazione nativa hanno criteri separati;
le fonti attuali non autorizzano a inventare un endpoint nativo.
Il minimo Pro e il wallet gestito sono un profilo progettuale, non
entitlement verificato: le capacità Free/Elite/private/dedicate restano
visibili con prova applicabile o blocker. Per gli helper l'effetto
richiesto è nel componente/contratto pubblico che lo usa, non una nuova
esposizione MCP.

**20 famiglie implementative/test + 8 rilievi Atlas** nel registro.
Le voci storiche A1/A2/A5/A7 non diventano lavori duplicati: mantenere
le regressioni; A3 rimane vincolato alla matrice, A4/A6 alla prova
autentica e A8 agli scenari di teardown/recovery. I pacchetti assegnano
tutti questi obblighi, senza equivalenza uno-a-uno tra righe, gap e PR.

I test richiesti nel CSV distinguono positivo, negativo e prova specifica
da acquisire. Una riga può corrispondere a uno scenario condiviso con
altre chiavi; non si usa 505 come numero di nuovi test. Distinzione delle
prove: esatta locale, mock, indiretta, soltanto di diniego, helper non
applicabile come tool e prova autentica non sono intercambiabili.
I 24 HARD_REAL applicabili e l'H24 hanno piani separati, **0 eseguiti**.
Prima di qualunque chiamata con possibili effetti server-side (anche
briefing/context), dimostrare la separazione SIM e l'impossibilità di
effetti reali o lasciare il percorso bloccato. Niente credenziali,
denaro, nuova spesa, esposizione, riavvio esterno, rilascio o LIVE.

Il verificatore rigenera il CSV e il riepilogo, controlla il perimetro
esatto, l'ordine del grafo e l'assegnazione di tutte le lacune.
Le tabelle sono un passaggio di consegne verso l'implementazione
consentita, non un'autorizzazione o un rapporto di collaudo eseguito.
