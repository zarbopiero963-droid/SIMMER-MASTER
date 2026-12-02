#!/usr/bin/env python3
"""
FASE 5A BIS + 5B — Reconciliazione inventario e analisi Correct Score
Legge esclusivamente dai file salvati in ~/simmer-audit/phase-5a/
"""

import json
import csv
import re
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime

BASE = Path.home() / "simmer-audit" / "phase-5a"
OUT  = Path.home() / "simmer-audit" / "phase-5b"
OUT.mkdir(parents=True, exist_ok=True)

# ── Load saved data ──────────────────────────────────────────────
all_markets      = json.loads((BASE / "all_markets.json").read_text())
football_markets = json.loads((BASE / "football_markets.json").read_text())

print(f"Caricati: {len(all_markets)} mercati totali, {len(football_markets)} football")

# ── FASE 5A BIS: Riconciliazione ─────────────────────────────────

def classify_market(q: str) -> str:
    ql = q.lower()
    # American football
    if any(t in ql for t in ['pro football championship','college football playoff','nfl','ncaa','american football']):
        return 'american_football'
    # Esports
    if any(t in ql for t in ['dota 2','counter-strike','cs:','league of legends','lol:','valorant','overwatch','esports','gaming','map winner','game winner','map 1','map 2','game 1','game 2']):
        return 'esports'
    # Basketball
    if any(t in ql for t in ['nba','nuggets','celtics','lakers','pelicans','hornets','mavericks','grizzlies','pistons','pacers','hawks','knicks','bucks','nets','thunder','76ers','basketball']):
        return 'basketball'
    # Tennis
    if any(t in ql for t in ['w50','w35','tennis','atp','wta','djokovic','nadal','alcaraz','selva gardena','heraklion','boca raton','ponte cana','san salvador']):
        return 'tennis'
    # Soccer
    soccer_terms = ['premier league','la liga','bundesliga','serie a','ligue 1','champions league','europa league','conference league','uefa','fifa','world cup','euro','copa america','nations league','eredivisie','primeira liga','liga mx','mls',
                    'chelsea','manchester','liverpool','arsenal','tottenham','real madrid','barcelona','atletico','sevilla','bayern','dortmund','leipzig','leverkusen','juventus','milan','inter','napoli','roma','lazio','psg','lyon','marseille','monaco',
                    'goal','score','match','fixture','vs.','vs ',' v ','versus','handicap','over','under','btts','both teams','corner','card',
                    'hull city','nottingham forest','aston villa','everton','leeds','crystal palace','lech poznan','angers','karat','madridista']
    if any(t in ql for t in soccer_terms):
        return 'soccer'
    # Weather
    if any(t in ql for t in ['temperature','°c','weather']):
        return 'weather'
    # Politics
    if any(t in ql for t in ['president','nomination','election','government','parliament','prime minister','clinton','trump','poland','romania','israel','iran','putin','zelensky','ukraine','china','taiwan','war','sanction']):
        return 'politics'
    # Crypto/tech
    if any(t in ql for t in ['bitcoin','btc','ethereum','eth','crypto','openai','chatgpt','ai ','人工智能','neural','llm']):
        return 'crypto_tech'
    # Entertainment
    if any(t in ql for t in ['oscar','grammy','album','movie','film','eurovision','person of the year','time’s']):
        return 'entertainment'
    return 'other'

# Classify all markets
cat_counts = Counter()
for m in all_markets:
    cat = classify_market(m.get('question',''))
    cat_counts[cat] += 1

print("\n=== CLASSIFICAZIONE 580 MERCATI ===")
for cat, cnt in cat_counts.most_common():
    print(f"  {cat:20s}: {cnt}")

# Extract soccer details
def extract_soccer_fields(q: str) -> dict:
    ql = q.lower()
    info = {'league': None, 'country': None, 'home': None, 'away': None, 'date': None, 'time': None}
    leagues_map = {
        'premier league': ('Premier League', 'Inghilterra'),
        'la liga': ('La Liga', 'Spagna'),
        'bundesliga': ('Bundesliga', 'Germania'),
        'serie a': ('Serie A', 'Italia'),
        'ligue 1': ('Ligue 1', 'Francia'),
        'champions league': ('UEFA Champions League', 'Europa'),
        'europa league': ('UEFA Europa League', 'Europa'),
        'conference league': ('UEFA Conference League', 'Europa'),
        'eredivisie': ('Eredivisie', 'Paesi Bassi'),
        'primeira liga': ('Primeira Liga', 'Portogallo'),
    }
    for k, (league, country) in leagues_map.items():
        if k in ql:
            info['league'] = league
            info['country'] = country
            break
    # Date
    dm = re.search(r'(\d{4}-\d{2}-\d{2})', q)
    if dm:
        info['date'] = dm.group(1)
    # Time from resolution_criteria
    # VS pattern
    vm = re.search(r'([A-Z][A-Za-z ]+?)\s+(?:vs\.?|v|versus)\s+([A-Z][A-Za-z ]+)', q, re.IGNORECASE)
    if vm:
        info['home'] = vm.group(1).strip()
        info['away'] = vm.group(2).strip()
    return info

soccer_list = []
for m in all_markets:
    if classify_market(m.get('question','')) == 'soccer':
        d = extract_soccer_fields(m.get('question',''))
        d['id'] = m['id']
        d['question'] = m['question']
        d['market_types'] = m.get('market_types',[])
        d['probability'] = m.get('current_probability')
        d['source'] = m.get('import_source')
        d['resolves_at'] = m.get('resolves_at')
        soccer_list.append(d)

