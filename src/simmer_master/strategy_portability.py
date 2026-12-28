"""Private P1 cross-profile draft preparation; never transports execution authority.

Only existing R1 replay configuration is accepted. A copied draft intentionally
omits the native market and simulated quantities (and all original wizard notes);
provider/environment compatibility remains unverified until separately resolved.
"""
import hashlib
import json
import re

from .draft_access import DraftAccessGuard
from .strategy_drafts import DraftError, DraftStore, _encode, _id, _revision

_PROFILES = frozenset({
    ('sx_bet', 'TORONTO'), ('sx_bet', 'LIVE'),
    ('kalshi', 'DEMO'), ('kalshi', 'LIVE'),
    ('polymarket', 'PAPER'), ('polymarket', 'LIVE'),
})
# Removed provider: its drafts can still be copied out, never into.
_RETIRED = frozenset({('simmer', 'SIM'), ('simmer', 'LIVE')})
_PENDING = (
    'target_market_and_outcome', 'target_capabilities', 'target_simulated_quantities',
    'target_fees', 'target_liquidity_and_book', 'target_order_limits_and_precision',
    'target_account_wallet_and_auth', 'target_risk_and_protections',
)
_DIFFERENCES = (
    'native_market_and_outcome_ids', 'available_rules_and_actions', 'fees',
    'quote_liquidity_and_book', 'minimum_maximum_and_precision',
    'account_wallet_and_authentication', 'risk_and_protections',
)


def _assert_binding(source, target):
    if (type(source) is not DraftStore or type(target) is not DraftStore
            or not source.read_only or target.read_only
            or source._path != target._path):
        raise DraftError('Explicit shared local database and source/target scopes required')
    a, b = source.scope, target.scope
    if (a['subject'] != b['subject']
            or (a['provider'], a['environment']) not in _PROFILES | _RETIRED
            or (b['provider'], b['environment']) not in _PROFILES
            or (a['provider'], a['environment']) == (b['provider'], b['environment'])):
        raise DraftError('Distinct supported profiles belonging to one owner required')
    sg, tg = source.access_guard, target.access_guard
    if (type(sg) is not DraftAccessGuard or type(tg) is not DraftAccessGuard
            or sg.write_permission is not None or tg.write_permission != 'edit'
            or sg.client != tg.client):
        raise DraftError('Separate local source read and target edit grants required')


