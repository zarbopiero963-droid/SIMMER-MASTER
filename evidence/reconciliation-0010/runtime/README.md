# Corrispondenza dichiarazioni ↔ log software #36

Fonte [job 145174156070](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/47371176233/job/145174156070),
head 09f56e37a6ebcc982991e75dacd2c1575f61ef03. Confrontato con il merge di codice
5f618579e6e2670e592dca27076f9e8cb75700db: stesso Git tree
aab31d3fd65d7315f6370b9931fe857bbfc3f36d e nessuna differenza di file fra i due SHA.
Output ridotto alle sole dichiarazioni test, senza log grezzi. Azione di audit,
non nuova esecuzione. Ricalcolato il censimento pin; i due SHA di riepilogo
coincidono con il report già versionato (riproducibile anche dopo la scadenza
dell'artefatto CI, senza dipenderne).

Estratti gli ID unittest con il nome del metodo e percorso della classe,
anche quando stdout e stderr si intercalano. I soli prefissi di discovery
fast. e hard. sono normalizzati. Il matching per modulo, classe e metodo è
univoco; la riga del censimento restituisce il percorso completo. Un ID
eccedente, mancante o ambiguo non va consolidato come PASS.

**47 FAST + 62 HARD + 174 ROOT = 283 esecuzioni**, classificazione aggregata
OK per le tre invocazioni, senza skip riportati. **258 dichiarazioni distinte
corrispondono esattamente agli ID eseguiti; 25 sono seconde esecuzioni** dovute
all'intersezione fra percorsi di discovery. Questo non significa 25 test
duplicati nel codice, né copertura semantica garantita. Una dichiarazione
può avere molti sottocasi o verificare una sola parte del contratto.

Il [CSV](job-145174156070-methods.csv) conserva il legame file/classe/metodo,
suite e numero delle esecuzioni; [riepilogo](job-145174156070-summary.json).
Copertura, qualità delle asserzioni, unità e provenienza fixture restano in
riesame. Nessuna evidenza autentica Simmer/Atlas.
