from flask import Blueprint, request, jsonify
from utils.models import db, UserConfig, WalletTransaction
from utils.db_utils import sync_wallet_balance

wallet_bp = Blueprint('wallet', __name__)

@wallet_bp.route('/topup', methods=['POST'])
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

@wallet_bp.route('/withdraw', methods=['POST'])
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

@wallet_bp.route('/reset', methods=['POST'])
def reset_wallet():
    from utils.models import PaperTrade
    PaperTrade.query.delete()
    WalletTransaction.query.delete()
    config = UserConfig.query.first()
    if config:
        config.wallet_balance = 0.0
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"balance": 0.0})

@wallet_bp.route('/transactions', methods=['GET'])
def get_wallet_transactions():
    txns = WalletTransaction.query.order_by(WalletTransaction.timestamp.desc()).all()
    return jsonify([t.to_dict() for t in txns])

@wallet_bp.route('/transactions/<int:txn_id>', methods=['DELETE'])
def delete_wallet_txn(txn_id):
    txn = WalletTransaction.query.get_or_404(txn_id)
    db.session.delete(txn)
    db.session.commit()
    sync_wallet_balance()
    return jsonify({"message": "Transaction deleted"})

@wallet_bp.route('/transactions/<int:txn_id>', methods=['PATCH'])
def edit_wallet_txn(txn_id):
    txn = WalletTransaction.query.get_or_404(txn_id)
    data = request.json
    if 'note' in data: txn.note = data['note']
    if 'amount' in data: txn.amount = float(data['amount'])
    db.session.commit()
    sync_wallet_balance()
    return jsonify(txn.to_dict())
