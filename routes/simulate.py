import csv
import io
from datetime import datetime, date
from flask import Blueprint, request, jsonify
from utils.models import db, PaperTrade, WalletTransaction, UserConfig
from utils.helpers import calculate_brokerage
from utils.db_utils import sync_open_positions_mode, sync_wallet_balance
from utils.trade_logic import perform_auto_buy, simulate_sell_internal

simulate_bp = Blueprint('simulate', __name__)

@simulate_bp.route('/export', methods=['GET'])
def export_transactions():
    trades = PaperTrade.query.all()
    txns = WalletTransaction.query.all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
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

@simulate_bp.route('/positions', methods=['GET'])
def get_positions():
    sync_open_positions_mode()
    sync_wallet_balance()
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

@simulate_bp.route('/buy', methods=['POST'])
def manual_buy():
    data = request.json
    res = perform_auto_buy(data)
    if res: return jsonify(res), 201
    return jsonify({"error": "Insufficient funds or already holding"}), 400

@simulate_bp.route('/sell/<int:trade_id>', methods=['POST'])
def manual_sell(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    if trade.status == 'CLOSED':
        return jsonify({"error": "Trade already closed"}), 400
    
    sell_price = float(request.json.get('sell_price'))
    simulate_sell_internal(trade, sell_price)
    sync_wallet_balance()
    return jsonify(trade.to_dict())

@simulate_bp.route('/clear', methods=['DELETE'])
def clear_all():
    PaperTrade.query.delete()
    WalletTransaction.query.delete()
    config = UserConfig.query.first()
    if config:
        config.wallet_balance = 0.0
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "History and Wallet cleared"})

@simulate_bp.route('/trade/<int:trade_id>', methods=['DELETE'])
def delete_single(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    db.session.delete(trade)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "Trade deleted"})

@simulate_bp.route('/trade/<int:trade_id>', methods=['PATCH'])
def edit_trade(trade_id):
    trade = PaperTrade.query.get_or_404(trade_id)
    data = request.json

    if 'buy_price' in data: trade.buy_price = float(data['buy_price'])
    if 'sell_price' in data and trade.status == 'CLOSED': trade.sell_price = float(data['sell_price'])
    if 'quantity' in data: trade.quantity = int(data['quantity'])
    if 'target_price' in data: trade.target_price = float(data['target_price']) if data['target_price'] else None
    if 'note' in data: trade.note = data['note']
    if 'symbol' in data: trade.symbol = data['symbol'].upper()

    if trade.status == 'CLOSED' and trade.sell_price:
        is_etf = any(keyword in trade.symbol.upper() for keyword in ["BEES", "ETF", "GOLD", "SILVER"])
        mode = "delivery"
        if trade.entry_time and trade.exit_time and trade.entry_time.date() == trade.exit_time.date():
            mode = "intraday"
        elif trade.entry_time and trade.entry_time.date() == datetime.now().date():
            mode = "intraday"

        calc_payload = {
            "buy_price": trade.buy_price, "sell_price": trade.sell_price, "quantity": trade.quantity,
            "mode": mode, "is_etf": is_etf, "is_exempt": trade.is_exempt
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

@simulate_bp.route('/stats', methods=['GET'])
def get_stats():
    from datetime import time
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
