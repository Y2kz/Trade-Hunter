from flask import Flask, request, jsonify, send_from_directory, render_template
from flask_cors import CORS
from dotenv import load_dotenv
import os
import requests
import json
from datetime import datetime, date, time

# Modular Imports
from utils.models import db, PaperTrade, UserConfig, WalletTransaction
from utils.helpers import get_live_price, calculate_brokerage, analyze_with_ai

load_dotenv()

app = Flask(__name__, static_folder='static')
CORS(app)

# Database Setup
sim_db_path = os.path.join(os.path.dirname(__file__), 'data', 'simulations.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{sim_db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

with app.app_context():
    db.create_all()
    # Safe migrations — add new columns/tables if they don't exist yet
    import sqlite3 as _sqlite3
    _conn = _sqlite3.connect(sim_db_path)
    _cur = _conn.cursor()
    for _sql in [
        "ALTER TABLE paper_trade ADD COLUMN note VARCHAR(255)",
        "ALTER TABLE paper_trade ADD COLUMN mode VARCHAR(15) DEFAULT 'intraday'",
        """CREATE TABLE IF NOT EXISTS wallet_transaction (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type VARCHAR(10) NOT NULL,
            amount FLOAT NOT NULL,
            note VARCHAR(255),
            timestamp DATETIME DEFAULT (CURRENT_TIMESTAMP)
        )""",
        "INSERT OR IGNORE INTO user_config (id, wallet_balance, auto_pilot_enabled) VALUES (1, 0.0, 0)",
    ]:
        try:
            _cur.execute(_sql)
        except _sqlite3.OperationalError:
            pass  # Column/table already exists
    _conn.commit()
    _conn.close()

def sync_open_positions_mode():
    try:
        today = date.today()
        open_trades = PaperTrade.query.filter_by(status='OPEN').all()
        for t in open_trades:
            if t.entry_time and t.entry_time.date() < today and t.mode == 'intraday':
                t.mode = 'delivery'
        db.session.commit()
    except: pass




# Global state for stopping hunt
hunt_active = False

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/hunt-list', methods=['GET', 'POST'])
def hunt_list():
    config_path = os.path.join(os.path.dirname(__file__), 'data', 'config.json')
    if request.method == 'POST':
        with open(config_path, 'w') as f:
            json.dump(request.json, f)
        return jsonify({"message": "List updated"})
    
    if os.path.exists(config_path):
        with open(config_path, 'r') as f:
            return jsonify(json.load(f))
    return jsonify({"ETFs": [], "Stocks": []})

@app.route('/api/hunt/stop', methods=['POST'])
def stop_hunt():
    global hunt_active
    hunt_active = False
    return jsonify({"message": "Hunt stop requested"})

@app.route('/api/hunt', methods=['POST'])
def hunt_best_deals():
    global hunt_active
    hunt_active = True
    
    data = request.json
    budget = float(data.get('budget', 50000))
    mode = data.get('mode', 'manual')
    is_auto = (mode == 'auto')
    
    # Auto-Pilot Trigger (background exit check)
    if data.get('check_exits_only'):
        res = check_auto_exits()
        hunt_active = False
        return jsonify(res)

    config_path = os.path.join(os.path.dirname(__file__), 'data', 'config.json')
    if not os.path.exists(config_path):
        hunt_active = False
        return jsonify({"error": "No hunt list found"}), 400

    with open(config_path, 'r') as f:
        symbols = json.load(f)

    all_symbols = symbols.get('ETFs', []) + symbols.get('Stocks', [])
    if not all_symbols:
        hunt_active = False
        return jsonify({"error": "Hunt list is empty"}), 400

    # Collect Prices
    market_data = []
    for s in all_symbols:
        if not hunt_active: break  # Check stop flag
        price = get_live_price(s)
        if price:
            market_data.append({"symbol": s, "price": price})
    if not market_data:
        hunt_active = False
        return jsonify({"error": "Could not fetch market data"}), 400

    if not hunt_active:
        hunt_active = False
        return jsonify({"message": "Hunt cancelled"}), 200

    if budget < 1:
        hunt_active = False
        return jsonify({
            "market_data": {"ETFs": [], "Stocks": []},
            "suggestion": {
                "strategy_summary": "Wallet is empty. Auto-Pilot is tracking open positions only.",
                "allocation": [],
                "error": None
            },
            "auto_executed": [],
            "auto_exits": check_auto_exits()
        })

    budget_text = f"₹{budget}"
    prompt = f"""
    You are a stock market analyst. Analyze these stocks for {budget_text}.
    Market Data: {json.dumps(market_data)}

    Return ONLY a valid JSON object with exactly these keys:
    {{
        "strategy_summary": "Brief 2-3 sentence market insight and strategy",
        "allocations": [
            {{ "symbol": "XYZ", "quantity": 10, "price": 100, "reason": "Why buy this" }}
        ]
    }}
    Only include high-conviction trades. If no good trades, return empty allocations array.
    """
    
    ai_res = analyze_with_ai(prompt)
    
    if not hunt_active:
        hunt_active = False
        return jsonify({"message": "Hunt cancelled"}), 200

    # Auto-Pilot Execution
    executed = []
    if is_auto and isinstance(ai_res, dict):
        print(f"DEBUG: Auto-pilot active. AI keys: {list(ai_res.keys())}")
        allocs = ai_res.get('allocations') or ai_res.get('allocation') or []
        print(f"DEBUG: AI allocations count: {len(allocs)}")
        for trade in allocs:
            if not isinstance(trade, dict): continue
            if not hunt_active: break
            # Check wallet and existing positions
            res = perform_auto_buy(trade)
            if res: executed.append(res)
    else:
        print(f"DEBUG: Auto-pilot skipped. is_auto={is_auto}, ai_res_type={type(ai_res)}")

    # Always check auto exits
    exit_results = check_auto_exits()
    
    hunt_active = False

    # Normalize AI response keys to match frontend expectations
    suggestion = {
        "strategy_summary": ai_res.get("strategy_summary") or ai_res.get("analysis") or "No strategy returned.",
        "allocation": ai_res.get("allocation") or ai_res.get("allocations") or [],
        "error": ai_res.get("error")
    }

    etf_list = symbols.get('ETFs') or []
    stock_list = symbols.get('Stocks') or []

    return jsonify({
        "market_data": {
            "ETFs": [s for s in market_data if s['symbol'] in etf_list],
            "Stocks": [s for s in market_data if s['symbol'] in stock_list]
        },
        "suggestion": suggestion,
        "auto_executed": executed,
        "auto_exits": exit_results
    })

def sync_wallet_balance():
    """Recalculates the wallet balance from the ground up based on transactions and trades."""
    config = UserConfig.query.first()
    if not config:
        config = UserConfig(wallet_balance=0.0)
        db.session.add(config)
        db.session.commit()

    # Sum of all manual cash flows
    adds = db.session.query(db.func.sum(WalletTransaction.amount)).filter_by(type='ADD').scalar() or 0.0
    withdraws = db.session.query(db.func.sum(WalletTransaction.amount)).filter_by(type='WITHDRAW').scalar() or 0.0
    net_deposits = adds - withdraws

    # Sum of costs of OPEN trades
    open_trades = PaperTrade.query.filter_by(status='OPEN').all()
    open_cost = sum(t.buy_price * t.quantity for t in open_trades)

    # Sum of Net P&L of CLOSED trades
    closed_trades = PaperTrade.query.filter_by(status='CLOSED').all()
    closed_pnl = sum(t.profit_loss for t in closed_trades)

    # Final cash available
    new_balance = net_deposits + closed_pnl - open_cost
    config.wallet_balance = round(new_balance, 2)
    db.session.commit()
    return config.wallet_balance

def perform_auto_buy(trade_data):
    if not isinstance(trade_data, dict): return None
    try:
        # Normalize keys
        symbol = trade_data.get('symbol')
        buy_price = trade_data.get('price') or trade_data.get('buy_price')
        quantity = trade_data.get('quantity') or trade_data.get('qty')
        target_price = trade_data.get('target_price') or trade_data.get('target')

        if not symbol or buy_price is None or quantity is None:
            print(f"DEBUG: Missing data in trade_data: {trade_data}")
            return None
            
        buy_price = float(buy_price)
        quantity = int(quantity)
        total_cost = buy_price * quantity
        
        config = UserConfig.query.first()
        if not config or config.wallet_balance < total_cost:
            print(f"DEBUG: Insufficient balance for {symbol}: {total_cost} > {config.wallet_balance if config else 0}")
            return None

        # Duplicate check - if exists, combine and average
        existing = PaperTrade.query.filter_by(symbol=symbol, status='OPEN').first()
        if existing:
            import math
            old_total = existing.buy_price * existing.quantity
            new_total_cost = old_total + total_cost
            new_qty = existing.quantity + quantity
            avg_price = new_total_cost / new_qty
            # Round up to 2 decimal places
            existing.buy_price = math.ceil(avg_price * 100) / 100.0
            existing.quantity = new_qty
            
            target_price = trade_data.get('target_price')
            if target_price:
                try:
                    existing.target_price = float(target_price)
                except ValueError:
                    pass
                    
            config.wallet_balance -= total_cost
            db.session.commit()
            sync_wallet_balance()
            return existing.to_dict()

        # Auto-detect exemption for common liquid/cash ETFs
        is_exempt = any(kw in symbol.upper() for kw in ["LIQUID", "CASH"])

        target_price = trade_data.get('target_price')
        if target_price:
            try:
                target_price = float(target_price)
            except ValueError:
                target_price = None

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
        print(f"DEBUG: Auto-bought {symbol} x {quantity}")
        return new_trade.to_dict()
    except Exception as e: 
        print(f"DEBUG: perform_auto_buy error: {e}")
        return None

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
                mode = "delivery"
                if trade.entry_time and trade.entry_time.date() == datetime.now().date():
                    mode = "intraday"
                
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

    # Add back to wallet
    config = UserConfig.query.first()
    if config:
        sell_proceeds = (trade.sell_price * trade.quantity) - trade.total_charges
        config.wallet_balance += sell_proceeds
    
    db.session.commit()
    sync_wallet_balance()

# --- Other Simulation Routes ---

@app.route('/api/simulate/export', methods=['GET'])
def export_transactions():
    import csv
    import io
    
    trades = PaperTrade.query.all()
    txns = WalletTransaction.query.all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Paper Trades Section
    writer.writerow(['--- PAPER TRADES ---'])
    writer.writerow(['ID', 'Symbol', 'Status', 'Buy Price', 'Sell Price', 'Quantity', 'Net P&L', 'Charges', 'Entry Time', 'Exit Time', 'Note'])
    for t in trades:
        writer.writerow([
            t.id, t.symbol, t.status, t.buy_price, t.sell_price, t.quantity, 
            t.profit_loss, t.total_charges, 
            t.entry_time.strftime('%Y-%m-%d %H:%M:%S') if t.entry_time else '',
            t.exit_time.strftime('%Y-%m-%d %H:%M:%S') if t.exit_time else '',
            t.note
        ])
    
    writer.writerow([])
    # Wallet Transactions Section
    writer.writerow(['--- WALLET TRANSACTIONS ---'])
    writer.writerow(['ID', 'Type', 'Amount', 'Timestamp', 'Note'])
    for tx in txns:
        writer.writerow([
            tx.id, tx.type, tx.amount, 
            tx.timestamp.strftime('%Y-%m-%d %H:%M:%S') if tx.timestamp else '',
            tx.note
        ])
    
    output.seek(0)
    return output.getvalue(), 200, {
        'Content-Type': 'text/csv',
        'Content-Disposition': f'attachment; filename=trade_hunter_export_{date.today()}.csv'
    }

@app.route('/api/simulate/positions', methods=['GET'])
def get_positions():
    sync_open_positions_mode()
    sync_wallet_balance() # Ensure UI shows correct balance
    trades = PaperTrade.query.all()
    filtered_trades = []
    today = datetime.now().date()
    for t in trades:
        if t.status == 'OPEN':
            filtered_trades.append(t)
        elif t.status == 'CLOSED' and t.exit_time and t.exit_time.date() == today:
            filtered_trades.append(t)
            
    filtered_trades.sort(key=lambda x: (0 if x.status == 'OPEN' else 1, -x.entry_time.timestamp() if x.entry_time else 0))
    return jsonify([t.to_dict() for t in filtered_trades])

@app.route('/api/simulate/buy', methods=['POST'])
def manual_buy():
    data = request.json
    res = perform_auto_buy(data)  # Reuse logic
    if res: return jsonify(res), 201
    return jsonify({"error": "Insufficient funds or already holding"}), 400

@app.route('/api/simulate/sell/<int:trade_id>', methods=['POST'])
def manual_sell(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    if trade.status == 'CLOSED':
        return jsonify({"error": "Trade already closed"}), 400
    
    sell_price = float(request.json.get('sell_price'))
    simulate_sell_internal(trade, sell_price)
    sync_wallet_balance()
    return jsonify(trade.to_dict())

@app.route('/api/simulate/clear', methods=['DELETE'])
def clear_all():
    PaperTrade.query.delete()
    WalletTransaction.query.delete() # Also clear txns to reset completely
    config = UserConfig.query.first()
    if config:
        config.wallet_balance = 0.0
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "History and Wallet cleared"})

