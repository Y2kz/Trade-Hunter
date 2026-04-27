import os
import json
from flask import Blueprint, request, jsonify
from utils.helpers import get_live_price, analyze_with_ai
from utils.trade_logic import perform_auto_buy, check_auto_exits
from utils import state

hunt_bp = Blueprint('hunt', __name__)

@hunt_bp.route('/hunt-list', methods=['GET', 'POST'])
def hunt_list():
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'config.json')
    if request.method == 'POST':
        with open(config_path, 'w') as f:
            json.dump(request.json, f)
        return jsonify({"message": "List updated"})
    
    if os.path.exists(config_path):
        with open(config_path, 'r') as f:
            return jsonify(json.load(f))
    return jsonify({"ETFs": [], "Stocks": []})

@hunt_bp.route('/hunt/stop', methods=['POST'])
def stop_hunt():
    state.hunt_active = False
    return jsonify({"message": "Hunt stop requested"})

@hunt_bp.route('/hunt', methods=['POST'])
def hunt_best_deals():
    state.hunt_active = True
    
    data = request.json
    budget = float(data.get('budget', 50000))
    mode = data.get('mode', 'manual')
    is_auto = (mode == 'auto')
    
    if data.get('check_exits_only'):
        res = check_auto_exits()
        state.hunt_active = False
        return jsonify(res)

    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'config.json')
    if not os.path.exists(config_path):
        state.hunt_active = False
        return jsonify({"error": "No hunt list found"}), 400

    with open(config_path, 'r') as f:
        symbols = json.load(f)

    all_symbols = symbols.get('ETFs', []) + symbols.get('Stocks', [])
    if not all_symbols:
        state.hunt_active = False
        return jsonify({"error": "Hunt list is empty"}), 400

    market_data = []
    for s in all_symbols:
        if not state.hunt_active: break
        price = get_live_price(s)
        if price:
            market_data.append({"symbol": s, "price": price})
    
    if not market_data:
        state.hunt_active = False
        return jsonify({"error": "Could not fetch market data"}), 400

    if not state.hunt_active:
        state.hunt_active = False
        return jsonify({"message": "Hunt cancelled"}), 200

    if budget < 1:
        state.hunt_active = False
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
    
    if not state.hunt_active:
        state.hunt_active = False
        return jsonify({"message": "Hunt cancelled"}), 200

    executed = []
    if is_auto and isinstance(ai_res, dict):
        allocs = ai_res.get('allocations') or ai_res.get('allocation') or []
        for trade in allocs:
            if not isinstance(trade, dict): continue
            if not state.hunt_active: break
            res = perform_auto_buy(trade)
            if res: executed.append(res)

    exit_results = check_auto_exits()
    state.hunt_active = False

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
