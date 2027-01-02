"""Sahte borsapy — gerçek API yerine kontrollü veri döndürür."""
import os
import numpy as np, pandas as pd
from datetime import datetime, timedelta
def _bugun():
    """2 Oca 2027: sahte verinin 'bugünü' testin son iş günüyle aynı olsun (yılbaşı + hafta sonunda ikisi ayrışıp testleri bozuyordu)."""
    return pd.Timestamp(os.environ.get("RADAR_MOCK_BUGUN") or pd.Timestamp.today()).normalize()

def _son_is_gunu():
    """Hangi gün çalışırsa çalışsın (hafta sonu, pazartesi) son tamamlanmış iş günü."""
    return (_bugun() - pd.offsets.BDay(1)).date()
def _ohlc(n=300, start=14000, end=13250, seed=1):
    idx = pd.bdate_range(end=_son_is_gunu(), periods=n); n = len(idx)
    rng = np.random.default_rng(seed)
    c = np.linspace(start, end, n) + rng.normal(0, 60, n)
    return pd.DataFrame({"Open": c, "High": c + 80, "Low": c - 80, "Close": c, "Volume": rng.integers(1e6, 2e6, n)}, index=idx)
class Index:
    def __init__(self, s): self.s = s
    def history(self, period="1y"):
        if self.s == "XU100":   # son iki kapanış MA200'ün üstünde olsun → dönüş kapısı teste açık
            import os
            df = _ohlc(); df.iloc[-2:, df.columns.get_loc("Close")] = [13700, 13720]
            if os.environ.get("RADAR_MOCK_PANIK"):      # 17 Eki: panik günü (−%4, 3× hacim) + ertesi gün +%2 dönüş
                df.iloc[-3:, df.columns.get_loc("Close")] = [13000, 12480, 12730]
                df.iloc[-2, df.columns.get_loc("Volume")] = int(df["Volume"].iloc[-22:-2].mean() * 3)
            m = os.environ.get("RADAR_MOCK_HAFTA_PANIK")
            if m:   # 24 Eki: son BİTMİŞ haftada (son cuma ≤ son bar) koruma senaryoları; seviye 12.000 ile test edilir
                # 1: önceki hafta 12.500 (üstte), bu hafta panik günü (−%4,8, 3× hacim) ve kapanış 11.800 → ERTELE
                # 2: aynı ama önceki hafta da 11.950 (altta) → ikinci hafta, SAT
                # 3: panik yok, yavaş düşüş → SAT
                idx = df.index; L = idx[-1]
                cuma = L - pd.Timedelta(days=(L.weekday() - 4) % 7)
                c = np.full(len(idx), 12500.0)
                if m == "2":
                    c[(idx > cuma - pd.Timedelta(days=14)) & (idx <= cuma - pd.Timedelta(days=7))] = 11950.0
                hafta = np.where((idx > cuma - pd.Timedelta(days=7)) & (idx <= cuma))[0]
                yol = [12300, 12150, 12000, 11900, 11800] if m == "3" else [12400, 11800, 11800, 11800, 11800]
                for j, pos in enumerate(hafta):
                    c[pos] = yol[min(j, len(yol) - 1)]
                c[idx > cuma] = 11800.0
                df["Close"] = c; df["Open"] = c; df["High"] = c + 50; df["Low"] = c - 50
                vol = np.full(len(idx), 1_500_000)
                if m != "3":
                    vol[hafta[1]] = 4_500_000
                df["Volume"] = vol
            return df
        return _ohlc(seed=hash(self.s) % 100)
    @property
    def component_symbols(self): return [f"H{i}" for i in range(580 if self.s == "XUTUM" else 30)]   # 2 Ara: XUTUM ~580 üye
class Screener:
    """15 Eki: İş Yatırım tarama ekranı sahtesi — gerçek: add_filter(criteria, min, max, required), run() → criteria_<id> sütunları."""
    def __init__(self): self._f = []
    def add_filter(self, criteria, min=None, max=None, required=False):
        self._f.append(criteria); return self
    def run(self, template=None):
        import os
        if os.environ.get("RADAR_MOCK_TARAMA_HATA"):
            raise RuntimeError("API Error: Failed to screen stocks: timed out")
        semb = [f"H{i}" for i in range(30)] + ["DIGER1", "DIGER2"]
        return pd.DataFrame({"symbol": semb, "name": semb, "criteria_40": [41.0] * len(semb)})
