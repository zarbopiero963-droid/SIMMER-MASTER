#!/usr/bin/env python3
"""
Simmer Market Inventory Scanner - Phase 5a
Comprehensive scan of all accessible markets with focus on football/soccer markets.
Saves results to CSV and JSON with checkpoints and deduplication.
"""

import os
import json
import csv
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Set, Any

# Setup environment
# SIMMER_API_KEY sourced from ~/.simmer/secrets.env (600 perms) or environment variable
# To run with live credentials: export SIMMER_API_KEY before execution
os.environ['SIMMER_MCP_ALLOW_LIVE'] = 'false'

from simmer_sdk import SimmerClient
from simmer_sdk.client import Market

# Configuration
OUTPUT_DIR = Path('/home/primeclaws_com/simmer-audit/phase-5a')
CHECKPOINT_FILE = OUTPUT_DIR / 'checkpoint.json'
ALL_MARKETS_FILE = OUTPUT_DIR / 'all_markets.json'
FOOTBALL_MARKETS_FILE = OUTPUT_DIR / 'football_markets.json'
CSV_FILE = OUTPUT_DIR / 'market_inventory.csv'
SUMMARY_FILE = OUTPUT_DIR / 'summary.txt'

# Ensure output directory exists
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Search queries for football/soccer markets
FOOTBALL_QUERIES = [
    # General football/soccer
    'football', 'soccer', 'calcio', 'futbol',
    
    # Match outcomes
    'correct score', 'exact score', 'score', 'result',
    'over under', 'over/under', 'over', 'under',
    'btts', 'both teams', 'both teams to score',
    'handicap', 'spread', 'asian handicap',
    'corner', 'corners',
    'card', 'cards', 'yellow', 'red',
    
    # Specific leagues/competitions
    'premier league', 'la liga', 'bundesliga', 'serie a', 'ligue 1',
    'champions league', 'europa league', 'conference league',
    'world cup', 'euro', 'copa america', 'nations league',
    'mls', 'liga mx', 'eredivisie', 'primeira liga',
    'uefa', 'fifa',
    
    # Teams (common search terms)
    'manchester', 'liverpool', 'arsenal', 'chelsea', 'tottenham',
    'real madrid', 'barcelona', 'atletico', 'sevilla',
    'bayern', 'dortmund', 'leipzig', 'leverkusen',
    'juventus', 'milan', 'inter', 'napoli', 'roma', 'lazio',
    'psg', 'lyon', 'marseille', 'monaco',
]

# Market type classifiers
MARKET_TYPE_PATTERNS = {
    'correct_score': [
        'correct score', 'exact score', '1-0', '2-0', '2-1', '1-1', '0-0',
        '0-1', '0-2', '1-2', '2-2', '3-0', '3-1', '3-2', '3-3',
    ],
    'over_under': [
        'over 0.5', 'over 1.5', 'over 2.5', 'over 3.5', 'over 4.5',
        'under 0.5', 'under 1.5', 'under 2.5', 'under 3.5', 'under 4.5',
        'over/under', 'total goals', 'goals over', 'goals under',
    ],
    'btts': [
        'btts', 'both teams to score', 'both teams score', 'both score',
    ],
    'handicap': [
        'handicap', 'spread', 'asian handicap', '-0.5', '-1.5', '-2.5',
        '+0.5', '+1.5', '+2.5',
    ],
    'corners': [
        'corner', 'corners',
    ],
    'cards': [
        'card', 'yellow card', 'red card', 'booking',
    ],
    'moneyline': [
        'moneyline', '1x2', 'match winner', 'winner', 'draw', 'home win', 'away win',
    ],
    'player_props': [
        'top scorer', 'goalscorer', 'score', 'assist', 'player to score',
        'first goalscorer', 'last goalscorer', 'anytime goalscorer',
        'hat-trick', 'hat trick',
    ],
    'team_props': [
        'team to score', 'team goals', 'clean sheet', 'win to nil',
        'score in both halves', 'both halves',
    ],
    'special': [
        'penalty', 'penalties', 'var', 'offside', 'throw-in', 'throw in',
        'substitution', 'injury time', 'half time', 'full time',
    ],
}


