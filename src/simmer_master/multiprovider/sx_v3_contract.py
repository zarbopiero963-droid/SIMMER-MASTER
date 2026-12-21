"""U18 allowlist pinned to SX_BET_OPENAPI_OPERATION_INDEX and FIELD reviews."""

# Path, scope, query contract (type, required, constraints), data type, required data arrays.
ROUTES = {
    'getSports': ('/sports', 'PUBLIC', {}, 'array', ()),
    'getLeagues': ('/leagues', 'PUBLIC', {'sportId': ('integer', False, {})}, 'array', ()),
    'getActiveLeagues': ('/leagues/active', 'PUBLIC', {'sportId': ('integer', False, {})}, 'array', ()),
    'getActiveFixtures': ('/fixture/active', 'PUBLIC', {'leagueId': ('integer', True, {})}, 'array', ()),
    'getFixtureStatus': ('/fixture/status', 'PUBLIC', {'sportXEventIds': ('array:string', True, {})}, 'object', ()),
    'searchEvents': ('/search', 'PUBLIC', {'query': ('string', True, {'minLength': 3, 'maxLength': 100})}, 'array', ()),
    'getLiveScores': ('/live-scores', 'PUBLIC', {'sportXEventIds': ('array:string', True, {})}, 'array', ()),
    'getActiveMarkets': ('/markets/active', 'PUBLIC', {'onlyMainLine': ('boolean', False, {}), 'eventId': ('string', False, {}), 'leagueId': ('integer', False, {}), 'sportIds': ('array:integer', False, {}), 'liveOnly': ('boolean', False, {}), 'betGroup': ('string', False, {}), 'type': ('array:integer', False, {}), 'paginationKey': ('string', False, {}), 'pageSize': ('integer', False, {}), 'gameTime': ('integer', False, {})}, 'object', ('markets',)),
    'findMarkets': ('/markets/find', 'PUBLIC', {'marketHashes': ('array:string', True, {})}, 'array', ()),
    'getPopularMarkets': ('/markets/popular', 'PUBLIC', {}, 'array', ()),
    'getMarketOrderbookSnapshotV3': ('/orderbook-v3/snapshot/market', 'MARKET_DATA_READ', {'marketHash': ('string', True, {}), 'showTakerPerspective': ('boolean', False, {})}, 'object', ('outcomeOne', 'outcomeTwo')),
    'getEventOrderbookSnapshotV3': ('/orderbook-v3/snapshot/event', 'MARKET_DATA_READ', {'eventId': ('string', True, {}), 'nextKey': ('string', False, {}), 'showTakerPerspective': ('boolean', False, {})}, 'object', ('markets',)),
    'getBestOddsV3': ('/orders-v3/odds/best', 'MARKET_DATA_READ', {'marketHashes': ('string', True, {}), 'showTakerPerspective': ('boolean', False, {})}, 'object', ('bestOdds',)),
    'getPublicOrdersV3': ('/orders-v3/public', 'MARKET_DATA_READ', {'marketHash': ('string', True, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getPublicUserOrdersV3': ('/orders-v3/public/user', 'MARKET_DATA_READ', {'userAddress': ('string', True, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getTradesV3': ('/trades-v3', 'ACCOUNT_READ', {'marketHash': ('string', False, {}), 'status': ('string', False, {'choices': ('MATCHED', 'LOCKED', 'SETTLED', 'FAILED')}), 'startDate': ('string', False, {'date': True}), 'endDate': ('string', False, {'date': True}), 'sortAsc': ('boolean', False, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getFillsV3': ('/fills-v3', 'ACCOUNT_READ', {'tradeId': ('string', False, {}), 'orderId': ('string', False, {}), 'status': ('string', False, {'choices': ('MATCHED', 'LOCKED', 'SETTLED', 'FAILED')}), 'startDate': ('string', False, {'date': True}), 'endDate': ('string', False, {'date': True}), 'sortAsc': ('boolean', False, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getPositionsV3': ('/positions-v3', 'ACCOUNT_READ', {'status': ('string', True, {}), 'eventId': ('string', False, {'minLength': 2, 'maxLength': 64}), 'marketHash': ('string', False, {}), 'sortBy': ('string', False, {'choices': ('gameTime', 'netMaxWin', 'maxLoss', 'pnl')}), 'sortAsc': ('boolean', False, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getPublicPositionsV3': ('/positions-v3/public', 'MARKET_DATA_READ', {'userAddress': ('string', True, {}), 'status': ('string', True, {}), 'eventId': ('string', False, {'minLength': 2, 'maxLength': 64}), 'sortBy': ('string', False, {'choices': ('gameTime', 'maxLoss')}), 'sortAsc': ('boolean', False, {}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getPublicTradesV3': ('/trades-v3/public', 'PUBLIC', {'marketHash': ('string', False, {}), 'eventId': ('string', False, {'minLength': 2, 'maxLength': 64}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getLedgerV3': ('/ledger-v3', 'ACCOUNT_READ', {'eventType': ('string', False, {'choices': ('DEPOSIT', 'WITHDRAWAL', 'SETTLEMENT', 'PAYOUT', 'FEE', 'REFUND', 'ADJUSTMENT')}), 'perPage': ('integer', False, {'minimum': 1, 'maximum': 100}), 'nextKey': ('string', False, {})}, 'object', ()),
    'getUserBalanceV3': ('/user/balance-v3', 'ACCOUNT_READ', {}, 'object', ()),
    'getUserFeesV3': ('/user/fees-v3', 'ACCOUNT_READ', {}, 'object', ()),
    'getMetadataObv3': ('/metadata/obv3', 'PUBLIC', {}, 'object', ()),
}
