# Revisione delle 94 righe LOCALE di V2

Input: matrice al commit `ee5df53`; sorgenti congelati `simmer-sdk 0.27.3` e `simmer-mcp 3.5.13`. Il [CSV](LOCAL_CLASSIFICATION_REVIEW.csv) contiene una decisione univoca per ogni ID, PR suggerita e rinvio al punto del sorgente. Nessun programma upstream è stato avviato; nessun esito funzionale o entitlement certificato.

| Decisione | Righe | Implicazione |
|---|---:|---|
| LOCALE_INTERNO | 62 | Helper locale o confine interno del replay; non equivale a un nuovo tool. |
| LOCALE_TOOLKIT | 6 | Componente locale riutilizzabile in interfaccia controllata. |
| LOCALE_COMPOSTA | 3 | Funzione trasversale/prodotto e CI, nessun servizio nativo attestato. |
| LOCALE_RETE_TERZA | 4 | Store/cache o acquisizione condizionale; offline va imposto, non presunto. |
| LOCALE_CON_RETE_OPZIONALE | 2 | CLI e run_backtest hanno percorso locale e possibile fetch provider. |
| NATIVA_MCP_LOCALE | 2 | Tool ufficiali list_skills e get_skill_docs, operano sulle skill locali. |
| NATIVA_MCP_RETE | 1 | troubleshoot_error invoca POST pubblico e può degradare a pattern locale; separare le prove. |
| NATIVA_SDK_RETE | 2 | Le funzioni tape effettuano chiamate provider con Bearer. Le rotte sono note da sorgente SDK e non censite come OpenAPI dello snapshot. |
| SOLO_FONTE | 12 | Skill istruzione senza entrypoint, Protocol senza corpo o validatore di percorso wallet non rilasciato. |

Le rotte dell'app replay, anche quando identiche ai path provider, sono soltanto uno specchio locale. Verifica confinante fuori dalle 94 righe: il preflight bundled ha entrypoint Python, richiede chiave e costruisce un client SDK in sola lettura; wallet-setup è invece una skill istruzione senza entrypoint. Non inferire da questi riscontri autorizzazione, piano, capacità di scrittura SIM o copertura di mercato.
