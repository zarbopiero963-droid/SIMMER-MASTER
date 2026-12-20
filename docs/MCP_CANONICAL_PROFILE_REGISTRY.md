# FU-98-B7: canonical registry, trusted scopes and discovery

The gateway constructs a single registry from explicit activation predicates
in `mcp_stdio.build_server`. Each declared contract and dispatch entry
must agree before the optional HTTP scope is applied. The registry then
uses exactly the same filtered names for discovery, validation and dispatch.
A trusted scope is a nonempty immutable subset on streamable HTTP; a scope
does not activate a tool or authorize its execution. Existing input/output
schemas, policy, fixture distinctions and on-wire resources remain unchanged.
The private profile labels describe activation only, not provider capability,
least privilege, or certification; portfolio discovery, for example, does
not imply a valid SELL adapter or grant.

## Reproduce the offline B/C comparison

From the repository root with the package available:

```bash
PYTHONPATH=src python -c 'from pathlib import Path; import json; from simmer_master.mcp.registry_audit import compare; print(json.dumps(compare(Path("evidence/total-reconciliation-20261218")), indent=2, sort_keys=True))'
```

The report traces all 88 B operations and 131 C rows bidirectionally:
67 B rows have nominal links (one links to two rows), 21 do not. Gateway
tools (97), CLI operations (30), private HTTP fixture (1) and PAPER tools
(3) remain separate. Provider runtime evidence stays NOT_RUN for this
documentary snapshot. The comparison records names and gaps but is not
loaded by the gateway and cannot create an implicit binding. Projections
and later client/provider certification remain separately planned.

The offline regression invokes the real gateway ListTools handler for four
representative trusted profiles: base STDIO, combined opt-in STDIO, selected
score STDIO, and explicit scoped HTTP. The transport fixture fails on any
I/O. Discovery and dispatch match C per name and activation tag, covering
all 97 gateway rows across the profiles. The comparator retains a reason
for each row excluded from each profile, and the nominal B links remain
separate. Selected score is an alternate registration path, not dutching;
the SIM fixture is not the protected provider order path. The alternate
protected path is catalogued by its tag but is not executed by this audit.
