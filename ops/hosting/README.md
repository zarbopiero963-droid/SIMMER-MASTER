# R28 · Hosting checklist, offline and non-deployable

This is a portable review layer for the exact R26 replay package. The
command only reads a versioned registry and prints an inert JSON plan.
It does not create hosting resources, infer credentials, start a service,
buy anything, allocate a route or change a ledger.

```text
python ops/hosting/review_plan.py --profile compose --candidate-sha REVIEWED_COMMIT --wheelhouse-sha256 TRUSTED_MANIFEST_SHA256
```

Every plan starts with zero services and replicas, public ingress disabled
and all prerequisites unmet. A documented platform feature is not
evidence that our image has run on that platform. Do not pipe this output
into a platform CLI. The boot, pause, backup and rollback offline proof
remains in [R26](../portable/README.md).

| Profile | Isolated shape to qualify later | Storage and recovery gate |
| --- | --- | --- |
| Linux VPS | Native Python under a dedicated service identity, start manually | Private directory; restore a copy before switching |
| Windows VPS | Native Python and private ACLs, start manually | Check identity, ACLs and archive read-back |
| Compose | R26 network-none replay, no published port | Dedicated volume; preserve old volume for rollback |
| Render | Background worker, not a public web service ([service types](https://render.com/docs/service-types)) | [Disks](https://render.com/docs/disks) are persistent on eligible paid instances; no free persistence assumed |
| Railway | Worker with no generated public domain ([private network](https://docs.railway.com/networking/private-networking)) | Qualify an attached volume; platform configuration is outside this review |
| Fly.io | Machine without HTTP service or published ports ([configuration](https://docs.fly.io/reference/configuration)) | [Volume](https://fly.io/volumes/) is tied to a machine location and is not replicated by attachment |
| Koyeb | Worker, not a public web service ([services](https://www.koyeb.com/docs/reference/services)) | Check [volume](https://www.koyeb.com/docs/reference/volumes) plan, geography and restore behavior |
| DigitalOcean | [App Platform worker](https://docs.digitalocean.com/products/app-platform/reference/app-spec/) or separately authorized VPS | Qualify a durable store before any restore claim |
| PrimeClaws | Dedicated native service identity, no H24 claim | Account-specific service identity, capacity and persistence need rechecking |

No provider was contacted to provision anything. Review compute, attached
storage, network, registry, snapshots and leftover resources separately
before requesting specific cost approval. Stopping compute does not
prove the bill stopped. Verify zero public exposure from outside the
environment only during a separately authorized staging test, with no
secrets in logs. Silence from a connectivity test does not prove a firewall
rule is enforced. Never start multiple writers on SQLite; a PostgreSQL
plan does not by itself qualify a handoff or a financial writer.

Future proof: bind each target to reviewed commit and wheelhouse SHA,
verify package provenance, inspect start/stop, take a quiesced checkpoint,
restore to a fresh isolated state, compare deterministic receipts, verify
no exposure or excess spend, and record teardown plus storage inventory.
No operational failover, real provider credentials, LIVE or final HRM
certification is permitted by these review profiles.
