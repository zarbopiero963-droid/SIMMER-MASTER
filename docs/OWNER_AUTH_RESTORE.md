# Ripristino dell'accesso MCP del proprietario

Ricostruisce issuer OAuth e resource server MCP dall'archivio privato del
23/12, **senza nuova registrazione**: stessa password, stesso Authenticator,
stesso `subject`, stessi client e stesso indirizzo. Sostituisce il programma
originale perduto (`BLOCKED_CANONICAL_SOURCE`). Riferimenti: HRM-05, #181.

Non avvia servizi, non apre porte, non contatta nessuno e non modifica mai
l'archivio. Non autorizza alcuna pubblicazione.

## Comandi

```text
python -m simmer_master.ops.owner_auth check --baseline ARCHIVIO
python -m simmer_master.ops.owner_auth stage --baseline ARCHIVIO --destination NUOVA --issuer-port 19091 --resource-port 18761
```

- `ARCHIVIO` e `NUOVA` sono percorsi **assoluti**, senza `..` né collegamenti
  simbolici: altrimenti il comando rifiuta.
- `check` dice solo se l'archivio è autentico e compreso per intero.
- `stage` crea `NUOVA` (0700, file 0600), che non deve esistere e deve stare in
  una cartella privata **fuori dall'archivio**. La cartella si usa solo se il
  comando è uscito con 0 **e** contiene `COMPLETE`: un errore durante l'ultima
  sincronizzazione può lasciare il marcatore. In ogni altro caso, ripetere con
  un nome nuovo.
- Uscita 0 oppure 2 con un codice fisso. Nessun percorso, nome o segreto viene
  stampato.

| File | Contenuto |
|---|---|
| `issuer/configuration.yml` | Authelia 4.39 solo su loopback, con chiavi e segreti di servizio **nuovi** |
| `issuer/users.yml`, `totp.yml`, `identifiers.yml` | Hash della password, MFA e `subject` originali |
| `resource/setup.json`, `introspection-secret` | Profilo `TORONTO_CATALOG_READ`, controllabile con `simmer-master-setup` |

`read_env_path` è vuoto: gli strumenti di mercato richiedono il collegamento
esplicito della chiave di sola lettura.

## Preparazione dell'issuer

Dalla cartella `issuer`, con il binario Authelia già verificato:

```text
authelia config validate --config configuration.yml
authelia storage migrate up --config configuration.yml
authelia storage user totp import --config configuration.yml totp.yml
authelia storage user identifiers import --config configuration.yml identifiers.yml
```

All'avvio Authelia controlla l'ora con un server NTP pubblico: è l'unico
contatto esterno, utile perché i codici MFA dipendono dall'ora.

Authelia crea da sé `db.sqlite3` con permessi 0644: resta protetto dalla
cartella 0700.

## Durata e richieste dei client

- Valgono i tempi predefiniti di Authelia: un'ora per l'accesso, 90 minuti per
  il rinnovo. Dopo una pausa più lunga serve un nuovo accesso con MFA.
- Il client deve indicare la risorsa MCP (`resource` o `audience`): senza, il
  token non vale per il nostro server e viene rifiutato.

## Garanzie

- L'archivio è AES-256-GCM: un solo bit diverso, la chiave sbagliata, un file
  in più o in meno o permessi troppo larghi portano al rifiuto.
- Lo schema è chiuso: un campo o un valore non previsto è un rifiuto, anche se
  il sigillo è valido. Per la MFA: 6 o 8 cifre, periodo da 15 a 99 secondi
  (15 è il minimo documentato da Authelia), segreto di almeno 20 byte. `check`
  non sostituisce `authelia config validate`, che resta obbligatorio.
- Solo il proprietario, solo con password **e** MFA. PKCE S256, consenso
  esplicito, scope e indirizzi di ritorno esatti. Reimpostazione e cambio della
  password disattivati.
- Sessioni e token di un issuer precedente non valgono: chiavi e database sono nuovi.

## Prove

- Test offline su identità sintetiche: `tests/test_owner_auth.py`.
- Laboratorio con Authelia 4.39.28 vero, solo su loopback e con un'identità
  **sintetica**: i due client ottengono un token accettato dal verificatore
  MCP. Password errata, sola password e scope non registrato sono rifiutati.
  Dopo un secondo ripristino i vecchi token sono rifiutati e lo stesso accesso
  funziona. Il laboratorio non fa parte della CI.
- Archivio reale, sola lettura sulla VPS: sigillo valido e campi conformi,
  controllati da uno **script equivalente**.

## Non provato

- Questo modulo sull'archivio reale: `NOT_RUN`.
- Accesso del proprietario con le credenziali vere: `NOT_RUN`.
- Collegamento da ChatGPT e Claude: `NOT_RUN`.
- Riassegnazione dello stesso indirizzo pubblico da parte della piattaforma.
- Lettura del backup portabile cifrato con passphrase: non implementata.
- La pubblicazione resta soggetta ai gate già registrati: risorse, sicurezza,
  collaudo congiunto di almeno 24 ore e verifica indipendente.
