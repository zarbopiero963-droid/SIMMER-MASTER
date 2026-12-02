#!/usr/bin/env python3
"""
Phase 5A BIS: Inventory Reconciliation
Reads saved JSON files and produces structured analysis.
"""

import json
from pathlib import Path
from collections import Counter, defaultdict
import re

OUTPUT_DIR = Path('/home/primeclaws_com/simmer-audit/phase-5a')
PHASE5B_DIR = Path('/home/primeclaws_com/simmer-audit/phase-5b')

# Load data
with open(OUTPUT_DIR / 'all_markets.json') as f:
    all_markets = json.load(f)

with open(OUTPUT_DIR / 'football_markets.json') as f:
    football_markets = json.load(f)

# ============ PHASE 5A BIS: RECONCILIATION ============

print("=" * 70)
print("PHASE 5A BIS: INVENTORY RECONCILIATION")
print("=" * 70)

# 1. Classify markets by category
def classify_category(question):
    q = question.lower()
    # American football
    if any(t in q for t in ['pro football championship', 'college football playoff', 'nfl', 'ncaa', 'american football']):
        return 'american_football'
    # Esports
    if any(t in q for t in ['dota 2', 'counter-strike', 'cs:', 'league of legends', 'lol:', 'valorant', 'overwatch', 'esports', 'gaming', 'map winner', 'game winner', 'map 1', 'map 2', 'game 1', 'game 2', 'dota']):
        return 'esports'
    # Basketball
    if any(t in q for t in ['nba', 'nuggets', 'celtics', 'lakers', 'pelicans', 'hornets', 'mavericks', 'grizzlies', 'pistons', 'pacers', 'hawks', 'knicks', 'bucks', 'nets', 'thunder', '76ers']):
        return 'basketball'
    # Tennis
    if any(t in q for t in ['w50', 'w35', 'tennis', 'atp', 'wta', 'djokovic', ' nadal', 'alcaraz']):
        return 'tennis'
    # Soccer (actual association football)
    soccer_teams = ['chelsea', 'manchester city', 'barcelona', 'liverpool', 'real madrid', 'bayern', 'dortmund', 'juventus', 'milan', 'inter', 'napoli', 'roma', 'lazio', 'psg', 'lyon', 'marseille', 'monaco', 'atletico', 'sevilla', 'arsenal', 'tottenham', 'leipzig', 'leverkusen', 'premier league', 'la liga', 'bundesliga', 'serie a', 'ligue 1', 'champions league', 'europa league', 'conference league', 'uefa', 'world cup', 'euro', 'copa america', 'nations league', 'eredivisie', 'primeira liga', 'liga mx', 'mls', 'saudi arabia', 'south korea', 'iran', 'philippines', 'hull city', 'nottingham forest', 'lech poznan', 'angers', 'san salvador']
    if any(t in q for t in soccer_teams):
        return 'soccer'
    # Weather/temperature
    if any(t in q for t in ['temperature', '°c', 'weather']):
        return 'weather'
    # Politics
    if any(t in q for t in ['president', 'nomination', 'election', 'government', 'parliament', 'pm ', 'prime minister', 'clinton', 'trump', 'poland', 'romania', 'israel', 'iran']):
        return 'politics'
    # Crypto/tech
    if any(t in q for t in ['bitcoin', 'btc', 'ethereum', 'eth', 'crypto', 'ai ', 'openai', 'chatgpt']):
        return 'crypto_tech'
    # Entertainment
    if any(t in q for t in ['oscar', 'grammy', 'album', 'movie', 'film', 'eurovision']):
        return 'entertainment'
    # Other
    return 'other'

# Categorize all markets
categories = Counter()
for m in all_markets:
    cat = classify_category(m['question'])
    categories[cat] += 1

print("\n📊 CATEGORIA MERCATI (580 totali):")
for cat, count in categories.most_common():
    print(f"  {cat}: {count}")

# 2. Extract soccer markets properly
soccer_markets = [m for m in all_markets if classify_category(m['question']) == 'soccer']
print(f"\n⚽ MERCATI CALCIO REALI: {len(soccer_markets)}")