class Ticker:
    def __init__(self, s): self.s = s
    @property
    def fast_info(self): return {"foreign_ratio": 40.0}
def scan(index, cond, limit=800):
    n = 30 if index == "XU030" else 580
    ch = np.r_[np.full(int(n*0.6), 1.0), np.full(n - int(n*0.6), -0.5)]   # %60 yükselen
    return pd.DataFrame({"symbol": range(n), "change_percent": ch})
def _tefas_say(ne):
    """12 Eki: test için TEFAS'a giden her çağrıyı dosyaya yazar (döngü/tekrar sayısı ölçülür)."""
    import os
    f = os.environ.get("RADAR_MOCK_SAYAC")
    if f:
        open(f, "a").write(ne + "\n")
class Fund:
    def __init__(self, c): self.c = c
    def history(self, period="3mo"):
        import os
        _tefas_say("history")
        if os.environ.get("RADAR_MOCK_TEFAS_TIMEOUT"):                 # 12 Eki: TEFAS hiç yanıt vermiyor
            raise ConnectionError("ConnectTimeout: timed out")
        if self.c in (os.environ.get("RADAR_MOCK_FON_HATA") or "").split(","):   # 6 Eki: TEFAS fon geçmişi boş
            raise ValueError("fon geçmişi boş")
        idx = pd.bdate_range(end=_son_is_gunu(), periods=70)
        p = np.linspace(5.0, 5.5, len(idx))
        if self.c == "DLY": p[-1] = 0.0                      # TEST 1: TEFAS sıfır fiyat hatası
        if self.c == "YLB": p[-1] = p[-2] * 1.30              # TEST 2: %30 şüpheli sıçrama
        if self.c == "AKU": p[-1] = p[-2] * 1.05              # TEST: endeks +%0,x iken fon +%5 → takip sapması
        if self.c == "TIE": p = p[:-3]; idx = idx[:-3]        # TEST: 3 iş günü bayat fiyat
        return pd.DataFrame({"Price": p, "FundSize": np.full(len(idx), np.nan), "Investors": np.full(len(idx), np.nan)}, index=idx)
    @property
    def info(self):
        import os
        _tefas_say("info")
        if os.environ.get("RADAR_MOCK_TEFAS_TIMEOUT"):
            raise ConnectionError("Server disconnected without sending a response.")
        size = 1e8 if self.c == "KCK" else 1e9           # KCK: küçük fon senaryosu
        return {"fund_size": size, "investor_count": 1000, "sell_valor": 0, "risk_value": 1}
    @property
    def management_fee(self): return 1.0
class Inflation:
    def latest(self):
        import os
        if os.environ.get("RADAR_MOCK_ENFLASYON_HATA"):           # 24 Ara: TCMB sitesinin sertifikası bozuldu
            raise RuntimeError("APIError: CERTIFICATE_VERIFY_FAILED")
        return {"monthly": 1.84}
def bonds():
    import os
    if os.environ.get("RADAR_MOCK_TAHVIL_HATA"):                  # 14 Eki: doviz.com tablosu okunamadı
        raise RuntimeError("DataNotAvailableError: Bond table not found on page")
    if os.environ.get("RADAR_MOCK_TAHVIL_SACMA"):                 # 14 Eki 14:17: "çalıştı" ama yanlış sütun (2Y=3,29)
        return pd.DataFrame({"maturity": ["2Y", "5Y", "10Y", None], "yield": [3.29, 2.35, 3.01, 4.05], "change_pct": [0.1, 0.2, 0.1, 0.1]})
    return pd.DataFrame({"maturity": ["2Y", "10Y"], "yield": [39.7, 35.1], "change_pct": [0.1, 0.2]})

