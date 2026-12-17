"""Provider Certification suite for SIMMER-MASTER on Simmer ($SIM only).

Three separated modes (see docs/PROVIDER_CERTIFICATION.md):

* OFFLINE   - ``test_*.py`` in this package; no credentials, no network. The only
              mode GitHub CI runs.
* READ_ONLY - ``cert_read_only.py``; authenticated GETs only, run manually on
              Agent37 with the operator's key in the environment.
* SIM_WRITE - ``cert_sim_write.py``; virtual $SIM orders through the repository's
              own guarded write path, only with an owner-written authorization file.

LIVE is never attempted, not even to observe a refusal.
"""
