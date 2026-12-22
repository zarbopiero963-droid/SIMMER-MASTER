# PRODUCT-OPS (DAG71) — tranche privata configurazione Toronto

Base `70f16a368d426c15305a43012415ba6e52963275` (#163), tree `b6d0db25c29222d77bf93d734902e74c5cb4fc69`.
La CLI offline `simmer-master-product-ops` estende la portabilità del solo
setup locale di #163. Guida: [PRODUCT_OPS_PRIVATE.md](../../docs/PRODUCT_OPS_PRIVATE.md).

| Requisito | Evidenza software | Stato operativo |
|---|---|---|
| Diagnostica privata | Schema e receipt #163, contatori RAM/disco, scope esplicito, soglie opzionali, no bind | NOT_RUN su VPS candidata |
| Backup setup non segreto | Campi statici allowlist, path read.env e pin release rimossi, no secret file, digest, publish no-overwrite | NOT_RUN sul setup del titolare |
| Restore bozza privata | Digest separato, validazione schema e canonicalità, nuovo dir 0700 / file 0600, `setup.draft.json`, pin/path nulli, nessuna attivazione | Rebind/riqualifica titolare necessaria |
| Isolamento | Nessun DB, token, grant, provider o processo; flag LIVE rifiutati anche se false | Nessuna pubblicazione |
| Portabilità | Riuso U98 per wheelhouse e rollback replay, separazione dal backup DB e fencing già previsti | H24/host indipendente NOT_RUN |

Nessun incremento del conteggio: PRODUCT-OPS complessiva resta residua;
40/76 software +19 condizionali invariato. Restano aperti backup dei dati
operativi, supervisione, aggiornamenti, log/notifiche, test congiunto H24
con soglie/arresto, migrazione reale e altri profili. #124/U40 non
sostituiti; #163 rimane distinta. Nessuna credenziale, servizio nuovo,
ordine, firma, fondo, pubblicazione o spesa. LIVE OFF.

Collaudo locale dell'autore: 68 test mirati, 67 PASS / 1 SKIP preesistente
(`test_product_ops` 7/7, regressioni bootstrap/HRM-05/A1/D1/L1/U98).
Wheel costruito e installato senza rete/indici o dipendenze aggiuntive;
entrypoint e modulo identici alla sorgente, esecuzione console di
plan/diagnose/backup/restore con identità sintetiche e bozza non operativa
PASS. Il censimento usa l'inventario dei file del tree base verificato
più il nuovo modulo; rigenerare dopo staging e verificare in CI. Non è
qualifica della filiera, del titolare, di un host remoto o del provider.