@app.route('/api/simulate/trade/<int:trade_id>', methods=['DELETE'])
def delete_single(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    db.session.delete(trade)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "Trade deleted"})

@app.route('/api/simulate/trade/<int:trade_id>', methods=['PATCH'])
def edit_trade(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    data = request.json

    if 'buy_price' in data:
        trade.buy_price = float(data['buy_price'])
    if 'sell_price' in data and trade.status == 'CLOSED':
        trade.sell_price = float(data['sell_price'])
    if 'quantity' in data:
        trade.quantity = int(data['quantity'])
    if 'target_price' in data:
        trade.target_price = float(data['target_price']) if data['target_price'] else None
    if 'note' in data:
        trade.note = data['note']
    if 'symbol' in data:
        trade.symbol = data['symbol'].upper()

    # Recalculate P&L if closed
    if trade.status == 'CLOSED' and trade.sell_price:
        is_etf = any(keyword in trade.symbol.upper() for keyword in ["BEES", "ETF", "GOLD", "SILVER"])
        mode = "delivery"
        if trade.entry_time and trade.exit_time and trade.entry_time.date() == trade.exit_time.date():
            mode = "intraday"
        elif trade.entry_time and trade.entry_time.date() == datetime.now().date():
            mode = "intraday"

        calc_payload = {
            "buy_price": trade.buy_price,
            "sell_price": trade.sell_price,
            "quantity": trade.quantity,
            "mode": mode,
            "is_etf": is_etf,
            "is_exempt": trade.is_exempt
        }
        res = calculate_brokerage(calc_payload)
        if res:
            trade.profit_loss = res.get('net_profit', (trade.sell_price - trade.buy_price) * trade.quantity)
            trade.total_charges = res.get('total_charges', 0.0)
        else:
            trade.profit_loss = (trade.sell_price - trade.buy_price) * trade.quantity

    db.session.commit()
    sync_wallet_balance()
    return jsonify(trade.to_dict())

@app.route('/api/simulate/stats', methods=['GET'])
def get_stats():
    today = date.today()
    start_of_today = datetime.combine(today, time.min)
    config = UserConfig.query.first()
    if not config:
        config = UserConfig(wallet_balance=0.0)
        db.session.add(config)
        db.session.commit()
    
    sync_wallet_balance()
    trades_today = PaperTrade.query.filter(PaperTrade.entry_time >= start_of_today).count()
    closed_today = PaperTrade.query.filter(PaperTrade.status == 'CLOSED', PaperTrade.exit_time >= start_of_today).all()
    profit_today = sum(t.profit_loss for t in closed_today)
    
    return jsonify({
        "date": today.strftime('%Y-%m-%d'),
        "trades_count": trades_today,
        "profit_today": round(profit_today, 2),
        "wallet_balance": round(config.wallet_balance, 2)
    })

@app.route('/api/wallet/topup', methods=['POST'])
def topup():
    amount = float(request.json.get('amount', 0))
    note = request.json.get('note', '')
    config = UserConfig.query.first()
    if not config:
        config = UserConfig(wallet_balance=0.0)
        db.session.add(config)
    config.wallet_balance += amount

    txn = WalletTransaction(type='ADD', amount=amount, note=note or 'Manual top-up')
    db.session.add(txn)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"balance": config.wallet_balance})