class _SahteTV:
    """15 Eki: TradingView sağlayıcısı sahtesi — gerçek imza: get_history(symbol, period, interval, start, end, exchange)."""
    def get_history(self, symbol, period="1mo", interval="1d", start=None, end=None, exchange="BIST"):
        import os
        if os.environ.get("RADAR_MOCK_TV_HATA") or exchange != "TVC":
            raise ConnectionError("TradingView error: timed out")
        if symbol not in ("TR02Y", "TR05Y", "TR10Y"):
            raise ValueError("Invalid symbol")
        n = {"5d": 5, "2y": 500}.get(period, 22)
        idx = pd.bdate_range(end=_bugun().date(), periods=n)
        fark = {"TR02Y": 0.0, "TR05Y": -1.0, "TR10Y": -4.0}[symbol]
        kayma = 39.7 - _sahte_verim(idx[-1].date())                 # son iş günü değeri = bonds() sahtesi (doğrulama tutar)
        # 15 Eki: gerçekteki gibi YARIYILLIK verim döndür (doviz.com/arşiv yıllık bileşik) → betik çevirmeli
        yariyil = lambda c: 200.0 * ((1 + c / 100.0) ** 0.5 - 1)
        return pd.DataFrame({"Close": [yariyil(_sahte_verim(d.date()) + kayma + fark) for d in idx]}, index=idx)
_TEST_TV = _SahteTV()
class FX:
    def __init__(self, k): self.k = k
    @property
    def current(self):
        d = {"last": {"USD": 48.83, "EUR": 57.0, "BRENT": 108.0}.get(self.k, 6800.0)}
        import os
        if self.k == "BRENT" and (os.environ.get("RADAR_MOCK_BRENT_GUNICI") or os.environ.get("RADAR_MOCK_BRENT_CELISKI")
                                  or os.environ.get("RADAR_MOCK_BRENT_GECKAPANIS")):
            # 9 Kas: gerçekteki gibi borsapy Brent bir önceki günün kapanışı (Yahoo sahtesinin sondan ikinci barı)
            d["update_time"] = (_bugun() - pd.offsets.BDay(2)).strftime("%Y-%m-%dT00:00:00")
            if os.environ.get("RADAR_MOCK_BRENT_CELISKI"):
                d["last"] = 125.0                                    # aynı gün kapanışında gerçek çelişki
            if os.environ.get("RADAR_MOCK_BRENT_GECKAPANIS"):
                d["last"] = 105.0                                    # 24 Kas: gün içi bir anın fiyatı (kapanış 109,96)
        return d
    def history(self, period="1y"):
        if self.k == "USD":          # 6 Ara: kur geçmişi (doviz.com) — 20 günde ~%0,7 artış, son değer 48,83
            idx = pd.bdate_range(end=_son_is_gunu(), periods=70)
            c = np.linspace(47.2, 48.83, len(idx))
            return pd.DataFrame({"Open": c, "High": c + 0.05, "Low": c - 0.05, "Close": c, "Volume": 0}, index=idx)
        return _ohlc(250, 7500, 6800)
def economic_calendar(**k): return pd.DataFrame({"Date": ["2026-09-24"], "Event": ["test"]})
class EconomicCalendar:
    def events(self, **k): return pd.DataFrame({"Date": ["2026-09-24"], "Event": ["test"]})
def evds_series(code, start=None, frequency=None, period=None):
    if os.environ.get("RADAR_MOCK_EVDS_HATA"):                  # 14 Ara: EVDS'ye bağlanılamayan sabah (SSL zaman aşımı)
        raise ConnectionError("mock: EVDS REST request failed: The handshake operation timed out")
    if code == "TP.DIBS.G2Y":                                    # 7 Eki: gösterge faiz geçmişi
        idx = pd.bdate_range(start=start or "2025-01-01", end=_bugun().date())
        # 3 Kas: TradingView sahtesiyle aynı sabit kayma → son gün bonds()/arşiv (39,7) ile aynı seviyede biter.
        # Eskiden arşivin son günü EVDS serisine göre tarihe bağlı bir sıçrama yaratıyor, bazı günler etkin süre
        # tahminini bozuyordu (testin tarihe bağlı kırılganlığı; fon fiyatı sahtesi aynı dy'yi kullandığı için sonuç değişmez).
        kayma = 39.7 - _sahte_verim(idx[-1].date())
        return pd.DataFrame({code: [_sahte_verim(d.date()) + kayma for d in idx]}, index=idx)
    freq = {"weekly": "W-FRI", "daily": "B"}.get(frequency, "MS")
    idx = pd.date_range(end=_bugun() + (pd.Timestamp.now() - pd.Timestamp.now().normalize()), periods=60, freq=freq); n = len(idx)
    val = {"TP.APIFON4": 37.0, "TP.MKNETHAR.M7": 277.67, "TP.TUKFIY2025.GENEL": None,
           "TP.TRY.MT01": 39.0, "TP.TRY.MT02": 39.5, "TP.PKAUO.PF12": 30.0}.get(code, 100.0)
    if code == "TP.TUKFIY2025.GENEL": v = 100 * (1.0184 ** np.arange(n))
    elif code == "TP.HPBITABLO4.2":       # 6 Ara: yurt içi yerleşik DTH (milyon $), son 4 haftada +6 milyar $
        v = np.r_[np.full(n - 4, 214_000.0), np.linspace(216_000.0, 220_000.0, 4)]
    elif code == "TP.AB.N06": v = np.full(n, 1_371_396_618.0)    # net uluslararası rezerv (bin TL)
    elif code == "TP.DK.USD.S.YTL": v = np.full(n, 48.8)
    elif code == "TP.APIFON4": v = np.r_[np.full(n - 20, 40.0), np.full(20, 37.0)]
    else: v = np.full(n, val)
    return pd.DataFrame({code: v}, index=idx)