print(f"\n=== MERCATI CALCIO REALI: {len(soccer_list)} ===")
leagues = Counter(d['league'] for d in soccer_list if d['league'])
print("Campionati rilevati:")
for l, c in leagues.most_common():
    print(f"  {l}: {c}")

# Write reconciliation JSON
recon = {
    'total_markets': len(all_markets),
    'football_json_count': len(football_markets),
    'classified': dict(cat_counts),
    'soccer_real_count': len(soccer_list),
    'soccer_details': soccer_list,
}
(OUT / 'reconciliation_5a.json').write_text(json.dumps(recon, indent=2, ensure_ascii=False))

# ── FASE 5B: Correct Score Analysis ──────────────────────────────

# The 5 correct_score markets
cs_markets = [m for m in all_markets if 'correct_score' in m.get('market_types',[])]

# Filter to the 5 requested teams
requested = ['chelsea','manchester city','barcelona','liverpool','lazio']
cs_filtered = []
for m in cs_markets:
    ql = m['question'].lower()
    if any(t in ql for t in requested):
        cs_filtered.append(m)

print(f"\n=== CORRECT SCORE MARKETS (richiesti): {len(cs_filtered)} ===")

cs_details = []
for m in cs_filtered:
    q = m['question']
    crit = m.get('resolution_criteria','')
    detail = {
        'id': m['id'],
        'question': q,
        'market_types': m.get('market_types',[]),
        'probability_yes': m.get('current_probability'),
        'probability_no': round(1 - (m.get('current_probability') or 0), 4),
        'status': m.get('status'),
        'import_source': m.get('import_source'),
        'sim_tradeable': m.get('sim_tradeable'),
        'is_live_now': m.get('is_live_now'),
        'is_orderbook_open': m.get('is_orderbook_open'),
        'resolves_at': m.get('resolves_at'),
        'resolution_criteria': crit,
        'is_binary': True,   # These are all YES/NO binary markets
        'is_multi_outcome': False,
        'exact_scores_available': [],  # Will be populated below
        'liquidity': None,
        'spread': None,
    }
    # Parse resolution criteria for match info
    # Extract teams
    tm = re.search(r'game between\s+(.+?)\s+and\s+(.+?),', crit)
    if tm:
        detail['home_team'] = tm.group(1).strip()
        detail['away_team'] = tm.group(2).strip()
    # Extract league
    lm = re.search(r'In the upcoming\s+(.+?)\s+game', crit)
    if lm:
        detail['competition'] = lm.group(1).strip()
    # Extract date/time
    dtm = re.search(r'scheduled for\s+\w+,\s+(.+?)\s+at\s+(.+?)\s+\(as of', crit)
    if dtm:
        detail['match_date'] = dtm.group(1).strip()
        detail['match_time'] = dtm.group(2).strip()
    # Check for exact score mentions
    score_patterns = re.findall(r'\b(\d+)[–\-](\d+)\b', q + ' ' + crit)
    if score_patterns:
        detail['exact_scores_available'] = [f"{a}-{b}" for a,b in score_patterns]
    # Determine PRE-MATCH / LIVE
    detail['pre_match'] = not m.get('is_live_now', False)
    detail['live'] = bool(m.get('is_live_now', False))
    detail['sim_available'] = m.get('sim_tradeable', False)
    cs_details.append(detail)

# Write CS analysis
cs_report = {
    'total_correct_score_markets': len(cs_markets),
    'requested_teams': requested,
    'analyzed_markets': cs_details,
    'analysis': {
        'all_binary': all(d['is_binary'] for d in cs_details),
        'all_pre_match': all(d['pre_match'] for d in cs_details),
        'all_sim_available': all(d['sim_available'] for d in cs_details),
        'exact_scores_note': 'Questi mercati NON sono mercati Correct Score tradizionali (es. 1-0, 2-1). Sono mercati binari "squadra vince" (Moneyline). Non ci sono risultati esatti multipli disponibili come mercati separati.',
        'no_vs_lay_note': 'Acquistare NO su "squadra vince" equivale a fare Lay sulla squadra nel mercato tradizionale. Differenze: (1) Esposizione: NO su Simmer = rischio limitato alla posta; Lay tradizionale = responsabilità fino al importo di liability. (2) Settlement: Simmer NO paga 1.0 se la squadra non vince; Lay tradizionale paga la posta al banco se la squadra non vince. (3) Liquidità: Simmer mostra solo probabilità implicita, non spread/liquidità reale.',
    }
}
(OUT / 'correct_score_analysis_5b.json').write_text(json.dumps(cs_report, indent=2, ensure_ascii=False))

# Write CSV for soccer markets
csv_path = OUT / 'soccer_markets_5a.csv'
with open(csv_path, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['id','competition','league','country','home_team','away_team','date','question','market_types','probability_yes','source','sim_tradeable','resolves_at'])
    for d in soccer_list:
        w.writerow([d['id'], d.get('league',''), d.get('league',''), d.get('country',''),
                    d.get('home',''), d.get('away',''), d.get('date',''),
                    d['question'], ','.join(d.get('market_types',[])),
                    d.get('probability',''), d.get('source',''),
                    d.get('sim_tradeable',''), d.get('resolves_at','')])

print(f"\nFile salvati in ~/simmer-audit/phase-5b/:")
print(f"  reconciliation_5a.json")
print(f"  correct_score_analysis_5b.json")
print(f"  soccer_markets_5a.csv")
print("\nFASE 5A BIS + 5B COMPLETATA.")