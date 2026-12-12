# R14: Wallet scope and compound offline evidence

Base: R13, `847278ab9c536588cd122abc9ea17bd4e1fd706b`. Dependencies R01 and R06.
Sources: [Wallet Setup](../../docs_acquired/Wallet_Setup.md) (managed vs external
signing and dedicated agent wallets), [Wallet Link](../../docs_acquired/Wallet_Link.md)
and [Wallet Positions](../../docs_acquired/Wallet_Positions.md). A local accounting
roster is not proof of an account's entitlements, wallet ownership or fund segregation.
The archived wallet-address position endpoint describes Polymarket, not SIM positions.

The offline review classifies wallet/venue combinations against a trusted local
profile. The configured default remains Pro target, managed shared accounting,
SIM. Dedicated agent wallets require Elite according to the archive. A locally
configured Elite profile still does not enable dedicated or external signing,
real venues, API reads, execution or on-chain changes. A private wallet SIM
request is denied by project policy rather than declared unavailable upstream.

Only the managed SIM fixture lane can produce compound approval review evidence.
A complete unique receipt set is bound to the exact canonical calls, local
tenant, ledger, agent, request and expiry. The result exposes only a local
digest, count and expiry with explicit non-executable and provider-unverified
status. This is not a signature, a durable authorization or provider proof.
The gateway and provider transports are unchanged; no key, signer, import,
broadcast, fee, deposit or real access. Provider-backed wallet positions/P&L
and other applicable integrations remain uncertified.

Four regression tests cover 18 plan/venue/wallet cases, canonical receipts and
redaction, denied scope before review, expiry and incomplete/mismatched evidence.
`python -m unittest discover -s tests -p 'residual_r14_scope_test.py' -v`.