class EVDS:
    def series_in_group(self, g):
        return pd.DataFrame({"SERIE_CODE": ["TP.PKAUO.S05.C.U", "TP.PKAUO.PF12"],
                             "SERIE_NAME": ["12 ay sonrası ABD Doları kuru beklentisi", "12 ay sonrası politika faizi beklentisi"]})
    def datagroups(self): return pd.DataFrame()

def _sahte_verim(gun):
    """7 Eki: sahte 2 yıllık gösterge faizi (puan) — EVDS ve Fonoloji sahteleri AYNI yolu kullanır."""
    import math
    return 40.0 + 2.0 * math.sin(gun.toordinal() / 20.0)

def evds_search(term, lang="tr", scope="all"):
    """9 Eki: GERÇEK borsapy 0.11.0 ile aynı imza ve sütunlar (hit_type, CODE, NAME_TR, NAME_EN, DATAGROUP_*, FREQUENCY_STR).
    Eski sahte SERIE_CODE/SERIE_NAME döndürüyordu → canlıda kod hiçbir sonucu okuyamadı ama test geçti (hata #22).
    RADAR_MOCK_EVDS_VERIM_YOK: EVDS'de gösterge seri yok senaryosu (sadece ilgisiz DİBS serileri döner)."""
    import os
    t = str(term).lower()
    def _df(satirlar):
        return pd.DataFrame([{"hit_type": "series", "CODE": c, "NAME_TR": a, "NAME_EN": e, "DATAGROUP_CODE": "bie_test",
                              "DATAGROUP_TR": g, "FREQUENCY_STR": f} for c, a, e, g, f in satirlar])
    if os.environ.get("RADAR_MOCK_EVDS_VERIM_YOK"):
        if "dibs" in t:
            return _df([("TP.MKNETHAR.M2", "1.1.2. DİBS (Kesin Alım)", "1.1.2. GDDS (Outright Purchase)",
                         "Merkez Bankası Net Hareketleri", "HAFTALIK(CUMA)")])
        return pd.DataFrame()
    if "gösterge" in t:
        return _df([("TP.DIBS.G5Y", "5 Yıl Vadeli Gösterge Tahvil Faizi", "5 Year Benchmark Bond Yield", "Gösterge Faizler", "İŞ GÜNÜ"),
                    ("TP.DIBS.G2Y", "2 Yıl Vadeli Gösterge Tahvil Faizi", "2 Year Benchmark Bond Yield", "Gösterge Faizler", "İŞ GÜNÜ")])
    return pd.DataFrame()

