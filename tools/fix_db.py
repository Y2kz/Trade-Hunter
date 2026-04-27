import sqlite3
import requests
import datetime

conn = sqlite3.connect('data/simulations.db')
cur = conn.cursor()
cur.execute("SELECT id, symbol, buy_price, sell_price, quantity, is_exempt, entry_time, exit_time FROM paper_trade WHERE status='CLOSED'")
rows = cur.fetchall()

TRADEWISE_URL = "http://tradewise-pro:5000"

for r in rows:
    tid, sym, bp, sp, qty, exempt, entry_str, exit_str = r
    
    is_etf = any(kw in sym.upper() for kw in ["BEES", "ETF", "GOLD", "SILVER"])
    
    mode = "delivery"
    if entry_str:
        entry_date = entry_str.split(' ')[0]
        exit_date = exit_str.split(' ')[0] if exit_str else datetime.datetime.now().strftime('%Y-%m-%d')
        if entry_date == exit_date:
            mode = "intraday"
            
    payload = {
        "buy_price": bp,
        "sell_price": sp,
        "quantity": qty,
        "mode": mode,
        "is_etf": is_etf,
        "is_exempt": exempt
    }
    
    try:
        resp = requests.post(f"{TRADEWISE_URL}/api/calculate", json=payload)
        data = resp.json()
        net = data.get('net_profit', (sp - bp) * qty)
        charges = data.get('total_charges', 0.0)
        cur.execute("UPDATE paper_trade SET profit_loss=?, total_charges=? WHERE id=?", (net, charges, tid))
    except Exception as e:
        print(f"Failed to calc for {sym}: {e}")

conn.commit()
conn.close()
print("Fixed closed trades P&L and charges.")
