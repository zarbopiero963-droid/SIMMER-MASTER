# SM-DEC-0010 · Traccia delle prove SDK e dei componenti

Codice esaminato: `5f618579e6e2670e592dca27076f9e8cb75700db`. Per i 63
metodi di `SimmerClient` la [mappa](client-test-groups.tsv) collega
asserzioni puntuali alla sola semantica che dimostrano: due riferimenti
esercitano direttamente il costruttore limitato e il briefing SDK con
trasporto di prova. Gli altri 61 sono prove correlate (proiezioni REST,
guardie, replay, fixture, esclusioni o validazione), non prove di parità
diretta. Ad esempio, includere l'import nel set statico di scritture
escluse non è un test positivo di import, e l'anteprima locale non prova
l'esecuzione di una posizione.

La seconda vista verifica i riferimenti per 160 altri simboli SDK e 56
voci non REST/SDK: 214 riferimenti a file di test candidati, 2 senza un
file di test individuato nel riesame. I riferimenti a file non vengono
promossi a prova dell'asserzione senza verifica puntuale. Un wrapper
`tests/pr17_worker_test.py` non definisce proprio corpo di test nel
censimento: importa classi/fixture, da collegare agli ID delle
dichiarazioni effettive prima di contarlo. Nessuna prova autentica
eseguita o dedotta.

Per riprodurre le due viste dai registri fissati:

```bash
python audit/reconciliation_sdk_test_overlay.py --out /tmp/0010-sdk-tests
cp evidence/reconciliation-0010/sdk-test-mapping/generated.sha256 /tmp/0010-sdk-tests/
(cd /tmp/0010-sdk-tests && sha256sum --check generated.sha256)
```

Per l'assegnazione definitiva restano da qualificare il comportamento
pubblico di ciascun helper, la corrispondenza delle asserzioni e le
condizioni di piani/provider. La sequenza dipende dai risultati e
non si ricava contando nomi o file.
