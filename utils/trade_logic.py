import math
from datetime import datetime
from .models import db, PaperTrade, UserConfig
from .helpers import get_live_price, calculate_brokerage
from .db_utils import sync_wallet_balance

def perform_auto_buy(trade_data):
    if not isinstance(trade_data, dict): return None
    try:
        symbol = trade_data.get('symbol')
        buy_price = trade_data.get('price') or trade_data.get('buy_price')
        quantity = trade_data.get('quantity') or trade_data.get('qty')
        target_price = trade_data.get('target_price') or trade_data.get('target')

        if not symbol or buy_price is None or quantity is None:
            return None
            
        buy_price = float(buy_price)
        quantity = int(quantity)
        total_cost = buy_price * quantity
        
        config = UserConfig.query.first()
        if not config or config.wallet_balance < total_cost:
            return None

        # Duplicate check - if exists, combine and average
        existing = PaperTrade.query.filter_by(symbol=symbol, status='OPEN').first()
        if existing:
            old_total = existing.buy_price * existing.quantity
            new_total_cost = old_total + total_cost
            new_qty = existing.quantity + quantity
            avg_price = new_total_cost / new_qty
            existing.buy_price = math.ceil(avg_price * 100) / 100.0
            existing.quantity = new_qty
            
            if target_price:
                try:
                    existing.target_price = float(target_price)
                except ValueError: pass
                    
            config.wallet_balance -= total_cost
            db.session.commit()
            sync_wallet_balance()
            return existing.to_dict()

        is_exempt = any(kw in symbol.upper() for kw in ["LIQUID", "CASH"])

        if target_price:
            try: target_price = float(target_price)
            except ValueError: target_price = None

        new_trade = PaperTrade(
            symbol=symbol,
            buy_price=buy_price,
            quantity=quantity,
            target_price=target_price,
            is_exempt=is_exempt,
            auto_pilot=True,
            status='OPEN',
            mode='intraday'
        )
        config.wallet_balance -= total_cost
        db.session.add(new_trade)
        db.session.commit()
        sync_wallet_balance()
        return new_trade.to_dict()
    except Exception as e: 
        print(f"Trade Error: {e}")
        return None

def simulate_sell_internal(trade, sell_price):
    trade.status = 'CLOSED'
    trade.sell_price = sell_price
    trade.exit_time = datetime.now()
    
    is_etf = any(keyword in trade.symbol.upper() for keyword in ["BEES", "ETF", "GOLD", "SILVER"])
    
    mode = "delivery"
    if trade.entry_time and trade.entry_time.date() == datetime.now().date():
        mode = "intraday"
        
    calc_payload = {
        "buy_price": trade.buy_price,
        "sell_price": sell_price,
        "quantity": trade.quantity,
        "mode": mode,
        "is_etf": is_etf,
        "is_exempt": trade.is_exempt
    }
    
    res = calculate_brokerage(calc_payload)
    if res:
        trade.profit_loss = res.get('net_profit', (sell_price - trade.buy_price) * trade.quantity)
        trade.total_charges = res.get('total_charges', 0.0)
    else:
        trade.profit_loss = (sell_price - trade.buy_price) * trade.quantity

    config = UserConfig.query.first()
    if config:
        sell_proceeds = (trade.sell_price * trade.quantity) - trade.total_charges
        config.wallet_balance += sell_proceeds
    
    db.session.commit()
    sync_wallet_balance()

def check_auto_exits():
    open_trades = PaperTrade.query.filter_by(status='OPEN').all()
    closed_count = 0
    symbols_closed = []
    
    price_cache = {}
    for trade in open_trades:
        if trade.symbol not in price_cache:
            price_cache[trade.symbol] = get_live_price(trade.symbol)
        
        curr_price = price_cache[trade.symbol]
        if curr_price:
            if trade.target_price:
                if curr_price >= trade.target_price:
                    simulate_sell_internal(trade, curr_price)
                    closed_count += 1
                    symbols_closed.append(trade.symbol)
            else:
                is_etf = any(keyword in trade.symbol.upper() for keyword in ["BEES", "ETF", "GOLD", "SILVER"])
                calc_payload = {
                    "buy_price": trade.buy_price,
                    "sell_price": curr_price,
                    "quantity": trade.quantity,
                    "mode": trade.mode or "delivery",
                    "is_etf": is_etf,
                    "is_exempt": trade.is_exempt
                }
                res = calculate_brokerage(calc_payload)
                net_profit = res.get('net_profit', (curr_price - trade.buy_price) * trade.quantity) if res else (curr_price - trade.buy_price) * trade.quantity
                if net_profit > 0:
                    simulate_sell_internal(trade, curr_price)
                    closed_count += 1
                    symbols_closed.append(trade.symbol)
                
    return {"closed_count": closed_count, "symbols": symbols_closed}
