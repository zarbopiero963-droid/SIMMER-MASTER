# R16: attribution of combo legs and venue parity

Base R15 `7f336f17ff8caea7eaac3355ab84b6076d712272`. Dependencies R03/R08/R14.

The existing minimized public RFQ catalog remains opt-in. The local review
requires exact condition, token and side for each unique leg. Individual listed
probabilities are inputs, not an RFQ or a measured combined price. The
independent-legs product is a local hypothesis; correlation is not estimated.
Explicit synthetic bps and fixed virtual-micro fees are required; unknown costs
do not become zero. P&L is shown both if all selected outcomes win and otherwise.
No authentic tariff, provider combo quote, fill or atomicity is inferred.

See the pinned [PR24 provider trace](../pr24/provider_trace.csv), archived
[Trading Venues](../../docs_acquired/Trading_Venues.md) and
[Kalshi Quote](../../docs_acquired/Kalshi_Quote.md).
The matrix distinguishes catalog GET, local combo model, unverified native RFQ and
unauthorized submit. Hyperliquid catalog-only and existing Kalshi fixture
protections are unchanged. No credential, real spend, RFQ submit, provider
call, deployment, or authentic certification. F05/F08/F09 stay open.
