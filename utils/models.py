from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class PaperTrade(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(20), nullable=False)
    buy_price = db.Column(db.Float, nullable=False)
    target_price = db.Column(db.Float, nullable=True)
    sell_price = db.Column(db.Float, nullable=True)
    quantity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(10), default='OPEN')  # OPEN, CLOSED
    auto_pilot = db.Column(db.Boolean, default=False)
    is_exempt = db.Column(db.Boolean, default=False)
    entry_time = db.Column(db.DateTime, server_default=db.func.now())
    exit_time = db.Column(db.DateTime, nullable=True)
    profit_loss = db.Column(db.Float, default=0.0)  # Net P&L
    total_charges = db.Column(db.Float, default=0.0)
    mode = db.Column(db.String(15), default='intraday') # intraday, delivery
    note = db.Column(db.String(255), nullable=True)  # User notes

    def to_dict(self):
        return {
            'id': self.id,
            'symbol': self.symbol,
            'buy_price': self.buy_price,
            'target_price': self.target_price,
            'sell_price': self.sell_price,
            'quantity': self.quantity,
            'status': self.status,
            'mode': self.mode,
            'auto_pilot': self.auto_pilot,
            'is_exempt': self.is_exempt,
            'entry_time': self.entry_time.strftime('%Y-%m-%d %H:%M:%S') if self.entry_time else None,
            'exit_time': self.exit_time.strftime('%Y-%m-%d %H:%M:%S') if self.exit_time else None,
            'profit_loss': self.profit_loss,
            'total_charges': self.total_charges,
            'note': self.note
        }

class UserConfig(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    wallet_balance = db.Column(db.Float, default=0.0)
    auto_pilot_enabled = db.Column(db.Boolean, default=False)

class WalletTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(10), nullable=False)  # ADD, WITHDRAW
    amount = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(255), nullable=True)
    timestamp = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            'id': self.id,
            'type': self.type,
            'amount': self.amount,
            'note': self.note,
            'timestamp': self.timestamp.strftime('%Y-%m-%d %H:%M:%S') if self.timestamp else None
        }