# 3. Extract countries, leagues, etc. from soccer markets
def extract_soccer_info(question):
    q = question.lower()
    info = {
        'league': None,
        'country': None,
        'competition': None,
        'home_team': None,
        'away_team': None,
        'match_date': None,
    }
    # League detection
    leagues = {
        'premier league': 'Inghilterra',
        'la liga': 'Spagna',
        'bundesliga': 'Germania',
        'serie a': 'Italia',
        'ligue 1': 'Francia',
        'champions league': 'Europa',
        'europa league': 'Europa',
        'conference league': 'Europa',
        'eredivisie': 'Paesi Bassi',
        'primeira liga': 'Portogallo',
        'liga mx': 'Messico',
        'mls': 'USA',
    }
    for league, country in leagues.items():
        if league in q:
            info['league'] = league
            info['country'] = country
            break
    
    # Date extraction
    date_match = re.search(r'(\d{4}-\d{2}-\d{2})', question)
    if date_match:
        info['match_date'] = date_match.group(1)
    
    # VS extraction
    vs_match = re.search(r'([A-Za-z ]+?)\s+(?:vs\.?|v|versus)\s+([A-Za-z ]+)', question, re.IGNORECASE)
    if vs_match:
        info['home_team'] = vs_match.group(1).strip()
        info['away_team'] = vs_match.group(2).strip()
    
    return info

soccer_details = []
for m in soccer_markets:
    detail = extract_soccer_info(m['question'])
    detail['market_id'] = m['id']
    detail['question'] = m['question']
    detail['market_types'] = m['market_types']
    detail['current_probability'] = m['current_probability']
    detail['import_source'] = m['import_source']
    detail['sim_tradeable'] = m['sim_tradeable']
    soccer_details.append(detail)

# Save soccer details
with open(PHASE5B_DIR / 'soccer_markets_detailed.json', 'w') as f:
    json.dump(soccer_details, f, indent=2)

print(f"\n🏟️ DETTAGLIO CALCIO:")
print(f"  Mercati: {len(soccer_details)}")
leagues = Counter(d['league'] for d in soccer_details if d['league'])
countries = Counter(d['country'] for d in soccer_details if d['country'])
print(f"  Campionati: {len(leagues)}")
for league, count in leagues.most_common():
    print(f"    {league}: {count}")
print(f"  Nazioni: {len(countries)}")
for country, count in countries.most_common():
    print(f"    {country}: {count}")

# 4. Market types distribution in soccer
print(f"\n📈 TIPOLOGIE MERCATO (soccer):")
soccer_types = Counter()
for m in soccer_markets:
    for mt in m['market_types']:
        soccer_types[mt] += 1
for mt, count in soccer_types.most_common():
    print(f"  {mt}: {count}")

# 5. Identify the 5 correct score markets
print("\n" + "=" * 70)
print("PHASE 5B: CORRECT SCORE MARKETS ANALYSIS")
print("=" * 70)

correct_score_markets = [m for m in all_markets if 'correct_score' in m['market_types']]
print(f"\n🎯 MERCATI CORRECT SCORE: {len(correct_score_markets)}")

for m in correct_score_markets:
    print(f"\n  ID: {m['id']}")
    print(f"  Question: {m['question']}")
    print(f"  Probability: {m['current_probability']}")
    print(f"  Import Source: {m['import_source']}")
    print(f"  Sim Tradeable: {m['sim_tradeable']}")
    print(f"  Resolves At: {m['resolves_at']}")
    print(f"  Resolution Criteria: {m['resolution_criteria']}")

# Save correct score markets
with open(PHASE5B_DIR / 'correct_score_markets.json', 'w') as f:
    json.dump(correct_score_markets, f, indent=2)

print("\n" + "=" * 70)
print("RECONCILIATION COMPLETE")
print("=" * 70)
print(f"Total markets: {len(all_markets)}")
print(f"Football markets (in JSON): {len(football_markets)}")
print(f"Real soccer markets: {len(soccer_markets)}")
print(f"Correct Score markets: {len(correct_score_markets)}")

# Reconcile discrepancy
print("\n📌 DISCREPANZA 114 vs 202:")
print(f"  202 football markets in JSON includes:")
print(f"    - American football: {categories['american_football']}")
print(f"    - Esports: {categories['esports']}")
print(f"    - Basketball: {categories['basketball']}")
print(f"    - Tennis: {categories['tennis']}")
print(f"    - Soccer (real): {categories['soccer']}")
print(f"    - Other sports/events: rest")