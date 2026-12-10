"""Frozen public fee scenarios; offline reproduction, not historical eligibility."""
import json,math
from pathlib import Path
def fee_threshold(buy_bps, sell_bps):
    """Exact gross buy-to-sell return needed to pay both per-fill fees."""
    buy, sell = buy_bps / 10000, sell_bps / 10000
    if not math.isfinite(buy + sell) or sell >= 1:
        raise ValueError("Invalid fee rates")
    return 10000 * ((1 + buy) / (1 - sell) - 1)


def main():
    sources={'vip':'https://www.bybit.com/en/help-center/article/Trading-Fee-Structure','pro':'https://www.bybitglobal.com/en/help-center/article/Benefits-of-the-Pro-Program','mm':'https://www.bybit.com/en/help-center/article/Introduction-to-the-Market-Maker-Incentive-Program'}
    rows=[]
    for name,fee in [('VIP0 maker/maker',2.),('Eligible zero-maker Pro5/6 scenario',0.),('MM1 Group1',-.2),('MM2 Group1',-.35),('MM3 Group1',-.5)]:
     threshold=fee_threshold(fee, fee)
     rows.append({'scenario':name,'maker_fee_bps_per_fill':fee,'gross_buy_to_sell_break_even_bps':threshold,'fee_only_move_usdt_per_btc_at_reference':46435.95*threshold/10000})
    Path('results/sprint2/fee_scenarios.json').write_text(json.dumps({'checked_date':'2026-12-10','reference_price_usdt':46435.95,'fee_sign':'positive=cost; negative=rebate','sources':sources,'historical_january2024_terms_verified':False,'account_eligibility_verified':False,'strategy_role':'OBI5 quote skew only; no taker-entry alpha','formula':'P_sell/P_buy >= (1+f_buy)/(1-f_sell); excludes other costs','rows':rows},indent=2)+'\n')


if __name__ == '__main__':
    main()
