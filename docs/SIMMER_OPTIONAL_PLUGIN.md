# MP-SIMMER-OPTIONAL · provider boundaries (#113 M05)

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

The installed package can initialize the neutral MCP STDIO bootstrap without a
Simmer account, API key, SDK, subscription or network connection:

```sh
python -m simmer_master.multiprovider.stdio --without-simmer
```

This is an explicit standalone profile. Its catalogue is empty until independent
adapters are installed by future units; it is not evidence that a provider is
available. Provider options cannot be combined with this profile. Local PAPER
inspection remains the separate `simmer-master-paper-mcp` entrypoint and does not
gain access to Simmer.

Existing `simmer-master-mcp`, `python -m simmer_master.mcp_stdio` and
`simmer-master-http` invocations retain their contracts and authorization rules.
The multiprovider STDIO bootstrap without `--without-simmer` forwards the
existing STDIO flags to the existing Simmer gateway, including its validation.
The lazy Simmer plug-in uses the same REST read adapter, explicitly pinned
guarded SDK adapter and native MCP relay policy. The native relay binding
constructs the existing guarded callable only with the caller's authorized
arguments; it does not launch a native server or grant execution. No new
credential store, SDK dependency, transport, write path or scope is introduced.
An error from the enabled gateway propagates; no other provider, fixture,
profile or venue is selected. Switching back means relaunching the prior
command, not migrating or mutating data.

Offline validation exercises the dependency-free STDIO handshake and empty
catalogue in a cold child process that rejects Simmer imports, Simmer
environment lookups and outbound connections. Other tests cover exact
delegation, errors without fallback, and refusal of mixed flags. These do not
certify connectivity, order execution or any account permissions.

The enabled-path offline checks also use a real STDIO session and REST adapter
with only the HTTPS boundary replaced by a 503 fixture. They check the
`UPSTREAM_UNAVAILABLE` result without fixture or provider substitution. The
real guarded SDK binding rejects an invalid archive pin with no REST fallback;
the real native relay rejects an unavailable preflight, denies the subsequent
request and never calls dispatch. No real credentials or remote calls are used.
