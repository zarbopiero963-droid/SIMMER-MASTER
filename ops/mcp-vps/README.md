# U-98-INSTALL — risorsa MCP privata dietro HTTPS

Il profilo installabile è **OAuth, solo verifica del gateway**, non una distribuzione
del server di autorizzazione né un accesso ChatGPT già qualificato. Non
carica credenziali dei provider, non espone strumenti operativi, non effettua
fallback a STDIO, bearer locale o un altro provider. Riuso: bundle sigillato
R26, Uvicorn, resource server OAuth esistente (introspezione HTTPS RFC 7662),
Nginx e systemd. Il client può scoprire la risorsa per mezzo dei metadata
standard. L'issuer HTTPS deve essere amministrato esplicitamente e fornire
access token con issuer, soggetto, audience e scope esatti. Nessun segreto
del client o password in Git, URL, argomenti o variabili di configurazione.
Le operazioni amministrative e la certificazione dei client sono separate.

## Provisioning deliberato, senza modifica dei servizi esistenti

Target proposti: Debian e Ubuntu su x86_64, Python ≥3.11 con venv, Nginx
con TLS, systemd con LoadCredential. ARM64, Compose remoto, failover,
migrazione fra host e compatibilità di client non qualificati qui.
Non eseguire su una VPS esistente senza autorizzazione al deploy.

1. Eseguire `python3 ops/mcp-vps/preflight.py` come inventario non mutativo, non come certificazione. Su macchina pulita verificare /etc/os-release, architettura, disco/RAM,
   disponibilità 8765 su loopback, 443 sul frontend e supervisore attivo.
   Un valore null indica un dato non disponibile, non un esito negativo o una conferma.
   La riuscita di un bind momentaneo non dimostra TLS o avvio permanente.
   Verificare che hostname DNS (A e, se presente, AAAA) punti al server,
   che IPv4/IPv6 e firewall corrispondano alla configurazione effettiva
   e che il certificato sia valido per quell'hostname. Non usare HTTP o
   saltare la verifica TLS. Dietro NAT verificare il percorso dall'esterno.
2. Installare il bundle approvato con [R26](../portable/README.md)
   in una directory nuova, con SHA manifest acquisito separatamente.
   Creare /opt/simmer-mcp come root con permessi 0700: l'installer rifiuta
   una cartella aperta ad altri o un antenato scrivibile da altri. Il
   servizio usa un utente dinamico e la release contiene solo software, non
   segreti: solo a installazione riuscita portare /opt/simmer-mcp a 0755 e
   rendere la release leggibile e attraversabile (`chmod -R a+rX`),
   lasciando la scrittura esclusivamente a root. Non puntare mai la
   release attiva a un'installazione fallita. Posizionare il launcher in
   /opt/simmer-mcp/gateway.py e la release selezionata sotto
   /opt/simmer-mcp/release. Non sovrascrivere una release attiva.
3. Creare /etc/simmer-mcp root-only; copiare oauth.example.json come
   oauth.json e configurare resource/issuer esatti. Creare tramite un
   editor sicuro sulla VPS il file introspection-secret; permessi 0600,
   proprietario root, niente echo o cronologia shell. systemd consegna
   copie private dei due file al processo. Configurare il servizio nella
   directory delle unità systemd, eseguire systemd-analyze verify e
   systemctl daemon-reload. Avviare il servizio solo dopo questi controlli.
4. Adattare nginx-mcp.conf.example nell'http context senza toccare altri
   vhost. Nginx termina TLS e inoltra solo due percorsi al listener
   127.0.0.1:8765; nessuna porta pubblica verso Uvicorn. Verificare con
   nginx -t prima di abilitare. I log di accesso per questo vhost sono
   disattivati, come quelli Uvicorn. Non abilitare log di debug o log
   di header/token; usare status, esiti HTTP e ID redatti.
5. Le prove attese su https://HOST/.well-known/oauth-protected-resource/mcp
   sono 200 e risorsa canonica, su /mcp senza token 401, con token corretto
   discovery del solo sm_capabilities. Identità/token non vanno inseriti
   nella riga di comando. Verificare che istruzioni non autorizzate siano
   negate e che il listener privato non sia raggiungibile dall'esterno.
   Per avvio automatico usare systemctl enable simmer-mcp dopo il collaudo.
   Provare riavvio controllato e assenza di segreti nei log.

## Stato delle evidenze

Le fixture esercitano il vero gateway OAuth con introspezione iniettata,
non un provider reale. Non attestano issuer, OAuth lato client, DNS/TLS
pubblico né riavvio su VPS. Il launcher Linux rifiuta file di configurazione o credenziali
non regolari senza attendere l'apertura di FIFO; queste verifiche non
sostituiscono il confine di isolamento systemd. Aggiornamento/rollback e ripristino tra host
restano U-98-HOST-RECOVERY; nessun deploy pubblico in questa PR.

La prova CI `prove-systemd.sh` è riservata al runner hosted effimero:
crea un bundle R26 sigillato nel job, usa l'installer offline nella radice
di release finale, avvia l'unità systemd e inoltra solo su loopback.
Il certificato del finto issuer e i valori sintetici servono esclusivamente
alla prova; l'ancora viene aggiunta alla copia installata nel runner,
non al bundle o a una release da distribuire. Il manifest generato nel
medesimo job prova il percorso di verifica, non la provenienza di release.
Il cambio di PID e le risposte HTTPS prima/dopo sono condizioni di successo.
Il test Ubuntu non certifica Debian, un deploy reale o client esterni.
