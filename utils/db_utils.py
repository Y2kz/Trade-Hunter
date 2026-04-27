import os
import sqlite3 as _sqlite3
from datetime import date
from .models import db, PaperTrade, UserConfig, WalletTransaction

def init_db(app, db_path):
    """Initializes the database and runs basic migrations."""
    with app.app_context():
        db.create_all()
        
        # Safe migrations
        _conn = _sqlite3.connect(db_path)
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
    """Converts intraday trades to delivery if they are older than today."""
    try:
        today = date.today()
        open_trades = PaperTrade.query.filter_by(status='OPEN').all()
        for t in open_trades:
            if t.entry_time and t.entry_time.date() < today and t.mode == 'intraday':
                t.mode = 'delivery'
        db.session.commit()
    except Exception as e:
        print(f"Error syncing open positions: {e}")

def sync_wallet_balance():
    """Recalculates the wallet balance based on transactions and trades."""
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
