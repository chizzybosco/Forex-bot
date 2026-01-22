"""
Multi-timeframe Forex Bot (1m, 5m, 15m, 30m, 1h)
- Sends alerts to Telegram when a signal changes.
- Indicators: EMA50, EMA200, RSI(14), MACD(12,26,9), ATR(14)
- Runs every 5 minutes (configurable)
- Fully ready for deployment on Render or any server.
"""

import time
import requests
import pandas as pd
import ta
import logging
from datetime import datetime, timezone

# ---------------- CONFIG ----------------
TWELVE_API_KEY = "YOUR_TWELVE_DATA_API_KEY"
TG_BOT_TOKEN    = "YOUR_TELEGRAM_BOT_TOKEN"
TG_CHAT_ID      = "YOUR_TELEGRAM_CHAT_ID"

SYMBOL = "EUR/USD"
TIMEFRAMES = ["1min","5min", "15min", "30min", "1h"]
SLEEP_MINUTES = 5
ATR_MULTIPLIER_SL = 1.5
ATR_MULTIPLIER_TP = 2.0
MIN_CANDLES_FOR_EMA200 = 220
SEND_ONLY_ON_CHANGE = True

# ---------------- LOGGING ----------------
logging.basicConfig(
    filename="signals.log",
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

def fetch_twelvedata(symbol: str, interval: str, apikey: str, outputsize: int = 300):
    url = (
        "https://api.twelvedata.com/time_series?"
        f"symbol={symbol}&interval={interval}&outputsize={outputsize}&format=JSON&apikey={apikey}"
    )
    try:
        r = requests.get(url, timeout=15)
        j = r.json()
    except Exception as e:
        logging.exception(f"Network/JSON error fetching {interval}: {e}")
        return None, f"Network/JSON error: {e}"

    if "values" not in j:
        logging.warning(f"TwelveData error for {interval}: {j}")
        return None, j

    df = pd.DataFrame(j["values"])
    df[['open','high','low','close']] = df[['open','high','low','close']].astype(float)
    df = df.iloc[::-1].reset_index(drop=True)
    return df, None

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

def format_message(symbol, interval, signal, last_row):
    candle_time = last_row.get('datetime', None) if 'datetime' in last_row.index else None
    ts = candle_time if candle_time is not None else datetime.now(timezone.utc).isoformat()
    price = round(float(last_row['close']), 5)
    msg = f"PAIR: {symbol}\nTIMEFRAME: {interval}\nSIGNAL: {signal}\nPRICE: {price}\nCANDLE: {ts}"
    if signal in ["BUY","SELL"] and pd.notna(last_row.get('atr', None)) and last_row['atr'] > 0:
        atr = float(last_row['atr'])
        if signal == "BUY":
            sl = price - atr * ATR_MULTIPLIER_SL
            tp = price + atr * ATR_MULTIPLIER_TP
        else:
            sl = price + atr * ATR_MULTIPLIER_SL
            tp = price - atr * ATR_MULTIPLIER_TP
        msg += f"\nSTOP LOSS: {round(sl,5)}\nTAKE PROFIT: {round(tp,5)}"
    return msg

# ---------------- MAIN LOOP ----------------
def main_loop():
    logging.info("Starting multi-timeframe forex bot with Telegram alerts...")
    last_sent_signals = {tf: None for tf in TIMEFRAMES}
    iteration = 0

    while True:
        iteration += 1
        all_messages = []
        for tf in TIMEFRAMES:
            try:
                df, err = fetch_twelvedata(SYMBOL, tf, TWELVE_API_KEY)
                if df is None:
                    logging.warning(f"Skipping {tf} due to fetch error: {err}")
                    continue

                if len(df) < MIN_CANDLES_FOR_EMA200:
                    logging.warning(f"{tf}: not enough candles ({len(df)}) for EMA200 - skipping")
                    continue

                df = compute_indicators(df)
                signal, last = generate_signal(df)
                prev_sent = last_sent_signals.get(tf)

                if SEND_ONLY_ON_CHANGE and signal == prev_sent:
                    continue

                message = format_message(SYMBOL, tf, signal, last)
                all_messages.append(message)
                last_sent_signals[tf] = signal

            except Exception as e:
                logging.exception(f"Unhandled error while processing {tf}: {e}")

        # Send one combined Telegram message for all timeframes
        if all_messages:
            full_message = "\n\n".join(all_messages)
            send_telegram(full_message)
            logging.info("Sent combined message for all timeframes")

        time.sleep(SLEEP_MINUTES * 60)

if __name__ == "__main__":
    main_loop()