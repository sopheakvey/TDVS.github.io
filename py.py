import MetaTrader5 as mt5
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ភ្ជាប់ទៅកាន់កម្មវិធី MetaTrader 5 ដែលកំពុងបើកលើ Windows
if not mt5.initialize():
    print("❌ បរាជ័យក្នុងការភ្ជាប់ MT5:", mt5.last_error())
else:
    acc = mt5.account_info()
    print(f"✅ ភ្ជាប់ MT5 ជោគជ័យ! Account: {acc.login} | Server: {acc.server}")

TF_MAP = {
    "1m": mt5.TIMEFRAME_M1,
    "5m": mt5.TIMEFRAME_M5,
    "15m": mt5.TIMEFRAME_M15,
    "1h": mt5.TIMEFRAME_H1,
}

def resolve_symbol(base_sym):
    """ស្វែងរកឈ្មោះ Symbol ពិតប្រាកដក្នុង Broker (ឧ. XAUUSD, XAUUSD.v, XAUUSDm)"""
    if mt5.symbol_select(base_sym, True):
        return base_sym
    for s in mt5.symbols_get():
        if s.name.startswith(base_sym):
            mt5.symbol_select(s.name, True)
            return s.name
    return base_sym

@app.route("/api/candles")
def get_candles():
    raw_sym = request.args.get("symbol", "XAUUSD")
    tf_str = request.args.get("tf", "1m")
    sym = resolve_symbol(raw_sym)
    tf = TF_MAP.get(tf_str, mt5.TIMEFRAME_M1)

    rates = mt5.copy_rates_from_pos(sym, tf, 0, 150)
    tick = mt5.symbol_info_tick(sym)
    info = mt5.symbol_info(sym)

    if rates is None or tick is None:
        return jsonify({"error": f"រកមិនឃើញ {sym} ក្នុង MT5"}), 400

    candles = [
        {
            "time": int(r["time"]),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
        }
        for r in rates
    ]
    return jsonify({
        "symbol": sym,
        "decimals": info.digits if info else 2,
        "bid": tick.bid,
        "ask": tick.ask,
        "spread": round(tick.ask - tick.bid, info.digits if info else 2),
        "candles": candles,
    })

@app.route("/api/order", methods=["POST"])
def send_order():
    data = request.json
    sym = resolve_symbol(data.get("symbol", "XAUUSD"))
    order_type = data.get("type")  # "BUY" ឬ "SELL"
    lot = float(data.get("lot", 0.01))
    sl = float(data.get("sl", 0.0))
    tp = float(data.get("tp", 0.0))

    tick = mt5.symbol_info_tick(sym)
    if tick is None:
        return jsonify({"ok": False, "msg": "មិនអាចទាញតម្លៃ Tick បានទេ"}), 400

    price = tick.ask if order_type == "BUY" else tick.bid
    mt5_type = mt5.ORDER_TYPE_BUY if order_type == "BUY" else mt5.ORDER_TYPE_SELL

    req = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": sym,
        "volume": lot,
        "type": mt5_type,
        "price": price,
        "sl": sl,
        "tp": tp,
        "deviation": 20,
        "magic": 202612,
        "comment": "Web MT5 Signal Tool",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    res = mt5.order_send(req)
    if res.retcode != mt5.TRADE_RETCODE_DONE:
        return jsonify({"ok": False, "msg": f"MT5 Error {res.retcode}: {res.comment}"}), 400

    return jsonify({"ok": True, "ticket": res.order, "price": res.price})

@app.route("/api/positions")
def get_positions():
    acc = mt5.account_info()
    pos_list = mt5.positions_get() or []
    items = [
        {
            "ticket": p.ticket,
            "symbol": p.symbol,
            "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
            "lot": p.volume,
            "entry": p.price_open,
            "sl": p.sl,
            "tp": p.tp,
            "current": p.price_current,
            "profit": p.profit,
        }
        for p in pos_list
    ]
    return jsonify({
        "balance": acc.balance if acc else 0,
        "equity": acc.equity if acc else 0,
        "profit": acc.profit if acc else 0,
        "positions": items,
    })

@app.route("/api/close", methods=["POST"])
def close_position():
    ticket = int(request.json.get("ticket"))
    pos = mt5.positions_get(ticket=ticket)
    if not pos:
        return jsonify({"ok": False, "msg": "រកមិនឃើញ Order នេះទេ"}), 404

    p = pos[0]
    tick = mt5.symbol_info_tick(p.symbol)
    close_type = mt5.ORDER_TYPE_SELL if p.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
    price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask

    req = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": p.symbol,
        "volume": p.volume,
        "type": close_type,
        "position": p.ticket,
        "price": price,
        "deviation": 20,
        "magic": 202612,
        "comment": "Close from Web",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    res = mt5.order_send(req)
    return jsonify({"ok": res.retcode == mt5.TRADE_RETCODE_DONE})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)