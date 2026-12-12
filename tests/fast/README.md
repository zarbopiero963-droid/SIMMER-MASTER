# FAST software

Run `python -m unittest discover -s tests/fast -v` from the repository root
with the project installed (or `PYTHONPATH=src`). At PR26 the command discovers
40 cases. It validates policy, input contracts and local behavior. These are not
authenticated Simmer requests. A zero-test run is not evidence.
