# SM-DEC-0010 · Riesame statico SDK e rilievi Atlas V32

SHA del codice esaminato: `5f618579e6e2670e592dca27076f9e8cb75700db`. Tranche di audit senza modifiche applicative o autorizzazioni aggiuntive.

I 223 riferimenti al sorgente originale SDK sono stati riesaminati per comportamento e controparte nell'applicazione: 63 metodi di `SimmerClient` nel [registro sorgente](client-review.txt), 160 altri simboli nelle [quattro](SDK_FAMILIES_01.tsv) [tranche](SDK_FAMILIES_02.tsv) [per](SDK_FAMILIES_03.tsv) [famiglia](SDK_FAMILIES_04.tsv). Per ciascuno, la revisione distingue punto d'ingresso, helper, proiezione ristretta o analogo locale, percorso non portato e operazione negata. Traccia all'SDK fissato e riferimenti ai test non garantiscono compatibilità provider, scope, piano, unità o ricevute.

Esempi: il client SDK usa `readonly` soltanto in un adattatore controllato per il briefing; la proiezione REST di posizioni SIM non equivale alle ramificazioni paper, venue e wallet del metodo SDK. Le rotte del server replay sono interne al simulatore e le letture di tape ufficiali non sono sostituite integralmente dal caricamento locale. Il lettore pubblico HIP-4 è un analogo ristretto, non un client per ordini o dati privati.

[Otto rilievi Atlas](ATLAS_V32_REVIEW.tsv), con esito circoscritto, evidenze, ostacoli e criteri nel [registro delle lacune](../../../MASTER_GAP_REGISTER.csv). A1/A2 sono corretti nel perimetro locale, A5 per i comandi storicamente obsoleti (i numeri citati rimangono da leggere come storico), A7 falso positivo per gli artefatti tracciati. A3 rimane parziale, A4 e A6 senza prove autentiche, A8 aperto: il recovery non prova il riordino della directory temporanea dopo arresto.

Per rigenerare, senza installare né importare l'SDK:

```bash
python audit/reconciliation_sdk_families.py --sdist /path/to/simmer_sdk-0.27.3.tar.gz --out /tmp/0010-sdk-review
cp evidence/reconciliation-0010/sdk-semantics/generated.sha256 /tmp/0010-sdk-review/
(cd /tmp/0010-sdk-review && sha256sum --check generated.sha256)
```

Questo riesame non è il rapporto conclusivo: completare i legami esatti ai test e la valutazione dei piani/configurazioni, deduplicare le lacune e definire le loro dipendenze e criteri, prima di assegnare le PR residue. Nessuna prova autentica effettuata.
