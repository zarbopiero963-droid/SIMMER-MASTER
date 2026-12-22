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

R2 — revisione iniziale NON APPROVABILE: B1 e B2. Rimosso mkdir/open
sulla destinazione richiesta e link per nome di un temp chiuso: staging
privato casuale, payload fd tenuto aperto, verifica identità/layout/byte
prima e dopo rename atomico no-replace e verifica del parent. Test gara
con directory realmente preesistente, sostituzione dello staging dopo open,
hardlink estraneo e sostituzione byte sullo stesso inode: nessun successo
falso, nessun overwrite del file preesistente, nessun fallback se rename
atomico non disponibile. Una gara tardiva può lasciare artefatti privati
incerti senza ricevuta di successo: non riutilizzare; l'UID del proprietario
è confine di fiducia e può modificare i file anche dopo la verifica.
Nessuna nuova certificazione operativa.
R2 suite mirata: 74 totali, 73 PASS / 1 SKIP storico; 13/13 test Product
Ops. Wheel R2 costruito/installato offline, modulo e entrypoint verificati;
plan/diagnose/backup/restore dalla console installata PASS con identità
sintetiche e nessuno staging residuo nel percorso normale. Revisione
indipendente e CI sullo SHA finale ancora necessarie.

## Tranche di osservazione risorse (base #164)

Main di partenza `f056dba76a17aef7b73cc36afa034cf115553cbc`,
CI post-merge #164 2/2 verde. `observe-resources` aggiunge esclusivamente
un osservatore foreground locale dei contatori Linux visibili, con prove
di durata da primo campione completo, gap BOOTTIME, soglie RAM e
filesystem, campioni JSON Lines e uscita non-zero al primo problema.
La soglia scelta per il futuro collaudo congiunto Agent37 è 1536 MiB RAM:
non si avvia tale collaudo da questo helper. Nessuna attestazione di
workload, per-process CPU/RSS, cgroup, H24 o disponibilità pubblica.
STOP_REQUIRED informa il supervisore, non arresta processi.
22/22 test Product Ops mirati (13 preesistenti +9), con falsi PASS
negati su gap, bassa risorsa, dato assente, clock, permessi, sintassi e
latenza della prima lettura. Smoke CLI effettivo cloud privato
1 secondo e 2 campioni, nessuna rete. I test sintetici non dimostrano
la continuità H24 né il carico della VPS Basic. Nessun incremento DAG:
40/76 software, 36 residue +19 condizionali; PRODUCT-OPS resta parziale.

R2 #165: revisione R1 NON APPROVABILE (B1 gap sequenziale, B2 durata
sovrastimata; M1 contatori impossibili; M2 supervisore/timeout).
Correzione: finestre conservative [inizio,fine] di ciascuna acquisizione,
gap superiore fine corrente − inizio precedente, durata inferiore inizio
corrente − fine prima acquisizione. Riproduzione B1 disco t0→t149
(gap90) ora STOP_REQUIRED; B2 ultimo campione disco t1/RAM t81 non
conclude al secondo campione, occorre una nuova osservazione reale.
Contatori fstatvfs/MemTotal incoerenti non verificabili. Guida specifica
supervisore esterno per syscall/pipe bloccata; nessun processo controllato.
Suite mirata R2 25/25 Product Ops; revisione indipendente sullo SHA
aggiornato e CI complete richieste. H24 NOT_RUN.
