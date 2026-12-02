# SECURITY.md — SIMMER MASTER

## Politica di Sicurezza

### Segreti e Credenziali

| Risorsa | Posizione | Note |
|---------|-----------|------|
| `SIMMER_API_KEY` | `~/.simmer/secrets.env` | Permessi 600, **MAI** nel repo |
| `secrets.env` | Locale | Escluso da `.gitignore` |
| Token GitHub | `~/.config/gh/hosts.yml` | Locale, non nel repo |

### Regole di Non-Esposizione

1. **Mai** committare file `.env`, `secrets.env`, chiavi API, token
2. **Mai** hardcodare credenziali in script o config
3. **Sempre** usare variabili d'ambiente o file locali fuori dal repo
4. **Sempre** eseguire scansione segreti prima di ogni push

### Scansione Segreti

Eseguita prima di ogni commit con pattern:
- `SIMMER_API_KEY`
- `gho_` (GitHub token)
- `sk-` (OpenAI/Anthropic keys)
- `password`, `secret`, `token` in assegnazioni

### Reporting Vulnerabilità

Se scopri una vulnerabilità di sicurezza, **non** aprire issue pubblico. Contatta direttamente l'amministratore.

### Modello di Minaccia

- Attacco: Esposizione credenziali → Accesso non autorizzato Simmer/GitHub
- Mitigazione: Rotazione chiavi, audit regolare, secret scanning automatico

---

**Stato:** Nessuna vulnerabilità nota al 2026-12-02