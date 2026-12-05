# R20 · Identità del candidato e gate di sviluppo

[Dossier](../reconciliation-0010/dossier/RESIDUAL_WORK.tsv) ·
[HARD_REAL_MCP](../../roadmap/HARD_REAL_MCP.md) ·
[Gap aperti](../../MASTER_GAP_REGISTER_FOLLOWUP.md) ·
[Suite R19](../residual-r19/README.md).

1. La CI costruisce due volte lo stesso wheel con data di build ricavata dal commit e
   strumenti di build esplicitamente versionati. Installa e collauda quel wheel; il
   verificatore confronta i byte di ogni file applicativo nel wheel con il tree Git
   esatto. Conserva wheel, manifest SHA/tree, versioni, log e hash come **artefatto CI
   di sviluppo**. Non pubblica un rilascio o un pacchetto in un registro.
2. Confronta inventario/contratti, matrici e assegnazioni con la baseline di R20;
   verifica che le policy di diniego non siano cambiate. 505 è il denominatore
   storico di tracciabilità, non di funzionalità certificate.
3. Controlla FAST/HARD/ROOT senza skip inattesi e le dieci suite offline, inclusi i
   due corpus storici. Il gate di promozione deve rifiutare comunque il candidato
   con codice 3: nessuna attestazione esterna configurata o sostituita da JSON locale.
   Il wheel da certificare è quello dell'artefatto identificato con digest esatto.
   Un commit di merge con lo stesso albero preserva il contenuto verificato ma non
   sostituisce lo SHA del candidato nei 24 collaudi.

## Profilo ChatGPT privato: prova locale

[Runbook](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7433714110) ·
[Alternativa Sites su Plus](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7433758141) ·
[OAuth OpenAI](https://developers.openai.com/plugins/build/auth).

L'API di composizione accetta un identificativo HTTPS canonico esplicito solo con
OAuth e il grant esatto **sm_get_health**. Host/Origin/peer locale non si allargano;
il CLI predefinito resta loopback. Challenge, risorsa protetta e audience
coincidono; non si deducono da X-Forwarded. I test a due client locali verificano
discovery e schemi I/O, rifiuto di argomenti imprevisti e tool SIM, correlation ID
distinti, revoca selettiva e assenza di bearer nelle letture mock. Non installa un
issuer/PKCE, TLS, tunnel o Site; in produzione la terminazione TLS, il mapping
autorizzato al listener locale e l'issuer devono essere qualificati separatamente.

## Raccolta R21, senza anticipare prove

Per HRM-05 conservare in privato: commit candidato, SHA del wheel, percorso di
connessione, client e superficie, ora UTC, tool chiesto, output strutturato
sanitizzato, request ID e riscontro nello stesso backend. Usare il profilo READ
reale dalla chat, senza web o sostituti. Un tool Sites locale invitato in chat
non basta se non raggiunge il candidato via collegamento autorizzato; il
runtime Sites non ospita direttamente il processo Python. Verificare in
separato Android e OpenClaw, revoca e recovery/soak. Non creare o pubblicare
app, tunnel o servizi senza consenso. **HRM-05 e tutti gli altri casi restano
NOT_RUN; 0/24. LIVE OFF.**
