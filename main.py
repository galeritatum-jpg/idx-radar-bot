import requests
import yfinance as yf
import pandas as pd
import time
from datetime import datetime
import pytz
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==========================================
# KONFIGURASI TELEGRAM & PORTFOLIO DATA
# ==========================================
TOKEN = "8946695621:AAFjZH8fw_ZLZX_S_d4Nz6e6F5HyKhDJ0ek"
CHAT_ID = "816529264"

CASH_BALANCE = 262092
TOTAL_EQUITY = 824589

PORTFOLIO = {
    "TPIA.JK": {"invested": 420630},
    "GOTO.JK": {"invested": 50075},
    "SIDO.JK": {"invested": 38257},
    "BVIC.JK": {"invested": 9313},
    "DADA.JK": {"invested": 5007}
}

def kirim_telegram(pesan):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": pesan, "parse_mode": "Markdown"}
    try: 
        requests.post(url, json=payload, timeout=10)
    except Exception as e: 
        print(f"Gagal kirim Telegram: {e}")

def cek_waktu_operasional():
    tz_jkt = pytz.timezone('Asia/Jakarta')
    waktu_sekarang = datetime.now(tz_jkt)
    hari = waktu_sekarang.weekday() 
    jam_menit = waktu_sekarang.strftime("%H:%M")
    
    if hari <= 4 and ("08:30" <= jam_menit <= "16:00"):
        return True
    return False

def ambil_semua_saham_idx():
    try:
        url = "https://raw.githubusercontent.com/luthfiahans/indonesia-stock-exchange-data/main/data/tickers.json"
        res = requests.get(url, timeout=10).json()
        return [f"{saham['ticker']}.JK" for saham in res if saham['ticker'] != "CIMB"]
    except Exception:
        return ["GOTO.JK", "BUKA.JK", "BRIS.JK", "ELSA.JK", "PGAS.JK", "ADRO.JK", "BBRI.JK", "TLKM.JK", "SIDO.JK", "BVIC.JK", "TPIA.JK"]

def periksa_dan_kawal_saham(ticker):
    try:
        saham = yf.Ticker(ticker)
        hist_harian = saham.history(period="2mo")
        if hist_harian.empty or len(hist_harian) < 20: 
            return None
            
        harga_sekarang = hist_harian['Close'].iloc[-1]
        kode_saham = ticker.replace(".JK", "")
        link_stockbit = f"https://stockbit.com/symbol/{kode_saham}"

        # 🎯 FITUR 1: KAWAL PORTOFOLIO AKTIF
        if ticker in PORTFOLIO:
            hist_5m = saham.history(period="1d", interval="5m")
            if not hist_5m.empty and len(hist_5m) >= 2:
                perubahan_hari_ini = ((harga_sekarang - hist_5m['Close'].iloc[-2]) / hist_5m['Close'].iloc[-2]) * 100
                if perubahan_hari_ini < -3.0:
                    kirim_telegram(f"⚠️ *ALARM PORTOFOLIO: {kode_saham}*\nDrop mendadak {perubahan_hari_ini:.2f}%!\nHarga: Rp {int(harga_sekarang):,}\n🔗 [Cek Posisi]({link_stockbit})")

        # 📊 FITUR 2: SCREENER MOMENTUM (ZONA KETAT 3-4%)
        ma20 = hist_harian['Close'].rolling(window=20).mean().iloc[-1]
        market_cap = saham.info.get('marketCap', 0)
        
        volume_harian = hist_harian['Volume'].iloc[-1]
        value_harian_rupiah = volume_harian * harga_sekarang
        
        rule_harga_ma20 = harga_sekarang > ma20
        rule_market_cap = market_cap > 1000000000000
        rule_harga_max = harga_sekarang < 2500
        rule_value = value_harian_rupiah > 1000000000

        if rule_harga_ma20 and rule_market_cap and rule_harga_max and rule_value:
            jarak_ma20_pct = ((harga_sekarang - ma20) / ma20) * 100
            
            if 3.0 <= jarak_ma20_pct <= 4.0:
                hist_5m = saham.history(period="1d", interval="5m")
                if len(hist_5m) < 4: 
                    return None
                    
                volume_sekarang = hist_5m['Volume'].iloc[-1]
                volume_ma15 = hist_5m['Volume'].iloc[-4:-1].mean()
                if volume_ma15 == 0: 
                    return None
                    
                rasio_volume = (volume_sekarang / volume_ma15) * 100
                perubahan_harga_5m = ((harga_sekarang - hist_5m['Close'].iloc[-2]) / hist_5m['Close'].iloc[-2]) * 100
                
                if rasio_volume > 200 and perubahan_harga_5m > 0:
                    entry_price = int(harga_sekarang)
                    stop_loss = int(entry_price * 0.97)
                    take_profit = int(entry_price * 1.03)
                    
                    max_lot = int(CASH_BALANCE / (entry_price * 100))
                    
                    return {
                        "ticker": kode_saham,
                        "rasio_vol": rasio_volume,
                        "jarak_ma20": jarak_ma20_pct,
                        "pesan": (
                            f"🔥 *STRONG MOMENTUM: {kode_saham}*\n"
                            f"Zona Ideal: {jarak_ma20_pct:.2f}% di atas MA20\n\n"
                            f"📍 *Target Entry (All-In):* Rp {entry_price:,}\n"
                            f"🛡️ *Stop Loss (SL):* Rp {stop_loss:,} _(-3%)_\n"
                            f"🎯 *Target Profit (TP):* Rp {take_profit:,} _(+3%)_\n\n"
                            f"🛒 *Size (Sisa Modal):* *{max_lot} Lot*\n"
                            f"📊 Lonjakan Vol 5M: {rasio_volume:.1f}%\n"
                            f"🔗 [Hajar di Stockbit]({link_stockbit})"
                        )
                    }
    except Exception: 
        return None
    return None

def jalankan_radar_portofolio():
    print("🚀 Memulai Pemindaian Kilat Saham...")
    tickers = ambil_semua_saham_idx()
    kandidat_saham = []
    
    with ThreadPoolExecutor(max_workers=20) as executor:
        tugas = {executor.submit(periksa_dan_kawal_saham, ticker): ticker for ticker in tickers}
        for future in as_completed(tugas):
            hasil = future.result()
            if hasil and isinstance(hasil, dict):
                kandidat_saham.append(hasil)
                
    kandidat_saham = sorted(kandidat_saham, key=lambda x: x['rasio_vol'], reverse=True)[:3]
    
    for saham_terpilih in kandidat_saham:
        kirim_telegram(saham_terpilih['pesan'])
        time.sleep(0.5)

if __name__ == "__main__":
    kirim_telegram("🤖 *IDX Radar V5.1 (Deployed to Cloud)*\n"
                   "Status: Aktif 24/7 di Cloud Server.\n"
                   "Siklus: Scan tiap 5 menit pada jam operasional bursa.")
    while True:
        if cek_waktu_operasional():
            jalankan_radar_portofolio()
            time.sleep(300)
        else:
            time.sleep(60)