@app.route('/api/wallet/withdraw', methods=['POST'])
def withdraw():
    amount = float(request.json.get('amount', 0))
    note = request.json.get('note', '')
    config = UserConfig.query.first()
    if not config or config.wallet_balance < amount:
        return jsonify({"error": "Insufficient balance"}), 400
    config.wallet_balance -= amount

    txn = WalletTransaction(type='WITHDRAW', amount=amount, note=note or 'Manual withdrawal')
    db.session.add(txn)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"balance": config.wallet_balance})

@app.route('/api/wallet/reset', methods=['POST'])
def reset_wallet():
    # Full reset: clear all trades and transactions
    PaperTrade.query.delete()
    WalletTransaction.query.delete()
    config = UserConfig.query.first()
    if config:
        config.wallet_balance = 0.0
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"balance": 0.0})

@app.route('/api/wallet/transactions', methods=['GET'])
def get_wallet_transactions():
    txns = WalletTransaction.query.order_by(WalletTransaction.timestamp.desc()).all()
    return jsonify([t.to_dict() for t in txns])

@app.route('/api/wallet/transactions/<int:txn_id>', methods=['DELETE'])
def delete_wallet_txn(txn_id):
    txn = WalletTransaction.query.get_or_404(txn_id)
    db.session.delete(txn)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "Transaction deleted"})

@app.route('/api/wallet/transactions/<int:txn_id>', methods=['PATCH'])
def edit_wallet_txn(txn_id):
    txn = WalletTransaction.query.get_or_404(txn_id)
    data = request.json
    if 'note' in data:
        txn.note = data['note']
    if 'amount' in data:
        txn.amount = float(data['amount'])
    db.session.commit()
    sync_wallet_balance()
    return jsonify(txn.to_dict())

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)
