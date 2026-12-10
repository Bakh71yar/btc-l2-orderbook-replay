import json
from pathlib import Path
from types import SimpleNamespace
from research.backtest import Bot
config=json.loads(Path('research/sprint3_protocol.json').read_text())
b=Bot(10,False,0,0,config)
b.observed=(100,101,0,0)
events=[]
def schedule(*args): events.append((args[0],args[1],args[3].side,args[3].price))
b.decision(400000,False,schedule)
o=b.orders[1]
book=SimpleNamespace(healthy=True,bid_floor=90,ask_ceiling=110,bid_prices=[95,100],ask_prices=[101,105],bids={95:1,100:1},asks={101:1,105:1})
b.event('entry',410000,o,book,schedule)
b.event('accepted',420000,o,book,schedule)
b.trade(501000,95,3,-1,201,schedule)
assert b.position==1 and b.local_position==0 and events[-1][0:2]==(511000,'filled')
events.clear()
b.event('filled',511000,o,book,schedule)
print(json.dumps({'case':'ack_replacement_after_feed_stale','observation_publication_us':b.observed[3],'last_decision_us':400000,'fill_us':501000,'ack_now_us':511000,'age_us':511000-b.observed[3],'fresh_limit_us':config['max_book_age_ms']*1000,'local_position':b.local_position,'new_order_events':events},indent=2))