def classify_market_type(question: str) -> List[str]:
    """Classify market type based on question text."""
    q = question.lower()
    types = []
    for mtype, patterns in MARKET_TYPE_PATTERNS.items():
        if any(p in q for p in patterns):
            types.append(mtype)
    if not types:
        types.append('other')
    return types


def is_football_market(question: str) -> bool:
    """Check if market is football/soccer related."""
    q = question.lower()
    football_terms = [
        'football', 'soccer', 'calcio', 'futbol', 'premier league', 'la liga',
        'bundesliga', 'serie a', 'ligue 1', 'champions league', 'europa league',
        'conference league', 'world cup', 'euro', 'copa america', 'nations league',
        'mls', 'liga mx', 'eredivisie', 'primeira liga', 'uefa', 'fifa',
        'manchester', 'liverpool', 'arsenal', 'chelsea', 'tottenham',
        'real madrid', 'barcelona', 'atletico', 'sevilla',
        'bayern', 'dortmund', 'leipzig', 'leverkusen',
        'juventus', 'milan', 'inter', 'napoli', 'roma', 'lazio',
        'psg', 'lyon', 'marseille', 'monaco',
        'goal', 'score', 'match', 'fixture', 'league', 'cup', 'tournament',
        'team', 'club', 'vs ', ' v ', ' versus ', 'vs.',
        'handicap', 'over', 'under', 'btts', 'both teams', 'corner', 'card',
    ]
    return any(term in q for term in football_terms)


def is_live_market(market: Market) -> bool:
    """Check if market is live."""
    # Check various indicators
    if hasattr(market, 'is_live_now') and market.is_live_now:
        return True
    if hasattr(market, 'status') and market.status == 'live':
        return True
    # Check if resolves soon (could indicate live)
    if hasattr(market, 'resolves_at') and market.resolves_at:
        # If resolves within 48 hours, might be live
        pass
    return False


def market_to_dict(market: Market) -> Dict[str, Any]:
    """Convert Market object to dictionary."""
    types = classify_market_type(market.question)
    return {
        'id': str(market.id),
        'question': market.question,
        'current_probability': market.current_probability,
        'status': market.status,
        'import_source': market.import_source,
        'resolves_at': str(market.resolves_at) if market.resolves_at else None,
        'resolution_criteria': market.resolution_criteria,
        'is_live_now': market.is_live_now,
        'is_orderbook_open': market.is_orderbook_open,
        'sim_tradeable': market.sim_tradeable,
        'tags': market.tags if hasattr(market, 'tags') else [],
        'market_types': types,
        'is_football': is_football_market(market.question),
        'is_live': is_live_market(market),
    }


def load_checkpoint() -> Dict:
    """Load checkpoint if exists."""
    if CHECKPOINT_FILE.exists():
        with open(CHECKPOINT_FILE, 'r') as f:
            return json.load(f)
    return {
        'completed_queries': [],
        'total_markets': 0,
        'unique_market_ids': [],
        'last_update': None,
    }


def save_checkpoint(checkpoint: Dict):
    """Save checkpoint."""
    checkpoint['last_update'] = datetime.utcnow().isoformat()
    with open(CHECKPOINT_FILE, 'w') as f:
        json.dump(checkpoint, f, indent=2)


