# E · Mappatura delle lacune F01–F09 e delle schede della roadmap sul piano E

Fonti:
- [MASTER_GAP_REGISTER_FOLLOWUP.md](../../MASTER_GAP_REGISTER_FOLLOWUP.md), F01–F09;
- [roadmap/UNIVERSAL_PORTABILITY.md](../../roadmap/UNIVERSAL_PORTABILITY.md), schede R22–R30+;
- per F01/F09, F02/F03 e F01/F09: [residual-r22](../residual-r22/README.md), [residual-r23](../residual-r23/README.md) e [residual-r24](../residual-r24/README.md).

Le etichette R dei titoli delle PR GitHub non coincidono con le schede della roadmap: per esempio la PR "R27" è il laboratorio Colab e la PR "R28" contiene i profili hosting. Qui "scheda" indica sempre la riga della roadmap.

## Lacune F01–F09

| Lacuna | Stato su main | Righe del piano E |
|---|---|---|
| F01 parità REST/SDK/MCP | aperta (residual-r22, r24) | FU-98-B7, FU-98-A |
| F02 transizione fra host e riconciliazione degli intenti sospesi | aperta (residual-r23) | U-98-INSTALL (fra host); FU-102-JD e 102-C (intenti ambigui SIM) |
| F03 capitale condiviso, riciclo e redemption | aperta (residual-r23) | R101 (riciclo dopo riconciliazione autorizzata); FU-98-B7 (redemption nativa) |
| F04 ordini SIM autentici | aperta | 102-C |
| F05 batch e parziali | aperta | FU-98-B1 |
| F06 cashout totale/parziale | coperto in SIM da #100 (SW-LIFE-02/03) secondo [#98](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/98#issuecomment-7811896635); il registro F non è aggiornato | verifica in HARD-FINAL |
| F07 stop-loss / take-profit | aperta | FU-98-B5+B6 |
| F08 dutching | aperta | FU-98-B2 (condizionale) |
| F09 integrazione nel gateway e nei client | aperta (residual-r22, r24) | U-98-INSTALL, HRM-05, FU-98-A |

## Schede della roadmap R22–R30+

| Scheda | Righe del piano E | Nota |
|---|---|---|
| R22 inventario riconciliato | FU-98-B7 | |
| R23 ledger e portabilità dati | U-98-INSTALL (F02), R101 (F03) | ledger SQLite/PostgreSQL integrato; restano F02 e F03 |
| R24 gateway e confini di accesso | U-98-INSTALL | |
| R25 adattatore Sites e profili client | HRM-05 | |
| R26 installazione riproducibile | U-98-INSTALL | stato di chiusura scheda per scheda: ASSUMED aperto |
| R27 profili hosting | U-98-INSTALL | stato di chiusura scheda per scheda: ASSUMED aperto |
| R28 operazioni SIM e piani | 102-C, FU-98-B1…B4 | |
| R29 strategie e segnali H24 | R101, FU-98-B2, FU-98-B5+B6 | |
| R30+ convergenza e certificazione | R103, HARD-FINAL | |

## Linee di continuità della #111

| Linea | Righe del piano E |
|---|---|
| 1 registro della disponibilità per provider | C111-AVAIL |
| 2 dati obsoleti esposti via MCP | R103 |
| 3 adattatori diretti | C111-INDEP (Polymarket REST+WS), R104 (Kalshi) |
| 4 ledger e simulazione proprietari | C111-OWNSIM |
| 5 riconciliazione dopo il ripristino | C111-RESTORE |

Le 26 schede della [#2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7559747766) sono assegnazioni, non PR. La loro mappatura scheda per scheda è NOT_RUN in questa tornata.
