"""Public SX V3 projection for P2 only; never echo untyped provider objects.

Fields checked against the pinned SX official schemas and response examples.
Untyped team/market metadata are deliberately excluded pending a public schema.
"""
from decimal import Decimal
import re


# Published display names: SX Bet does publish some with a tab. Only ordinary
# breaks are accepted, only here, and the value is retained exactly as published.
NAMES=frozenset("label leagueLabel sportLabel outcomeLabel outcomeOneName outcomeTwoName outcomeVoidName "
                "teamOneName teamTwoName participantOneName participantTwoName group1 group2".split())
_BREAKS=str.maketrans("\t\n\r","   ")


def without_breaks(value):
    """The text to validate for a display name; never the text to return."""
    return value.translate(_BREAKS) if type(value) is str else value


def _fields(text="", ints="", numbers="", flags="", **nested):
    return {**{k:"name" if k in NAMES else "text" for k in text.split()},**{k:"int" for k in ints.split()},
            **{k:"number" for k in numbers.split()},**{k:"bool" for k in flags.split()},**nested}


_LEAGUE=_fields("label","leagueId sportId",flags="active",eventsByType=("map","int"))
_FIXTURE=_fields("participantOneName participantTwoName externalEventId startDate leagueLabel eventId sportXeventId sportXEventId",
                 numbers="status leagueId sportId",participants=["name"])
_SCORE=_fields("currentPeriod extra periodTime sportXeventId sportXEventId createdAt updatedAt",
               ints="leagueId sportId teamOneScore teamTwoScore",
               periods=[_fields("label teamOneScore teamTwoScore",flags="isFinished")])
_MARKET=_fields("status marketHash outcomeOneName outcomeTwoName outcomeVoidName teamOneName teamTwoName sportXeventId sportXEventId sportLabel leagueLabel group1 group2 chainVersion __type",
                ints="type outcome",numbers="gameTime sportId leagueId reportedDate teamOneScore teamTwoScore",
                flags="liveEnabled mainLine isQuarterLineMarket hasVolume",line="nullable_number")
_MARKET["legs"]=[_MARKET]
_SEARCH=_fields("gameTime teamOneName teamTwoName providerEventId provider eventId chainVersion",type=["int"],
                league=_fields("label","leagueId sportId"))
_SEARCH_REQUIRED=frozenset("gameTime teamOneName teamTwoName providerEventId type eventId chainVersion league".split())
_TRADE=_fields("tradeId marketHash userAddress username totalStake totalReturn weightedAverageOdds betTime gameTime outcomeLabel teamOneName teamTwoName leagueLabel eventId",
               ints="type sportId",flags="isBettingOutcomeOne isParlay")
_META=_fields("transferToProxyExecutorAddress",ints="chainId oddsLadderStepSize",
              domain=_fields("name version verifyingContract",ints="chainId"),
              activeAsset=_fields("symbol baseToken escrowAddress",ints="decimals"),
              limits=_fields("orderSizeMinimum orderSizeMinimumBaseUnits minRestingOrderSize minRestingOrderSizeBaseUnits",
                             ints="maxCreateOrders maxCancelOrders"),
              bettingDelay=_fields(ints="liveMsDefault pregameMsDefault",sportIdToMs=("numeric_map","number"),
                                  leagueIdToMs=("numeric_map","number")))
_STATUS=("map",_fields("externalEventId",ints="status"))
_SCHEMAS={
    "getSports":[_fields("label","sportId")],
    "getLeagues":[_LEAGUE],"getActiveLeagues":[_LEAGUE],
    "getActiveFixtures":[_FIXTURE],"getFixtureStatus":_STATUS,
    "searchEvents":[_SEARCH],"getLiveScores":[_SCORE],
    "getActiveMarkets":{"markets":[_MARKET],"nextKey":"nullable_text"},
    "findMarkets":[_MARKET],"getPopularMarkets":[_MARKET],
    "getMetadataObv3":_META,
    "getPublicTradesV3":{"trades":[_TRADE],"nextKey":"nullable_text"}
}
_KEY=re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_NUMERIC_KEY=re.compile(r"[0-9]{1,20}")


def _project(value,schema,depth=0):
    if depth>20:
        raise ValueError("SX_PUBLIC_RESPONSE_DEPTH")
    if type(schema) is dict:
        if type(value) is not dict:
            raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
        return {key:_project(value[key],kind,depth+1) for key,kind in schema.items() if key in value}
    if type(schema) is list:
        if type(value) is not list:
            raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
        return [_project(row,schema[0],depth+1) for row in value]
    if type(schema) is tuple:
        if type(value) is not dict:
            raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
        pat=_NUMERIC_KEY if schema[0]=="numeric_map" else _KEY
        if any(type(key) is not str or not pat.fullmatch(key) for key in value):
            raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
        return {key:_project(v,schema[1],depth+1) for key,v in value.items()}
    if value is None and schema in {"nullable_number","nullable_text"}:
        return None
    if schema in {"text","nullable_text","name"}:
        checked=without_breaks(value) if schema=="name" else value
        if type(value) is str and len(value)<=65536 and not any(ord(c)<32 or ord(c)==127 for c in checked):
            return value
    elif schema=="int":
        if type(value) is int:
            return value
    elif schema in {"number","nullable_number"}:
        if type(value) is int or (type(value) is Decimal and value.is_finite()):
            return value
    elif schema=="bool" and type(value) is bool:
        return value
    raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")


def project_public(operation,data):
    if operation=="searchEvents":
        if type(data) is not list:
            raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
        for row in data:
            if (type(row) is not dict or not _SEARCH_REQUIRED<=row.keys()
                    or type(row["league"]) is not dict
                    or not {"label","leagueId","sportId"}<=row["league"].keys()):
                raise ValueError("SX_PUBLIC_RESPONSE_SHAPE")
    return _project(data,_SCHEMAS[operation])