class DraftPortability:
    """Operator-bound cross-profile copy; clients cannot select arbitrary scopes."""

    def __init__(self, source, target):
        _assert_binding(source, target)
        self._source, self._target = source, target

    def permits(self, *, write=False):
        with self._target._tx() as db:
            self._source.access_guard.check(db, self._source._scope, write=False)
            if write:
                self._target.access_guard.check(db, self._target._scope, write=True)

    @property
    def target_scope(self):
        return self._target.scope

    def _plan(self, db, source_id, revision, target_id):
        # Both scoped guards are checked in the same DB transaction as target
        # absence and the exact immutable source snapshot.
        self._source.access_guard.check(db, self._source._scope, write=False)
        row = self._source._head(db, source_id)
        if row is None or row[0] != revision or row[2] != 'DRAFT':
            raise DraftError('Source draft no longer matches the requested revision')
        if self._target._head(db, target_id) is not None:
            raise DraftError('Target draft already exists')
        try:original = json.loads(row[1])
        except (ValueError,TypeError) as exc:raise DraftError('Source draft integrity is uncertain') from exc
        if _encode(original) != row[1]:
            raise DraftError('Source draft integrity is uncertain')
        from .strategy_management_stdio import _m1_validator
        summary = _m1_validator(original)
        recipe = summary['configuration']
        branches = []
        for i, branch in enumerate(recipe['branches'], 1):
            # Conditions use validated R1 decimal fields only. Do not copy
            # arbitrary branch IDs, the source market, quantity, or wizard text.
            result = {'id': f'branch-{i}', 'condition': branch['condition'],
                      'action': branch['action'], 'expires_after_s': branch['expires_after_s']}
            if 'else' in branch:
                result['else'] = {k: branch['else'][k] for k in ('action', 'expires_after_s')}
            branches.append(result)
        proposal = {
            'schema_version': 1, 'configuration_kind': 'R1_REPLAY_V1',
            'name': 'Copia da validare',
            'spec': {'version': 1, 'branches': branches},
            'wizard': {'step': 'PORTABILITY_REVALIDATION', 'selections': {},
                       'decisions': [], 'pending': list(_PENDING)},
        }
        report = {
            'version': 1, 'source': self._source.scope, 'target': self._target.scope,
            'source_id': source_id, 'source_revision': revision,
            'source_payload_sha256': hashlib.sha256(row[1].encode('ascii')).hexdigest(),
            'target_id': target_id,
            'target_expected_revision': 0, 'target_state': 'DRAFT',
            'compatibility': 'NOT_VERIFIED', 'executable': False,
            'differences': [{'field': k, 'status': 'TARGET_VERIFICATION_REQUIRED'}
                            for k in _DIFFERENCES],
            'source_market': recipe['market'], 'target_market': None,
            'not_transferred': ['source_market', 'source_branch_ids', 'source_quantities',
                                'source_wizard_notes', 'credentials', 'authorization_grants',
                                'positions', 'orders', 'balances', 'active_budgets',
                                'certifications', 'review_receipts'],
            'proposed_payload': proposal,
        }
        # The report wraps the already validated source projection plus fixed
        # metadata; only the persisted draft must fit B1's draft limits.
        _encode(proposal)
        canonical_report = json.dumps(report, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
        digest = hashlib.sha256(canonical_report.encode('ascii')).hexdigest()
        return report | {'preview_sha256': digest}

    def preview(self, source_id, *, source_revision, target_id):
        source_id, target_id = _id(source_id), _id(target_id)
        revision = _revision(source_revision)
        if revision == 0:
            raise DraftError('Source revision required')
        with self._target._tx() as db:
            # The target read grant is applied by the store.
            return self._plan(db, source_id, revision, target_id)

    def copy(self, source_id, *, source_revision, target_id, request, preview_sha256):
        source_id, target_id, request = _id(source_id), _id(target_id), _id(request)
        revision = _revision(source_revision)
        if revision == 0 or type(preview_sha256) is not str or re.fullmatch(r'[0-9a-f]{64}',preview_sha256) is None:
            raise DraftError('Exact preview digest and revision required')
        operation_fields = ['P1_COPY', self._source._scope, source_id, revision, target_id, preview_sha256]
        target = self._target
        with target._tx(write=True) as db:
            self._source.access_guard.check(db, self._source._scope, write=False)
            prior = db.execute("""SELECT r.draft,r.revision,r.operation,v.payload,v.state
                FROM b1_draft_requests r JOIN b1_draft_revisions v
                ON (r.scope,r.draft,r.revision)=(v.scope,v.draft,v.revision)
                WHERE r.scope=? AND r.request=?""", (target._scope, request)).fetchone()
            if prior is not None:
                try:
                    recorded = json.loads(prior[2])
                    stored_payload = json.loads(prior[3])
                except (ValueError,TypeError) as exc:
                    raise DraftError('Request payload conflict') from exc
                if (prior[:2] != (target_id, 1) or prior[4] != 'DRAFT'
                        or recorded != operation_fields + [hashlib.sha256(prior[3].encode('ascii')).hexdigest()]
                        or _encode(stored_payload) != prior[3]):
                    raise DraftError('Request payload conflict')
                return target._result(prior[0], prior[1], prior[3], prior[4])
            plan = self._plan(db, source_id, revision, target_id)
            if plan['preview_sha256'] != preview_sha256:
                raise DraftError('Preview mismatch; review the current exact proposal')
            encoded = _encode(plan['proposed_payload'])
            operation = json.dumps(operation_fields + [hashlib.sha256(encoded.encode('ascii')).hexdigest()], separators=(',', ':'))
            db.execute("""INSERT INTO b1_draft_revisions(scope,draft,revision,payload,state,recorded_at)
                VALUES(?,?,1,?,'DRAFT',strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
                (target._scope, target_id, encoded))
            db.execute('INSERT INTO b1_draft_requests(scope,request,draft,revision,operation) VALUES(?,?,?,1,?)',
                       (target._scope, request, target_id, operation))
            target._record_local_event(db, target_id, 1, 'DRAFT_CREATED')
            return target._result(target_id, 1, encoded)
