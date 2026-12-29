"""Private STDIO management of the H24 PAPER program, with revocable permissions.

It only edits local PAPER ledgers and reads them: no network, credential, order
or listener, and it never evaluates a strategy. The program works without it.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sqlite3
import stat
import time

from mcp import types
from mcp.server.stdio import stdio_server

from .mcp import sdk_compat
from .multiprovider.polymarket_market_stream import now_ms
from .strategy_config import identifier
from .strategy_paper import _CRITICAL, _NOTICES, SETTINGS, EngineError, fields_known
from .strategy_paper_service import ServiceError, _busy, _parse, halt_all, load_config, open_accounts, operate, overview, read_status

_TEXT = {"type": "string", "minLength": 1, "maxLength": 128}
_NUMBER = {"type": "string", "pattern": r"^[0-9]{1,18}(\.[0-9]{1,18})?$", "description": "Exact decimal as text"}
_CLOCK = {"type": "string", "pattern": r"^(([01][0-9]|2[0-3]):[0-5][0-9]|24:00)$"}
_COUNT = {"type": "integer", "minimum": 1, "maximum": 100}
_SETTINGS = {"recipe": {"type": "object", "description": "R1 rules; their market is the local market name. Fields: bid_micros, ask_micros,"
                        " and the others that sm_paper_fields lists with their unit. Units are not checked: ask_micros is a million times ask_probability. A comparison takes a field and a value, or two expressions, as in"
                        " {\"op\": \"GT\", \"left\": {\"op\": \"SUB\", \"terms\": [{\"field\": \"ask_micros\"}, {\"field\": \"bid_micros\"}]}, \"right\": {\"value\": \"20000\"}}"},
             "budget": _NUMBER, "max_quantity": _NUMBER, "max_positions": {"type": "integer", "minimum": 1, "maximum": 10000},
             "stop_loss": _NUMBER, "take_profit": _NUMBER, "trailing_stop": _NUMBER,
             "stop_loss_amount": _NUMBER | {"description": "Sell everything once it would return this much less than it cost, fees included. With stop_loss, the first reached"},
             "take_profit_amount": _NUMBER | {"description": "Sell everything once it would return this much more than it cost, fees included. With take_profit, the first reached"},
             "break_even_from": _NUMBER | {"description": "Once the position has gained this share of its cost (0.1 is 10 per cent), sell everything if it returns no more than its cost"},
             "trailing_profit": _NUMBER | {"description": "As trailing_stop, but only after a gain of trailing_profit_from: both or neither"},
             "trailing_profit_from": _NUMBER | {"description": "Gain, as a share of the cost, from which trailing_profit works; too small a one for that distance is refused"},
             "partial_exits": {"type": "array", "minItems": 1, "maxItems": 5, "description":
                               "Sell a part, once per position, at each of these gains, rising and below take_profit: 'share' is of the shares held then, rounded down to whole ones",
                               "items": {"type": "object", "additionalProperties": False, "required": ["gain", "share"], "properties": {"gain": _NUMBER, "share": _NUMBER}}},
             "max_price": _NUMBER | {"description": "Most a share may cost, 0-1 (lowest decimal odds 1/price); without it a purchase takes any price"},
             "min_price": _NUMBER | {"description": "No purchase while the best price is below this, 0-1 (highest decimal odds 1/price)"},
             "stake": _NUMBER | {"description": "Most one entry may cost, fees included; the rule's quantity stays the most it buys"},
             "stake_share": _NUMBER | {"description": "As stake, but a share 0-1 of the budget (in a group, of market_budget) less this strategy's own losses. Not together with stake"},
             "max_daily_loss": _NUMBER | {"description": "No new entry once the net loss realized since midnight UTC reaches this, for the strategy with its hedge or the whole group"},
             "daily_target": _NUMBER | {"description": "No new entry once the net profit realized since midnight UTC reaches this; counted as max_daily_loss, so a later loss can lower it again"},
             "max_losses": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "No new entry after this many positions closed at a loss in a row,"
                            " until an operator starts the strategy again, or the whole group"},
             "max_wins": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "No new entry after this many positions closed at a gain in a row; as max_losses"},
             "max_weekly_loss": _NUMBER | {"description": "As max_daily_loss, since Monday midnight UTC"},
             "max_monthly_loss": _NUMBER | {"description": "As max_daily_loss, since the first of the month, midnight UTC"},
             "max_drawdown": _NUMBER | {"description": "No new entry once the realized net result, with hedges, has fallen by this from its best since the last start, until an operator starts again"},
             "max_entries_minute": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "Most purchases of the rules in 60 seconds, for the strategy or the whole group"},
             "max_entries_day": {"type": "integer", "minimum": 1, "maximum": 100000, "description": "The same since midnight UTC"},
             "max_hold_minutes": {"type": "integer", "minimum": 1, "maximum": 525600, "description": "Sell everything once the position has been open this long"},
             "cooldown_minutes": {"type": "integer", "minimum": 1, "maximum": 525600, "description": "No new entry of the rule for this long after a sale closed the position"},
             "max_fee": _NUMBER | {"description": "Most fees of one purchase, as a share of what its shares cost without them (0.02 is 2 per cent); above it nothing is bought"},
             "max_slippage": _NUMBER | {"description": "Most the price may rise between the decision and the purchase, as a share of the best price then (0.02 is 2 per cent)"},
             "entry_hours": {"type": "object", "additionalProperties": False, "required": ["from", "to", "zone"], "description":
                             "Buy only between these local times, also past midnight; days are 1 Monday to 7 Sunday, of the day the window opens",
                             "properties": {"from": _CLOCK | {"description": "Not 24:00, and not the same as to"}, "to": _CLOCK, "zone": _TEXT | {"description": "IANA name, such as Europe/Rome"},
                                            "days": {"type": "array", "minItems": 1, "maxItems": 7, "uniqueItems": True,
                                                     "items": {"type": "integer", "minimum": 1, "maximum": 7}}}}}
_SETTINGS |= {
    "entry_dates": {"type": "array", "minItems": 1, "maxItems": 20, "description": "Buy only in these periods, in order and apart; the last one may have no end."
                    " A gap is a planned pause. Sales and protections go on",
                    "items": {"type": "object", "additionalProperties": False, "required": ["from"], "properties": {
                        "from": _TEXT | {"description": "Included, with its offset: 2027-01-15T18:00:00+01:00"}, "until": _TEXT | {"description": "Not included"}}}},
    "phase": {"type": "string", "enum": ["PRE_MATCH", "LIVE"], "description": "Buy only before, or only from, the published start; no purchase while it is unknown."
              " LIVE is not a proof that the game is being played"},
    "max_cycles": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "Most positions opened and sold again on one market since the last start"},
    "delay_ms": {"type": "integer", "minimum": 1, "maximum": 600000, "description": "Least time between a decision of a rule and its order, as with a slow provider."
                 " It must be shorter than expires_after_s. Protections are not delayed"},
    "attempts": {"type": "integer", "minimum": 1, "maximum": 100, "description": "On how many books an order is tried while the book gives nothing, before it expires; without it, one"},
    "retry_ms": {"type": "integer", "minimum": 1, "maximum": 600000, "description": "Least time between two attempts; only with attempts"},
    "fill_all": {"type": "boolean", "enum": [True], "description": "Buy the whole quantity or nothing; without it, what the book gives"},
    "whole_shares": {"type": "boolean", "enum": [True], "description": "The rules buy and sell whole shares only, also where the book offers a part of one"},
    "min_stake": _NUMBER | {"description": "A purchase that would cost less than this, fees included, is not made"},
    "reinvest": _NUMBER | {"description": "Share 0-1 of the net profit realized by the strategy, or by the group, that is added to its budget; without it profits stay aside"},
    "stake_progression": {"type": "object", "additionalProperties": False, "required": ["after", "factor", "max_steps"], "description":
                          "Multiply 'stake' by the factor for every position closed in a row at a loss, or at a gain, up to max_steps times; the opposite result goes back to 'stake'."
                          " A factor above 1 needs max_stake: tell the user that raising after losses can use up the budget quickly",
                          "properties": {"after": {"type": "string", "enum": ["LOSS", "WIN"]}, "factor": _NUMBER,
                                         "max_steps": {"type": "integer", "minimum": 1, "maximum": 20}, "max_stake": _NUMBER}},
    "stake_formula": {"type": "object", "description": "The cost of an entry as an expression on the fields, as in a comparison of the recipe; 'stake' is its ceiling"}}
_OPTIONAL = tuple(SETTINGS)
_GROUP = {"group": _TEXT, **_SETTINGS, "market_budget": _NUMBER, "max_markets": _COUNT,
          "league_budget": _NUMBER | {"description": "As market_budget, for all the markets of one competition of the search; a market whose competition is not known is not bought"},
          "recipe": {"type": "object", "description": "R1 rules without a market: every market of the group fills it in"}}
_NAME = {"strategy": _TEXT}
_CHOICE = {"strategy": _TEXT, "group": _TEXT | {"description": "With all its markets and hedges; not together with strategy"},
           "from_ms": {"type": "integer", "minimum": 1, "description": "UTC milliseconds, included"},
           "to_ms": {"type": "integer", "minimum": 1, "description": "UTC milliseconds, not included"}}
_ACCOUNT = {"max_open_cost": _NUMBER | {"description": "Most the open positions of all strategies may cost together, fees included"},
            "min_cash": _NUMBER | {"description": "Simulated cash that no purchase may touch"},
            **{name: _NUMBER | {"description": f"No new entry once all strategies together have realized this net loss since {since}, UTC"}
               for name, since in (("max_daily_loss", "midnight"), ("max_weekly_loss", "Monday midnight"), ("max_monthly_loss", "the first of the month"))},
            "max_open_positions": {"type": "integer", "minimum": 1, "maximum": 10000, "description": "Most strategies that hold shares at the same time, hedges not counted"},
            "max_entries_minute": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "Most purchases of all rules in 60 seconds"},
            "max_entries_day": {"type": "integer", "minimum": 1, "maximum": 100000, "description": "The same since midnight UTC"},
            "refuse_opposite": {"type": "boolean", "enum": [True], "description": "No entry of a rule while another strategy holds the other outcome of the same market; hedges are not concerned"}}
_KINDS = {"type": "array", "minItems": 1, "maxItems": 60, "items": {"type": "string", "enum": list(_NOTICES)}}
_NAMES = {"type": "array", "maxItems": 100, "items": _TEXT}
_SHARES = {"type": "object", "minProperties": 2, "maxProperties": 20, "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 1000},
           "description": "Shares of each registered market in one set"}
_ORDER = {"type": "array", "minItems": 1, "items": _TEXT, "description": "Every rule id once, in the new order"}
_WHEN = ["side", "from_h", "within_h", "start"]
_FILTERS = {
    "series": {"type": "array", "minItems": 1, "maxItems": 20, "items": _TEXT,
               "description": "Kalshi, required: series, often a league and a market type. SX Bet, required: league numbers of sm_paper_leagues"},
    "tags": {"type": "array", "minItems": 1, "maxItems": 20, "items": _TEXT,
             "description": "Polymarket, required: tag IDs of leagues, primaryTagId of its public /sports list"},
    "types": {"type": "array", "minItems": 1, "maxItems": 50, "items": _TEXT,
              "description": "Kalshi: published milestone types, such as football_game. Polymarket, required: sports market types, such as moneyline. SX Bet: numbers, such as 1 (1X2), 2 (over/under), 3 (handicap)"},
    "outcomes": {"type": "array", "minItems": 1, "maxItems": 50, "items": {"type": "string", "minLength": 1, "maxLength": 200},
                 "description": "Exact published text of the YES outcome; for a market between two names, the name to take. SX Bet: of the outcome to buy, with its line"},
    "exclude": {"type": "array", "minItems": 1, "maxItems": 200, "items": _TEXT,
                "description": "Never add these. Kalshi: event or market tickers. Polymarket: conditions, lower case. SX Bet: event ids or market hashes. What was already added stays"},
    "exclude_outcomes": {"type": "array", "minItems": 1, "maxItems": 50, "items": {"type": "string", "minLength": 1, "maxLength": 200},
                         "description": "Never add a market whose published name, or either of its two names, is one of these texts; capitals and spaces do not count. Kalshi: only that market, not the others of its event. SX Bet: the outcome to buy"},
    "min_volume_24h": {"type": "integer", "minimum": 1, "maximum": 10**12,
                       "description": "Kalshi only: markets with at least this many contracts traded in the last 24 hours, as published when they are found. One without the figure is left out"},
    "side": {"enum": ["yes", "no"], "description": "SX Bet: yes buys outcome one, no outcome two"},
    "from_h": {"type": "integer", "minimum": 0}, "within_h": {"type": "integer", "minimum": 1, "maximum": 1440},
    "start": {"type": "boolean", "description": "false: added stopped, an operator starts them"}}
# action: (permission, description, fields, optional fields)
ACTIONS = {
    "status": ("read", "Whether the PAPER program is alive, and the state of every feed.", {}, ()),
    "report": ("read", "Every strategy: settings, simulated holdings, profit and loss, last book seen and its outcome.", {}, ()),
    "scenarios": ("read", "What is held now and the net result, over its cost, if each outcome wins: of the account, or of one strategy or group."
                  " 'wins': null means none of those listed. Only the markets of a dutch are looked at together. Results already realized are not included.",
                  {"strategy": _TEXT, "group": _TEXT}, ("strategy", "group")),
    "results": ("read", "Realized results of the account, or of one strategy or one group: net, fees, return on capital, yield on what closed positions cost, win rate,"
                " profit factor, largest fall, series, durations, slippage of the entries, and the curve by day (UTC). A null cannot be told; it is not a zero."
                " Open positions are not in it: see report.",
                {**_CHOICE, "by": {"type": "string", "enum": ["strategy", "group", "market", "league", "day", "month"], "description": "Repeat the figures for each of these"}},
                (*_CHOICE, "by")),
    "positions": ("read", "Closed positions one by one, oldest first, with cost, result and what closed them; csv=true gives the same page as CSV text. Ask again with after=next until it is null.",
                  {**_CHOICE, "after": {"type": "integer", "minimum": 0}, "limit": _COUNT, "csv": {"type": "boolean"}}, (*_CHOICE, "after", "limit", "csv")),
    "digest": ("read", "What happened while this client was away: trades, profit and loss, feed failures, crashes; and now: a halt, open incidents,"
               " and in 'unprotected' the shares whose protections cannot act, with the reason."
               " Tell the user, then confirm with digest_seen.", {}, ()),
    "digest_seen": ("read", "Confirm a digest already shown to the user: the next one starts after its 'through'. Give back its 'history' too: ENGINE_HISTORY means that"
                    " the ledger was put back from a copy meanwhile, so ask for the digest again.",
                    {"through": {"type": "integer", "minimum": 0}, "history": _TEXT}, ()),
    "events": ("read", "Recorded facts in order. notices=true keeps only what an operator should know. To go on from a number, give also the history of"
               " digest or notifications: ENGINE_HISTORY means that the ledger was put back from a copy and the numbers start again.",
               {"after": {"type": "integer", "minimum": 0}, "limit": _COUNT, "notices": {"type": "boolean"}, "history": _TEXT}, ("after", "limit", "notices", "history")),
    "notifications": ("read", "The history of the notices, oldest first, each with its level: CRITICAL asks for somebody now. Ask again with after=cursor and"
                      " the history of the last answer: nothing is lost or repeated, also after a restart. reset=true: the ledger was put back from a copy and these start again from"
                      " its beginning. A notice is identified by account, history and seq together.",
                      {"after": {"type": "integer", "minimum": 0}, "history": _TEXT, "limit": _COUNT, "level": {"type": "string", "enum": ["CRITICAL", "ORDINARY"]},
                       "kinds": _KINDS, "strategy": _TEXT, "from_ms": {"type": "integer", "minimum": 1}, "to_ms": {"type": "integer", "minimum": 1},
                       "chosen": {"type": "boolean", "description": "Leave out the kinds that the operator turned off"}},
                      ("after", "history", "limit", "level", "kinds", "strategy", "from_ms", "to_ms", "chosen")),
    "accounts": ("read", "The accounts this client may read, with provider and its permissions on each.", {}, ()),
    "fields": ("read", "What a rule can read, each with unit, meaning, source and how old it may be. Only what is listed exists: nothing else can be promised.", {}, ()),
    "overview": ("read", "Every account this client may read, side by side: cash, budgets, what is open. A budget is of one account alone:"
                 " what is listed in same_name has a budget in each, so tell the user the sum.", {}, ()),
    "export_settings": ("read", "The settings of strategies and groups with their hedges, as a document for import_settings; without names, all of them. No results, holdings, account limits or shared budgets.",
                        {"strategies": _NAMES, "groups": _NAMES}, ("strategies", "groups")),
    "import_settings": ("strategies", "Create in this account what such a document describes: all of it, STOPPED, or nothing. Show the user the account and the budgets first, with only_check."
                        " From another provider every market must be named in 'markets' {its name there: a market registered here}, and searches are not carried over.",
                        {"document": {"type": "object"}, "names": {"type": "object", "description": "{name in the document: name here}"},
                         "markets": {"type": "object"}, "only_check": {"type": "boolean", "description": "Say what would happen, and create nothing"}},
                        ("names", "markets", "only_check")),
    "settings_history": ("read", "The settings of a strategy or a group now, and the changes made to them, the last first. To go back, give the 'before' of a change to edit, then switch off again the rules in 'rules_off_before': edit turns every rule on, and to switch one off the client needs the 'run' permission too.",
                         {"strategy": _TEXT, "group": _TEXT, "limit": _COUNT}, ("strategy", "group", "limit")),
    "tapes": ("read", "The recorded prices an operator made available for backtest.", {}, ()),
    "backtest": ("read", "Try strategies and groups of this account, as they are set now, on recorded prices: the same program, in an empty account thrown away at the end."
                 " Nothing of the account changes. It says what would have happened on that tape, never what will happen: say it to the user, with the source of the tape,"
                 " what was left out and what had no prices. At most 3000 rows at a time: choose a period.",
                 {"tape": _TEXT, "strategies": _NAMES, "groups": _NAMES, "markets": {"type": "object", "description": "{market here: market of the tape}, when they differ"},
                  "group_markets": {"type": "object", "description": "{group: [markets of the tape]}, in the place of its search"},
                  "stress": {"type": "object", "additionalProperties": False, "description": "Make it harder: the least time between two prices, a share of the sizes, a worse price, no offers every so many prices, periods without prices",
                             "properties": {"gap_ms": {"type": "integer", "minimum": 0, "maximum": 86400000}, "depth_share": _TEXT, "worse_price": _TEXT,
                                            "empty_every": {"type": "integer", "minimum": 0, "maximum": 1000000}, "outages": {"type": "array", "items": {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 2, "maxItems": 2}}}},
                  "from_ms": {"type": "integer", "minimum": 1}, "to_ms": {"type": "integer", "minimum": 1},
                  "by": {"type": "string", "enum": ["strategy", "group", "market", "league", "day", "month"]}},
                 ("strategies", "groups", "markets", "group_markets", "stress", "from_ms", "to_ms", "by")),
    "choose_notices": ("run", "Which ordinary notices the program does not deliver, and how often it writes a SUMMARY; it replaces the choice before."
                       " Critical ones cannot be turned off, and everything stays in notifications.",
                       {"mute": _KINDS | {"minItems": 0, "items": {"type": "string", "enum": [kind for kind in _NOTICES if kind not in _CRITICAL]}}, "summary": {"type": "string", "enum": ["DAILY", "WEEKLY"], "description": "By UTC days, or weeks from Monday"}},
                       ("mute", "summary")),
    "incidents": ("read", "Feed failures, open ones first, with their class.", {"limit": _COUNT}, ("limit",)),
    "markets": ("read", "Local market names and the provider outcomes they are bound to.", {}, ()),
    "add_market": ("strategies", "Bind a local market name to one provider outcome, for ever.",
                   {"market": _TEXT, "token": _TEXT, "reference": {"type": "object", "description": "Polymarket: condition and protocol_version. Kalshi: ticker. SX Bet: market, its hash"}}, ()),
    "create": ("strategies", "Create a stopped PAPER strategy.", {**_NAME, "token": _TEXT, **_SETTINGS},
               _OPTIONAL),
    "edit": ("strategies", "Replace every setting of a stopped strategy.", {**_NAME, **_SETTINGS},
             _OPTIONAL),
    "duplicate": ("strategies", "Create a stopped strategy with the settings of another one, on its market or on another registered one.",
                  {**_NAME, "source": _TEXT, "market": _TEXT}, ("market",)),
    "duplicate_group": ("strategies", "Create a stopped group with the settings of another one, without its markets.",
                        {"group": _TEXT, "source": _TEXT}, ()),
    "create_hedge": ("strategies", "Create a stopped strategy that buys the opposite outcome after its parent's loss, or after its gain: one of the two."
                     " With ratio 1 the result no longer depends on the outcome.",
                     {**_NAME, "parent": _TEXT, "token": _TEXT, "loss": _NUMBER, "gain": _NUMBER, "ratio": _NUMBER, "budget": _NUMBER,
                      "max_price": _SETTINGS["max_price"]}, ("loss", "gain", "max_price")),
    "create_dutch": ("strategies", "Create a stopped group that buys several registered markets together, once: as many whole sets of 'shares' as 'stake' allows,"
                     " when one set costs at most 'max_total', fees included. Equal shares give the same result whichever of them wins. Legs fill one by one:"
                     " a set not complete in 'complete_within_s' is kept or sold, as 'if_incomplete' says. The program does not know whether the markets"
                     " cover every result: if none of them wins, the whole cost is lost. Then start_group.",
                     {"group": _TEXT, "shares": _SHARES, "stake": _NUMBER, "max_total": _NUMBER,
                      "complete_within_s": {"type": "integer", "minimum": 10, "maximum": 86400}, "if_incomplete": {"type": "string", "enum": ["KEEP", "SELL"]}}, ()),
    "rebalance_dutch": ("run", "New shares for the sets already bought: what is too much is sold, what is missing is bought, within the same time and at most at 'max_total' a set. 0 sells that leg. Refused at once"
                        " when the account could not buy all of it, a market with shares has ended, a leg is not running, or has a cashout waiting. If prices rise or an incident stays open it can still end incomplete.",
                        {"group": _TEXT, "shares": _SHARES, "max_total": _NUMBER}, ()),
    "close_dutch": ("run", "Sell every leg of a dutch, each on its next book. 'stopped' names those that cannot be sold because they are stopped.", {"group": _TEXT}, ()),
    "create_group": ("strategies", "Create a stopped configuration for several markets that share one budget.", _GROUP, (*_OPTIONAL, "league_budget")),
    "edit_group": ("strategies", "Replace every setting of a stopped group and of its markets.", _GROUP, (*_OPTIONAL, "league_budget")),
    "add_group_market": ("strategies", "Add a registered market to a group, stopped.", {"group": _TEXT, "market": _TEXT}, ()),
    "remove_group": ("strategies", "Remove a stopped group whose markets hold nothing.", {"group": _TEXT}, ()),
    "start_group": ("run", "Start every market of a group: simulated fills only.", {"group": _TEXT}, ()),
    "suspend_group": ("run", "No new entry in the group. Protections and hedges keep working, except on the markets the answer names as unprotected: stopped, or with a hedge that is not running. An open incident or a halt also stops them: see report and status.", {"group": _TEXT}, ()),
    "stop_group": ("run", "Stop every market of a group, protections included. Nothing is sold.", {"group": _TEXT}, ()),
    "leagues": ("read", "The sports each provider publishes or, for one sport, its competitions with name and code; SX Bet needs a read key for its prices, or a search answers SX_KEY_MISSING."
                " Show them and let the user choose: never choose for the user.", {"sport": _TEXT}, ("sport",)),
    "apply_group": ("strategies", "Apply the user's own group to the competitions the user named, also for future matches: a new STOPPED group with the same settings."
                    " Names or codes from sm_paper_leagues. If one is unknown or shared, nothing is created and the answer lists the candidates: ask the user."
                    " It does nothing until the user asks to start it. The source is the group of that name in this account: another account may have a different one, or none."
                    " Show the user the account, the names in 'leagues', the age of the list and the settings of the answer: its budget is of this account alone, not shared with the others.",
                    {"group": _TEXT, "source": _TEXT, "sport": _TEXT, "leagues": {"type": "array", "minItems": 1, "maxItems": 100, "items": _TEXT},
                     "selection": {"type": "object", "additionalProperties": False, "required": _WHEN,
                                   "properties": {name: row for name, row in _FILTERS.items() if name not in ("series", "tags")}}}, ()),
    # Not "strategies": in a running group it can start markets that no one started one by one.
    "select_markets": ("run", "Let a running group add future markets by the provider's own filters; null ends the search.",
                       {"group": _TEXT, "selection": {"type": ["object", "null"], "additionalProperties": False, "required": _WHEN, "properties": _FILTERS}}, ()),
    "remove": ("strategies", "Remove a stopped strategy that holds nothing.", _NAME, ()),
    "start": ("run", "Start a strategy: simulated fills only.", _NAME, ()),
    "suspend": ("run", "No new entry; every protective exit keeps working, those that sell a part too.", _NAME, ()),
    "stop": ("run", "Stop a strategy, protections included. Nothing is sold.", _NAME, ()),
    "switch_rule": ("run", "Switch one rule of a strategy off or on again, also while it runs; what it had decided is withdrawn. The other rules are not touched.",
                    {**_NAME, "rule": _TEXT, "on": {"type": "boolean"}}, ()),
    "switch_group_rule": ("run", "The same for every market of a group, and for those added later.",
                          {"group": _TEXT, "rule": _TEXT, "on": {"type": "boolean"}}, ()),
    "order_rules": ("run", "Change the order of the rules of a strategy, also while it runs: the first one that can act wins. Their memory and what was"
                    " already decided stay.", {**_NAME, "rules": _ORDER}, ()),
    "order_group_rules": ("run", "The same for every market of a group, and for those added later.", {"group": _TEXT, "rules": _ORDER}, ()),
    "cashout": ("run", "Simulated exit on the next good book, for part or all of what is held.",
                {**_NAME, "request": _TEXT, "expires_after_s": {"type": "integer", "minimum": 1, "maximum": 86400}, "quantity": _NUMBER},
                ("quantity",)),
    # Not "strategies": it can loosen the limits of what already runs.
    "limit_account": ("run", "Replace the limits of this whole account, over those of every strategy; one left out is removed, so read them first in 'limits' of the report."
                      " They stop new purchases, never a sale: max_open_cost and min_cash also those of hedges, the others only the entries of the rules.",
                      _ACCOUNT, tuple(_ACCOUNT)),
    "share_budget": ("run", "One more budget, over their own, that these strategies and groups spend together, with their hedges; the same name replaces it, also while they run."
                     " At least two in all. A purchase beyond it is refused; nothing is sold. What removed ones lost stays in it, until unshare_budget.",
                     {"pool": _TEXT, "budget": _NUMBER, "strategies": _NAMES, "groups": _NAMES}, ("strategies", "groups")),
    "unshare_budget": ("run", "Remove a shared budget; their own ones stay.", {"pool": _TEXT}, ()),
    "halt_all": ("halt", "Kill switch of every account this client may halt, in one call. 'failed' could not be reached, and 'all' is false when any account"
                 " of the program is not halted by it: tell the user. Each account is released alone.", {}, ()),
    "halt": ("halt", "Kill switch of the account: no fill at all until it is released.", {}, ()),
    "release": ("release", "Release the kill switch.", {}, ()),
}
PERMISSIONS = {row[0] for row in ACTIONS.values()}
_INSTRUCTIONS = ("PAPER only: everything is simulated. At the start of a conversation call sm_paper_digest once for each account, "
                 "tell the user what happened since the last time, first of all anything unprotected, halted or not running, "
                 "then call sm_paper_digest_seen with its 'through' and 'history'.")
_PREFIX = "sm_paper_"


def permissions(path, client, *, now_s):
    """{account: permissions} from the owner's private file, read again at every call: removing a line revokes it."""
    # The file that is checked is the one that is read, and a link is refused (O_NOFOLLOW).
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise ServiceError("GRANTS_NOT_PRIVATE")
        value, granted = _parse(stream), {}
    if type(value) is not dict or set(value) != {"version", "grants"} or value["version"] != 1 or type(value["grants"]) is not list:
        raise ServiceError("INVALID_GRANTS")
    for row in value["grants"]:
        if (type(row) is not dict or set(row) != {"client", "account", "permissions", "expires_s"} or type(row["expires_s"]) is not int
                or type(row["client"]) is not str or type(row["account"]) is not str or type(row["permissions"]) is not list
                or any(type(name) is not str or name not in PERMISSIONS for name in row["permissions"])):
            raise ServiceError("INVALID_GRANTS")
        if row["client"] == client and now_s < row["expires_s"]:
            granted.setdefault(row["account"], set()).update(row["permissions"])
    return granted