def screen_funds(fund_type="YAT", limit=50, **k):
    """Sahte fon evreni — bilinçli senaryolar içerir."""
    import os
    _tefas_say("screen")
    if os.environ.get("RADAR_MOCK_SCREEN_HATA") or os.environ.get("RADAR_MOCK_TEFAS_TIMEOUT"):           # 6 Eki: TEFAS taraması takıldı senaryosu
        raise TimeoutError("API Error: Failed to screen funds: timed out")
    rows = [
        # para piyasası: bizimkiler
        ("YLB", "YAPI KREDİ PORTFÖY PARA PİYASASI FONU", 3.06, 9.8, 46.5),
        ("IJV", "İSTANBUL PORTFÖY PARA PİYASASI FONU", 3.13, 10.0, 47.2),
        ("DLY", "DENİZ PORTFÖY PARA PİYASASI FONU", 3.02, 9.7, 45.9),
        ("ZBJ", "ZİRAAT PORTFÖY BAŞAK PARA PİYASASI FONU", 3.10, 9.9, 47.0),  # 30 Eyl: portföye girdi
        ("ZPX", "ZİRAAT PORTFÖY PARA PİYASASI FONU", 3.30, 10.6, 49.5),        # gerçek aday
        ("KCK", "KÜÇÜK PORTFÖY PARA PİYASASI FONU", 3.35, 10.7, 50.0),         # aday ama küçük
        ("SUS", "ÖRNEK PORTFÖY PARA PİYASASI FONU", 4.20, 12.5, 60.0),         # şüpheli yüksek
        ("TP2", "TERA PORTFÖY PARA PİYASASI FONU", 4.10, 12.4, 60.2),          # tasfiye kurucu
        ("SRB", "XYZ PORTFÖY PARA PİYASASI SERBEST FON", 3.50, 11.0, 52.0),    # nitelikli, gruba girmez
        ("ZSP", "KUVEYT TÜRK PORTFÖY İKİNCİ SEPET HESAP PARA PİYASASI KATILIM FONU", 3.40, 10.5, 62.0),  # TEFAS'ta kapalı
        ("Y1O", "ÖRNEK2 PORTFÖY PARA PİYASASI FONU", 3.20, 10.3, 60.0),       # aylık normal, yıllık aşırı yüksek
        ("BY1", "BÜYÜK1 PORTFÖY PARA PİYASASI FONU", 3.25, 10.5, 49.0),       # 3'ten fazla aday senaryosu
        ("BY2", "BÜYÜK2 PORTFÖY PARA PİYASASI FONU", 3.25, 10.5, 48.8),
        ("BY3", "BÜYÜK3 PORTFÖY PARA PİYASASI FONU", 3.25, 10.5, 48.5),
        ("TKP", "KAPALI PORTFÖY PARA PİYASASI FONU", 3.28, 10.55, 49.2),     # künyede TEFAS'ta kapalı
        ("TGM", "YENİ PORTFÖY PARA PİYASASI FONU", 3.40, 11.1, None),        # 22 Ara: TEFAS'ta işlem görmüyor, 1 yılı dolmamış
        # BIST 30 endeks
        ("TIE", "İŞ PORTFÖY BIST 30 ENDEKSİ HİSSE SENEDİ FONU", -5.02, 2.0, 31.28),
        ("AKU", "AK PORTFÖY BIST 30 ENDEKSİ HİSSE SENEDİ FONU", -3.54, 3.0, 35.68),
        ("GBX", "GARANTİ PORTFÖY BIST 30 ENDEKSİ HİSSE SENEDİ FONU", -3.00, 3.8, 38.0),
        ("DZE", "DENİZ PORTFÖY BIST 100 ENDEKSİ HİSSE SENEDİ FONU", -4.0, 2.5, 33.0),
        ("IDH", "İŞ PORTFÖY BIST 100 DIŞI ŞİRKETLER HİSSE SENEDİ FONU", -8.0, -5.0, 20.0),
    ]
    rows += [(f"F{i:02d}", f"DOLGU PORTFÖY BORÇLANMA ARAÇLARI FONU {i}", 2.5, 8.0, 40.0) for i in range(50)]
    # varlık sınıfı panosu senaryoları (30 Eyl)
    rows += [(f"KV{i}", f"ÖRNEK{i} PORTFÖY KISA VADELİ BORÇLANMA ARAÇLARI FONU", 3.6, 11.0, 45.0) for i in range(3)]  # PPF'yi geçer
    rows += [(f"TF{i}", f"ÖRNEK{i} PORTFÖY TÜFE'YE ENDEKSLİ BORÇLANMA ARAÇLARI FONU", 1.9, 7.0, 38.0) for i in range(3)]
    rows += [(f"EB{i}", f"ÖRNEK{i} PORTFÖY EUROBOND BORÇLANMA ARAÇLARI FONU", 0.4, 2.5, 22.0) for i in range(3)]
    rows += [(f"AL{i}", f"ÖRNEK{i} PORTFÖY ALTIN FONU", -2.0, 4.0, 25.0) for i in range(3)]
    rows += [(f"KS{i}", f"ÖRNEK{i} PORTFÖY KİRA SERTİFİKASI KATILIM FONU", 2.8, 9.5, 41.0) for i in range(3)]
    # 2 Eki paketi: erişilemez özel fon, kamu/özel sektör borçlanma, portföyü tahvil olan isimsiz fon, gizli hisse fonu
    rows += [("OZF", "ÖRNEK PORTFÖY PARA PİYASASI (TL) ÖZEL FON", 3.6, 11.0, 52.0)]
    rows += [(f"KB{i}", f"ÖRNEK{i} PORTFÖY KAMU BORÇLANMA ARAÇLARI FONU", 2.7, 9.6, 44.0) for i in range(3)]
    rows += [(f"OS{i}", f"ÖRNEK{i} PORTFÖY ÖZEL SEKTÖR BORÇLANMA ARAÇLARI FONU", 3.0, 10.3, 48.0) for i in range(3)]
    rows += [("PB1", "SADE PORTFÖY BORÇLANMA ARAÇLARI FONU", 2.7, 9.5, 43.0)]          # portföy: %85 devlet → kamu
    rows += [("KNJ", "KUVEYT TÜRK PORTFÖY ENERJİ KATILIM FONU", -5.3, 10.2, 55.0)]     # portföy: %90 hisse → hisse
    if os.environ.get("RADAR_MOCK_BIZIM_SIFIR"):     # 2 Kas: TEFAS kesintisinde bizim fonun getirisi 0 geldi
        rows = [(c, n, 0.0, 0.0, 0.0) if c == os.environ["RADAR_MOCK_BIZIM_SIFIR"] else (c, n, a1, b1, y1) for c, n, a1, b1, y1 in rows]
    def kat(n):
        if "PARA PİYASASI" in n: return "Para Piyasası Fonu"
        if "HİSSE" in n: return "Hisse Senedi Fonu"
        return "Borçlanma Araçları Fonu"
    return pd.DataFrame([{"fund_code": c, "name": n, "fund_type": kat(n), "return_1m": a, "return_3m": b,
                          "return_1y": y} for c, n, a, b, y in rows])


