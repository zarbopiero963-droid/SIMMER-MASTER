================================================================================
# 🔍 INVESTIGAZIONE DUTCHING
================================================================================

## Risultati Test Eseguiti

### Limiti Rilevati
1. **Rate Limit (1/120s per mercato):** Primo acquisto su mercato fallito per rate limit
2. **Mercati diversi necessari:** Dutching richiede posizioni su mercati separati
3. **Cashout parziale funziona:** Vendite 25%/50% confermate operative
4. **Cashout 100%:** Richiede controllo shares preciso

### Analisi Dutching Step-by-Step

#### Setup
Market 1: 27375333 - Liz Cheney 2028 (già posizione da test precedenti)
Market 2: 18878cf2 - Counter-Strike (nuovo mercato)

#### Step 1: BUY YES on Market 1
- Result: ❌ FAILED (rate limit - market traded 120s prima)
- Lezione: Aspettare 120s tra trade sullo stesso mercato

#### Step 2: BUY NO on Market 2
- Result: ✅ SUCCESS, but no explicit "shares_sold"
- Position after: yes=~0, no=471.41
- Lezione: No trade visible per lato NO su questo mercato

#### Step 3: SELL 25% of Market 1
- Result: ✅ SUCCESS, proceeds=0.99976
- Lezione: Cashout 25% funzionante

#### Step 4: SELL 50% of Market 2
- Result: ❌ ERROR - "shares required for sell orders"
- Cause: Le azioni NO non hanno shares da vendere in questa configurazione

#### Step 5: SELL 100% of Market 1
- Result: ❌ FAILED - "Insufficient shares to sell"
- Cause: Dopo cashout 25% rimanevano 4.00 shares, ma ne servivano 5.00

### Implementazione Dutching Corretta

**Formula Base:**
```python
# Per distribuire uno stake totale su multiple outcomes
# Esempio: USD 10 total stake su 2 esiti
total_stake = 10.0
outcome_a_pct = 0.60  # 60% su outcome A
outcome_b_pct = 0.40  # 40% su outcome B

stake_a = total_stake * outcome_a_pct  # 6.0
stake_b = total_stake * outcome_b_pct  # 4.0
```

**Obiettivo Dutching:**
- Acquistare YES su outcome A per amount A
- Acquistare NO su outcome A (oppure YES su outcome B) per amount B
- Garantire ritorno uniforme indipendentemente dell'esito

### Standard Dutching Simmer

Per Dutching su Simmer con mercato a 2 esiti (YES/NO):

1. Acquisto YES su market_1 per amount_1
2. Acquisto NO su market_1 per amount_2
3. Regola: amount_1 + amount_2 = stake_totale
4. Ritorno uniforme: price_yes + price_no = 1.0 (nei mercati ben definiti)

### Test Raccomandati
1. Usare mercati completamente nuovi (non usati negli ultimi 120s)
2. Eseguire solo 1 trade per mercato
3. Testare cashout parziale dopo Dutching
4. Verificare ritorno uniforme calcolato matematicamente

### Classificazione Fase 5
| Funzionalità | Status | Note |
|--------------|--------|------|
| Dutching concettuale | 🟡 PARZIALE | Richiede mercati freschi, gestione rate limit |
| Dutching operativo | 🔴 LIMITATO | Test falliti per rate limit consecutivi |
| Cashout dopo Dutching | 🟡 PARZIALE | 25% OK, 50% problematico |

================================================================================