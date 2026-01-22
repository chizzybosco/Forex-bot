"""
Multi-timeframe Forex Signal Bot (1m, 5m, 15m, 30m, 1h)
- Sends combined Telegram alerts for all timeframes in ONE message
- Uses Twelve Data time_series endpoint
- Indicators: EMA50, EMA200, RSI(14), MACD(12,26,9), ATR(14)
- Runs every 5 minutes (can adjust)
- Sound alert on signals (if your device supports)
"""

import time
import requests
import pandas as pd
import ta
import logging
from datetime import datetime

# ---------------- CONFIG ----------------
TWELVE_API_KEY = "a543f87c9f5d4503856df31cf71f3df0"
TG_BOT_TOKEN  = "8448814574:AAEast9D1okgIvIIjR64lVFOaCpPOaMFcmY"
TG_CHAT_ID    = "7471347954"

SYMBOL = "EUR/USD"
TIMEFRAMES = ["1m", "5min", "15min", "30min", "1h"]
SLEEP_MINUTES = 5
ATR_MULTIPLIER_SL = 1.5
ATR_MULTIPLIER_TP = 2.0
MIN_CANDLES_FOR_EMA200 = 220
SEND_ONLY_ON_CHANGE = True

# ---------------- LOGGING ----------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
console = logging.StreamHandler()
console.setLevel(logging.INFO)
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
console.setFormatter(formatter)
logging.getLogger().addHandler(console)

# ---------------- HELPERS ----------------
def send_telegram(message: str):
    try:
        url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
        payload = {"chat_id": TG_CHAT_ID, "text": message}
        resp = requests.post(url, data=payload, timeout=10)
        if resp.status_code != 200:
            logging.warning(f"Telegram responded {resp.status_code}: {resp.text}")
        return resp.ok
    except Exception as e:
        logging.exception(f"Failed to send Telegram message: {e}")
        return False

def fetch_twelvedata(symbol: str, interval: str):
    url = (
        "https://api.twelvedata.com/time_series?"
        f"symbol={symbol}&interval={interval}&outputsize=300&format=JSON&apikey={TWELVE_API_KEY}"
    )
    try:
        r = requests.get(url, timeout=15)
        j = r.json()
    except Exception as e:
        logging.exception(f"Network/JSON error fetching {interval}: {e}")
        return None

    if "values" not in j:
        logging.warning(f"TwelveData error for {interval}: {j}")
        return None

    df = pd.DataFrame(j["values"])
    df[['open','high','low','close']] = df[['open','high','low','close']].astype(float)
    df = df.iloc[::-1].reset_index(drop=True)
    return df

def compute_indicators(df: pd.DataFrame):
    df = df.copy()
    df['ema50'] = ta.trend.EMAIndicator(df['close'], window=50).ema_indicator()
    df['ema200'] = ta.trend.EMAIndicator(df['close'], window=200).ema_indicator()
    df['rsi'] = ta.momentum.RSIIndicator(df['close'], window=14).rsi()
    macd = ta.trend.MACD(df['close'], window_slow=26, window_fast=12, window_sign=9)
    df['macd'] = macd.macd()
    df['macd_signal'] = macd.macd_signal()
    df['atr'] = ta.volatility.AverageTrueRange(df['high'], df['low'], df['close'], window=14).average_true_range()
    return df

def generate_signal(df: pd.DataFrame):
    last = df.iloc[-1]
    prev = df.iloc[-2]
    signal = "NO TRADE"
    if (
        pd.notna(last['ema50']) and pd.notna(last['ema200']) and
        last['ema50'] > last['ema200'] and
        last['rsi'] > 50 and
        prev['macd'] < prev['macd_signal'] and
        last['macd'] > last['macd_signal']
    ):
        signal = "BUY"
    elif (
        pd.notna(last['ema50']) and pd.notna(last['ema200']) and
        last['ema50'] < last['ema200'] and
        last['rsi'] < 50 and
        prev['macd'] > prev['macd_signal'] and
        last['macd'] < last['macd_signal']
    ):
        signal = "SELL"
    return signal, last

def format_combined_message(results: dict):
    msg = f"📊 Forex Signals - {SYMBOL}\nTime: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    for tf, data in results.items():
        signal, last = data
        price = round(last['close'],5)
        msg += f"{tf}: {signal} | Price: {price}"
        if signal != "NO TRADE" and pd.notna(last.get('atr', None)):
            atr = float(last['atr'])
            if signal == "BUY":
                sl = price - atr * ATR_MULTIPLIER_SL
                tp = price + atr * ATR_MULTIPLIER_TP
            else:
                sl = price + atr * ATR_MULTIPLIER_SL
                tp = price - atr * ATR_MULTIPLIER_TP
            msg += f" | SL: {round(sl,5)} TP: {round(tp,5)}"
        msg += "\n"
    return msg

# ---------------- MAIN LOOP ----------------
def main():
    logging.info("Starting Forex bot with combined Telegram alerts...")
    last_sent_signals = {tf: None for tf in TIMEFRAMES}

    while True:
        results = {}
        for tf in TIMEFRAMES:
            df = fetch_twelvedata(SYMBOL, tf)
            if df is None or len(df) < MIN_CANDLES_FOR_EMA200:
                continue

            df = compute_indicators(df)
            signal, last = generate_signal(df)
            prev_signal = last_sent_signals.get(tf)

            # Only update if changed or first run
            if SEND_ONLY_ON_CHANGE and signal == prev_signal:
                signal = prev_signal  # keep previous
            else:
                last_sent_signals[tf] = signal

            results[tf] = (signal, last)

        # Send all signals in one Telegram message
        if results:
            message = format_combined_message(results)
            send_telegram(message)

        logging.info(f"Sleeping {SLEEP_MINUTES} minutes before next check...")
        time.sleep(SLEEP_MINUTES * 60)

if __name__ == "__main__":
    main()