# 1 Ara: Ziraat eurobond (Türkiye dolar borç risk primi) sahtesi
def eurobonds(currency=None):
    import os
    if os.environ.get("RADAR_MOCK_EUROBOND_HATA"):
        raise ConnectionError("ziraatbank.com.tr erişilemedi")
    rows = [("US900123AA11", 2.0, "USD"), ("US900123BB22", 4.6, "USD"), ("US900123CC33", 5.1, "USD"),
            ("US900123DD44", 5.8, "USD"), ("US900123EE55", 9.0, "USD"), ("XS0000EUR001", 5.0, "EUR")]
    df = pd.DataFrame([{"isin": i, "maturity": _bugun() + pd.Timedelta(days=int(y * 365.25)),
                        "days_to_maturity": int(y * 365.25), "currency": c, "bid_price": 100.0, "bid_yield": 7.1,
                        "ask_price": 100.5, "ask_yield": 6.9} for i, y, c in rows])
    return df[df["currency"] == currency.upper()] if currency else df

class Eurobond:
    def __init__(self, isin):
        self.isin = isin
    def history(self, period=None, start=None, end=None, skip_weekends=True):
        import os
        bas = pd.Timestamp(start) if start else _bugun() - pd.Timedelta(days=30)
        idx = pd.bdate_range(start=bas, end=_son_is_gunu())
        y = np.full(len(idx), 7.0) + {"US900123BB22": -0.05, "US900123CC33": 0.0, "US900123DD44": 0.05}.get(self.isin, 0.2)
        if os.environ.get("RADAR_MOCK_RISK_PRIMI_ARTIS") and len(idx) >= 21:
            y[-21:] = y[-21:] + np.linspace(0, 1.0, 21)        # 20 iş gününde +100 bp
        return pd.DataFrame({"bid_price": 100.0, "bid_yield": y + 0.1, "ask_price": 100.5, "ask_yield": y - 0.1,
                             "days_to_maturity": 1800}, index=pd.DatetimeIndex(idx, name="Date"))
