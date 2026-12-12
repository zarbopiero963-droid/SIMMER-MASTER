# R21 · Preparazione offline, nessuna autocertificazione

[Criteri permanenti](../../roadmap/HARD_REAL_MCP.md) · [Mandato universale](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7434501709) · [Piano R22+](../../roadmap/UNIVERSAL_PORTABILITY.md).

Con `python -m audit.r21_campaign` la CI valida baseline e identità del candidato
R20. L'albero del merge in sviluppo coincide con quello della build; il commit
del candidato, non il merge né questa PR documentale, è il riferimento delle
prove. SHA del wheel e dello ZIP provengono dalla [CI R20](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/47493877366).
Il comando accetta facoltativamente `--archive` o `--wheel`: verifica quei byte
soltanto se forniti, altrimenti registra NOT_READ. Verificare e conservare il
pacchetto prima della scadenza dell'artefatto CI, senza installarlo né sostituirlo
con una ricompilazione non identica. La preparazione stampa esiti NOT_RUN e rifiuta
la promozione anche in presenza degli artefatti corretti.

- **R21 autentica rimane aperta**, 0/24, inclusa HRM-05. Nessun ambiente esterno,
  release o consenso specifico a startup, fault, grant, letture o mutazioni
  provider è stato usato da questa preparazione. Nessuna prova autonoma H24.
- ChatGPT: [percorso Sites su Plus](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7433758141)
  e [collegamento remoto](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7433714110)
  hanno prerequisiti diversi. Eseguire `sm_get_health` dalla chat e correlare
  richiesta e risposta allo stesso ID registrato sul gateway e al riscontro
  autentico di Simmer, poi ripetere su Android e OpenClaw indipendentemente.
- Con un futuro candidato che modifica runtime o pacchetto, fissare una nuova
  baseline e ripetere i casi interessati. Il ref di sviluppo può avanzare;
  un PASS attribuito a un candidato non si trasferisce all'altro.
- Formato per prove esterne: ID caso, SHA/tree/digest wheel, ora UTC/finestra,
  ambiente e client/versione, perimetro consentito, risultato atteso, osservato,
  provenienza e correlazione redatte, latenza/risorse applicabili, stato ed
  evidenza per revisore indipendente. Non archiviare token, account, log grezzi
  o dati finanziari personali in GitHub pubblico.