_EVERY = ("halt_all", "accounts", "fields", "overview")  # of every account that the client may use, so they name none


def tool(action):
    permission, description, fields, optional = ACTIONS[action]
    fields = fields if action in _EVERY else {"account": _TEXT, **fields}
    return types.Tool(name=_PREFIX + action, description="PAPER, simulated. " + description, inputSchema={
        "type": "object", "properties": fields, "required": [name for name in fields if name not in optional],
        "additionalProperties": False}, annotations=types.ToolAnnotations(
            readOnlyHint=permission == "read" and action != "digest_seen", destructiveHint=action in ("remove", "remove_group", "cashout", "halt", "halt_all"),
            idempotentHint=permission == "read", openWorldHint=False))


def management_server(config, grants, client, *, clock=time.time):
    """Every call is checked against the grants as they are at that moment."""
    client = identifier(client)
    server = sdk_compat.new_server("simmer-master-paper-strategies", instructions=_INSTRUCTIONS)

    def _error(code):
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])

    def allowed():
        return permissions(grants, client, now_s=clock())

    def perform(name, args):
        action = name.removeprefix(_PREFIX)
        if action in ("accounts", "fields", "overview"):
            held = {account: names for account, names in allowed().items() if "read" in names}
            if args or not held:
                raise ServiceError("PAPER_DENIED")
            if action == "fields":
                return fields_known()
            if action == "overview":
                return overview(load_config(config), only=set(held))
            return [{"account": row["account"], "provider": row["provider"], "permissions": sorted(held[row["account"]])}
                    for row in load_config(config)["accounts"] if row["account"] in held]
        if action == "halt_all":
            mine = {account for account, held in allowed().items() if "halt" in held}
            if args or not mine:
                raise ServiceError("PAPER_DENIED")
            return halt_all(load_config(config), now=now_ms(), only=mine, client=client)
        fields = {"account": None, **ACTIONS[action][2]}
        account = args.get("account")
        if type(account) is not str or not set(args) <= set(fields) or ACTIONS[action][0] not in allowed().get(account, ()):
            raise ServiceError("PAPER_DENIED")
        current = load_config(config)
        if account not in [row["account"] for row in current["accounts"]]:
            raise ServiceError("PAPER_DENIED")
        if action == "status":
            if len(args) != 1:
                raise ServiceError("INVALID_REQUEST")
            status = read_status(current["root"], now=now_ms())
            # Other accounts are none of this client's business.
            everything = {row["account"] for row in current["accounts"]} <= {name for name, scopes in allowed().items() if "read" in scopes}
            return status | ({} if everything or "total_open_cost" not in status else {"total_open_cost": None}) | {"feeds": [row for row in status.get("feeds", []) if row["account"] == account],
                             "selections": [row for row in status.get("selections", []) if row["account"] == account],
                             "without_feed": status.get("without_feed", {}).get(account, []),
                             "unprotected": status.get("unprotected", {}).get(account, [])}
        provider, _, engine = open_accounts(current, account)[account]
        if ACTIONS[action][0] != "read":  # who asked, written before it is done
            engine.note("CLIENT_REQUEST", now_ms=now_ms(), client=client, action=action)
        request = {"action": action, **{key: value for key, value in args.items() if key != "account"}}
        return operate(engine, provider, request, now=now_ms(), client=client)

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        try:
            held = set().union(*allowed().values())
        except (OSError, ValueError):
            return []
        return [tool(action) for action, row in ACTIONS.items() if row[0] in held]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, args):
        try:
            return {"mode": "PAPER", "result": await asyncio.to_thread(perform, name, args)}
        except (EngineError, ServiceError) as exc:  # fixed codes, never a caller's value
            return _error(str(exc))
        except sqlite3.Error as exc:
            return _error("LEDGER_BUSY" if _busy(exc) else "LEDGER_UNAVAILABLE")
        except (OSError, ValueError, KeyError, TypeError):
            return _error("INVALID_REQUEST")
    delegate = sdk_compat.call_tool_delegate(server)

    async def dispatch(ctx, params):
        # The stock SDK logs unknown tool names: untrusted names do not reach it.
        if params.name not in {_PREFIX + action for action in ACTIONS}:
            return _error("PAPER_DENIED")
        return await delegate(ctx, params)

    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


async def _serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", required=True, help="the configuration of the PAPER program")
    cli.add_argument("--grants", required=True, help="private JSON file with the revocable permissions")
    cli.add_argument("--client", required=True, help="name of this client in the grants file")
    args = cli.parse_args(argv)
    try:
        load_config(args.config)
        permissions(args.grants, args.client, now_s=time.time())
        server = management_server(args.config, args.grants, args.client)
    except (OSError, ValueError, KeyError, TypeError):
        cli.error("A valid configuration, private grants file and client name are required.")
    asyncio.run(_serve(server))


if __name__ == "__main__":
    main()
