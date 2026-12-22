# PRODUCT-SETUP (DAG70) — tranche guidata privata per Toronto

Base `9e11b3c87226f5f5df687a5db2772a897153b7f2` (#162).
Riusa U-98-INSTALL, U-98-HOST-RECOVERY e M1. Perimetro
iniziale: plan/template/check/check-pair e avvio foreground esplicito
di due risorse GET-only su loopback, mai pubblicazione, deploy
permanente, mutazione finanziaria o integrazione esecutiva.
Guida in italiano: [PRODUCT_SETUP_TORONTO_READONLY.md](../../docs/PRODUCT_SETUP_TORONTO_READONLY.md).

| Requisito | Evidenza software | Stato operativo |
|---|---|---|
| Installazione portabile | Reuse U98 wheelhouse/receipt; entrypoint incluso nel wheel | NOT_RUN su VPS candidata |
| Configurazione iniziale | Schema chiuso, modelli pubblici non segreti, file privati, no symlink, pin account obbligatorio | Pin titolare da ottenere |
| Credenziali | Introspection secret e chiave locale su file privato, niente eco o segreti nei report; no client credential enrolment | NOT_RUN autentico |
| Isolamento risorse | Due resource setup, porte distinte, issuer/subject coerenti, introspection client/secret distinti, pair check | HTTPS/OAuth esterno NOT_RUN |
| Artifact | Receipt manifest/venv/version validati; prova sorgente non attestata dal receipt | Gate di provenienza separato |
| Preflight | Check non mutativo, solo bind/release loopback e contatori risorse | Capacità H24 NOT_RUN |
| Avvio locale | Explicit --serve only, vincoli receipt/porta, host loopback, no proxy headers/log/ws, no fallback | Non attivato sulla VPS |
| MCP | Native loopback HTTP discovery da configurazione con introspezione sintetica, 20/12 tool | Provider autentico, ChatGPT/Claude NOT_RUN |
| Portabilità | Guida riuso bundle e credenziali, dominio facoltativo, no dipendenza hosting | Restore/H24 separati |
| Altri provider | Plan mostra profili esistenti non assemblati dal wizard | Residui espliciti, nessuna certificazione |

Nessun incremento del conteggio: PRODUCT-SETUP resta residua fino a
copertura degli altri profili e collaudi applicabili. 40/76 software
integrate; HRM-05, L1 complessivo e #152 restano distinti.
Il proprietario ha confermato il 22/12 che il saldo Cloud API non
sospende la sua VPS Basic; nessun blocco billing accertato. Nessuna
ricarica o modifica del piano; pin proxy A1 e consenso all'esposizione
rimangono distinti. LIVE OFF, MAINNET OFF, budget reale €0.

R2 chiarisce/perfeziona contatore disco (filesystem della release verificata
oppure CWD esplicitato) e pin manifest identico per coppia.
Test mirati 61 totali (60 PASS, 1 SKIP preesistente): 8 Product Setup,
49 HRM-05/A1/D1/L1/#144 e 4 U98 install; censimento cmp/diff check PASS.
Wheel locale costruito senza risoluzione dipendenze: entrypoint e file
modulo identici, esecuzione --plan dal wheel PASS. Non è attestazione
filiera/installer su VPS. CI e nuova revisione autonoma obbligatorie. Nessun operatore automatico, ordine, transazione, firma,
provider mutativo, account nuovo o servizio pubblico.

## Tranche inventario degli otto profili e preflight P2

Base main `2ec5cb125a0a70cd496c031a86e80c262f420004` (#170), tree
`f606fefe8621cdd9af995e834cb1682e84a3882e`; CI post 2/2 verde.
`--profile-plan` e la sezione aggiuntiva di `--plan` identificano otto
profili separati; conserva il percorso Toronto già esistente e dichiara
esplicitamente i tre wizard virtuali non assemblati. Il nuovo
`--check-public-profile` richiede receipt U98/manifest pin e interprete
release; verifica effettivo handler SDK `tools/list` su P2 usando un
trasporto che nega I/O, 12+1+8+6 nominativi espliciti, annotazioni e schemi
JSON, digest riproducibile, zero `tools/call`, zero provider I/O.
Privi di credenziali, rete, pubblicazione, operazioni finanziarie o avvio.
Non certifica client, account, provider, produzione, provenienza fonte o
H24; la composizione remota resta separata e i profili non assemblati
restano residui. PRODUCT-SETUP resta RESIDUA, contatore 42/78; 36 residue
incl #152, 19 condizionali. LIVE OFF, budget reale 0 €.

Collaudo autore: 62/62 mirati (5 nuovi, Product-Setup/Ops e P2), incluso
rifiuto deriva nomi/annotazioni/schema input-output/continuazione,
profilo/receipt errato e configurazione finanziaria. Wheel costruito
localmente senza indice o risoluzione dipendenze; entrambi i moduli e
entrypoint corrispondono. Installazione wheel in nuova venv privata con
copia delle dipendenze già qualificate localmente, `pip check` PASS;
quattro comandi console `--check-public-profile` con receipt sintetico
PASS 12/1/8/6. È un collaudo di packaging e percorso CLI, non una nuova
qualifica della filiera U98, di un host remoto o del provider.