def save_results(all_markets: List[Dict], football_markets: List[Dict]):
    """Save results to JSON and CSV."""
    # Save all markets JSON
    with open(ALL_MARKETS_FILE, 'w') as f:
        json.dump(all_markets, f, indent=2)
    
    # Save football markets JSON
    with open(FOOTBALL_MARKETS_FILE, 'w') as f:
        json.dump(football_markets, f, indent=2)
    
    # Save CSV
    if all_markets:
        fieldnames = list(all_markets[0].keys())
        with open(CSV_FILE, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(all_markets)


def main():
    print("=" * 60)
    print("SIMMER MARKET INVENTORY SCANNER - PHASE 5a")
    print("=" * 60)
    
    client = SimmerClient.from_env()
    
    # Load checkpoint
    checkpoint = load_checkpoint()
    completed_queries = set(checkpoint.get('completed_queries', []))
    unique_market_ids = set(checkpoint.get('unique_market_ids', []))
    
    all_markets = []
    football_markets = []
    
    # First: Get full catalog with limit=500
    print("\n[1/2] Fetching full catalog (limit=500)...")
    try:
        markets = client.get_markets(limit=500, status='active', venue='sim', sort='volume')
        print(f"    Retrieved {len(markets)} markets")
        
        for m in markets:
            m_dict = market_to_dict(m)
            all_markets.append(m_dict)
            unique_market_ids.add(m.id)
            
            if m_dict['is_football']:
                football_markets.append(m_dict)
                
        print(f"    Football markets found: {len(football_markets)}")
        
    except Exception as e:
        print(f"    ERROR: {e}")
    
    # Second: Search with football-specific queries
    print("\n[2/2] Searching with football queries...")
    
    for query in FOOTBALL_QUERIES:
        if query in completed_queries:
            print(f"    Skipping '{query}' (already completed)")
            continue
        
        print(f"    Query: '{query}'...", end=' ', flush=True)
        try:
            markets = client.get_markets(
                limit=500,
                status='active',
                venue='sim',
                q=query,
                tradeable_only=False  # Include all markets even if not tradeable
            )
            print(f"{len(markets)} results")
            
            for m in markets:
                if m.id not in unique_market_ids:
                    m_dict = market_to_dict(m)
                    all_markets.append(m_dict)
                    unique_market_ids.add(m.id)
                    
                    if m_dict['is_football']:
                        football_markets.append(m_dict)
            
        except Exception as e:
            print(f"    ERROR: {e}")
        
        completed_queries.add(query)
        
        # Update checkpoint after each query
        checkpoint['completed_queries'] = list(completed_queries)
        checkpoint['unique_market_ids'] = list(unique_market_ids)
        checkpoint['total_markets'] = len(all_markets)
        save_checkpoint(checkpoint)
    
    # Final save
    save_results(all_markets, football_markets)
    
    # Generate summary
    print("\n" + "=" * 60)
    print("SCAN COMPLETE - SUMMARY")
    print("=" * 60)
    
    # Count by type
    type_counts = {}
    live_counts = {'pre_match': 0, 'live': 0}
    country_counts = {}
    
    for m in all_markets:
        for mt in m['market_types']:
            type_counts[mt] = type_counts.get(mt, 0) + 1
        if m['is_live']:
            live_counts['live'] += 1
        else:
            live_counts['pre_match'] += 1
    
    for m in football_markets:
        # Try to extract country/league from question
        pass
    
    print(f"Total unique markets: {len(all_markets)}")
    print(f"Football markets: {len(football_markets)}")
    print(f"Pre-match: {live_counts['pre_match']}")
    print(f"Live: {live_counts['live']}")
    print(f"\nMarket types:")
    for mt, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"  {mt}: {count}")
    
    # Save summary
    summary = {
        'timestamp': datetime.utcnow().isoformat(),
        'total_unique_markets': len(all_markets),
        'football_markets': len(football_markets),
        'pre_match': live_counts['pre_match'],
        'live': live_counts['live'],
        'market_types': type_counts,
    }
    with open(SUMMARY_FILE, 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nResults saved to:")
    print(f"  {ALL_MARKETS_FILE}")
    print(f"  {FOOTBALL_MARKETS_FILE}")
    print(f"  {CSV_FILE}")
    print(f"  {SUMMARY_FILE}")
    print(f"  {CHECKPOINT_FILE}")


if __name__ == '__main__':
    main()