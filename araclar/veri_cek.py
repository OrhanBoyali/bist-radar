"""Tahmin turu için uzun geçmiş piyasa verisi (6 Ara, kullanıcı isteği: 3-6-9 ay birikim tahmini).

Yalnız HERKESE AÇIK piyasa verisi çeker; kişisel adet/tutar YOK. Çıktı: veri/*.csv + veri/manifest.json.
Her seri ayrı denenir; biri düşerse diğerleri yazılır, manifest'te 'hata' görünür.
Çalıştırma: GitHub → Actions → "Tahmin verisi (tek seferlik)" → Run workflow.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

KLASOR = "veri"
MANIFEST = {}

YAHOO = {   # ad: (sembol, açıklama)
    "ons_altin_usd": ("GC=F", "Altın vadeli (USD/ons)"),
    "usdtry_yahoo": ("TRY=X", "USD/TRY (Yahoo)"),
    "xu100": ("XU100.IS", "BIST 100 (TL)"),
    "xu030": ("XU030.IS", "BIST 30 (TL)"),
    "abd_10y": ("^TNX", "ABD 10 yıllık faiz (×10)"),
    "abd_5y": ("^FVX", "ABD 5 yıllık faiz (×10)"),
    "dolar_endeksi": ("DX-Y.NYB", "Dolar endeksi (DXY)"),
    "vix": ("^VIX", "VIX oynaklık endeksi"),
    "brent": ("BZ=F", "Brent petrol (USD)"),
    "sp500": ("^GSPC", "S&P 500"),
    "eem": ("EEM", "Gelişen piyasalar ETF (USD)"),
    "tur_etf": ("TUR", "MSCI Türkiye ETF (USD)"),
    "gumus_usd": ("SI=F", "Gümüş vadeli (USD/ons)"),
}
EVDS = {    # ad: (kod, frekans, başlangıç)
    "usdtry_tcmb": ("TP.DK.USD.S.YTL", "daily", "2005-01-01"),
    "aofm": ("TP.APIFON4", "daily", "2011-01-01"),
    "mevduat_1ay": ("TP.TRY.MT01", "weekly", "2005-01-01"),
    "mevduat_3ay": ("TP.TRY.MT02", "weekly", "2005-01-01"),
    "brut_rezerv": ("TP.AB.N07", "weekly", "2006-01-01"),
    "tufe_2003": ("TP.FG.J0", "monthly", "2004-01-01"),
    "tufe_2025": ("TP.TUKFIY2025.GENEL", "monthly", "2025-01-01"),
    "pka_12ay_enflasyon": ("TP.ENFBEK.PKA12ENF", "monthly", "2013-01-01"),
}
FRED = {    # ad: (seri, açıklama) — fredgraph CSV, anahtarsız
    "abd_reel_10y": ("DFII10", "ABD 10 yıllık reel faiz (TIPS)"),
    "abd_basabas_10y": ("T10YIE", "ABD 10 yıllık başabaş enflasyon"),
    "fed_faizi": ("DFF", "Fed fon faizi (efektif)"),
}
FONLAR = ["YLB", "ZBJ", "BGP", "TIE", "AKU"]          # TEFAS fon kodları (herkese açık fiyat geçmişi)


def _kaydet(ad, df, kaynak, aciklama):
    df = df.copy()
    df.index = pd.to_datetime(df.index).tz_localize(None) if getattr(df.index, "tz", None) else pd.to_datetime(df.index)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.index.name = "tarih"
    df.to_csv(os.path.join(KLASOR, f"{ad}.csv"), float_format="%.6g")
    MANIFEST[ad] = {"kaynak": kaynak, "aciklama": aciklama, "satir": int(len(df)),
                    "ilk": df.index[0].strftime("%Y-%m-%d"), "son": df.index[-1].strftime("%Y-%m-%d"),
                    "sutunlar": [str(c) for c in df.columns]}
    print(f"✓ {ad}: {len(df)} satır {MANIFEST[ad]['ilk']} → {MANIFEST[ad]['son']}")


def _hata(ad, kaynak, e):
    MANIFEST[ad] = {"kaynak": kaynak, "hata": f"{type(e).__name__}: {str(e)[:200]}"}
    print(f"✗ {ad}: {MANIFEST[ad]['hata']}")


def _sayisal_seri(df):
    df = df.to_frame() if isinstance(df, pd.Series) else df
    if not isinstance(df.index, pd.DatetimeIndex):
        for c in df.columns:
            if str(c).lower() in ("date", "tarih", "datetime", "timestamp", "time"):
                df = df.set_index(c)
                break
        df.index = pd.to_datetime(df.index, errors="coerce")
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    sayi = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not sayi:
        raise ValueError(f"sayısal sütun yok: {list(df.columns)[:6]}")
    s = df[sayi[0]].dropna()
    return s[s.index.notna()].sort_index()


def yahoo_cek():
    import yfinance as yf
    for ad, (sem, acik) in YAHOO.items():
        for deneme in range(3):
            try:
                df = yf.download(sem, period="max", interval="1d", progress=False, auto_adjust=False, threads=False)
                if df is None or df.empty:
                    raise ValueError("boş")
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                kol = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df.columns]
                _kaydet(ad, df[kol].dropna(subset=["Close"]), f"yahoo:{sem}", acik)
                break
            except Exception as e:
                if deneme == 2:
                    _hata(ad, f"yahoo:{sem}", e)
                time.sleep(3)


def evds_cek():
    if not os.environ.get("EVDS_API_KEY"):
        for ad in EVDS:
            MANIFEST[ad] = {"kaynak": "evds", "hata": "EVDS_API_KEY yok"}
        return
    import borsapy as bp
    for ad, (kod, frek, bas) in EVDS.items():
        son = None
        for b in (bas, "2012-01-01", "2018-01-01", "2022-01-01"):
            if b < bas:
                continue
            try:
                s = _sayisal_seri(bp.evds_series(kod, start=b, frequency=frek))
                _kaydet(ad, s.to_frame("deger"), f"evds:{kod}:{frek}", kod)
                son = None
                break
            except Exception as e:
                son = e
        if son is not None:
            _hata(ad, f"evds:{kod}", son)


def fred_cek():
    import io
    import requests
    for ad, (seri, acik) in FRED.items():
        try:
            r, son = None, None
            for deneme in range(3):                          # 6 Ara: ilk çalışmada üçü de zaman aşımına uğradı → tekrar dene
                try:
                    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": seri},
                                     timeout=(15, 90), headers={"User-Agent": "Mozilla/5.0"})
                    r.raise_for_status()
                    break
                except Exception as e:
                    son, r = e, None
                    time.sleep(5 * (deneme + 1))
            if r is None:
                raise son
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = ["tarih", "deger"]
            df["tarih"] = pd.to_datetime(df["tarih"], errors="coerce")
            df["deger"] = pd.to_numeric(df["deger"], errors="coerce")
            df = df.dropna().set_index("tarih")
            _kaydet(ad, df, f"fred:{seri}", acik)
        except Exception as e:
            _hata(ad, f"fred:{seri}", e)


def fon_cek():
    import borsapy as bp
    for kod in FONLAR:
        ad = f"fon_{kod}"
        s, kaynak, son = None, None, None
        for per in ("5y", "3y", "1y"):                       # TEFAS (borsapy) — 5 yıl üst sınır
            try:
                h = bp.Fund(kod).history(period=per)
                s = _sayisal_seri_fiyat(h)
                if len(s) > 30:
                    kaynak = f"tefas:{per}"
                    break
            except Exception as e:
                son = e
        if (s is None or len(s) <= 30) and os.environ.get("FONOLOJI_KEY"):
            import requests
            for per in ("5y", "3y", "1y"):                   # yedek: Fonoloji
                try:
                    r = requests.get(f"https://fonoloji.com/v1/funds/{kod}/history", params={"period": per}, timeout=30,
                                     headers={"X-API-Key": os.environ["FONOLOJI_KEY"]})
                    r.raise_for_status()
                    pts = [p for p in (r.json().get("points") or []) if p.get("price")]
                    s = pd.Series({pd.Timestamp(p["date"]): float(p["price"]) for p in pts}).sort_index()
                    if len(s) > 30:
                        kaynak = f"fonoloji:{per}"
                        break
                except Exception as e:
                    son = e
                time.sleep(1)
        if s is not None and len(s) > 30:
            _kaydet(ad, s.to_frame("fiyat"), kaynak, f"{kod} fon fiyatı")
        else:
            _hata(ad, "tefas/fonoloji", son or ValueError("boş"))


def _sayisal_seri_fiyat(h):
    h = h.to_frame() if isinstance(h, pd.Series) else h.copy()
    if not isinstance(h.index, pd.DatetimeIndex):
        for c in h.columns:
            if str(c).lower() in ("date", "tarih", "datetime"):
                h = h.set_index(c)
                break
        h.index = pd.to_datetime(h.index, errors="coerce")
    pc = next((c for c in h.columns if str(c).lower() in ("price", "fiyat", "close")), None)
    if pc is None:
        pc = [c for c in h.columns if pd.api.types.is_numeric_dtype(h[c])][0]
    s = pd.to_numeric(h[pc], errors="coerce").dropna()
    return s[(s > 0) & s.index.notna()].sort_index()


def gram_doviz_cek():
    """Karşılaştırma için doviz.com gram altın (borsapy) — tahminde ana kaynak ons × kur."""
    import borsapy as bp
    try:
        h = bp.FX("gram-altin").history(period="max")
        s = _sayisal_seri_fiyat(h)
        _kaydet("gram_altin_doviz", s.to_frame("fiyat"), "borsapy:doviz.com", "Gram altın (doviz.com)")
    except Exception as e:
        _hata("gram_altin_doviz", "borsapy:doviz.com", e)


def main():
    os.makedirs(KLASOR, exist_ok=True)
    try:                                   # 2 Ara: tradingview-screener PyPI'dan kalktı → borsapy için boş modül
        import tradingview_screener  # noqa: F401
    except Exception:
        import types
        sys.modules["tradingview_screener"] = types.SimpleNamespace(Query=None, col=None)
    for adim in (yahoo_cek, evds_cek, fred_cek, fon_cek, gram_doviz_cek):
        try:
            adim()
        except Exception as e:
            _hata(adim.__name__, "genel", e)
    gizli = [os.environ.get(k) for k in ("EVDS_API_KEY", "FONOLOJI_KEY") if os.environ.get(k)]
    metin = json.dumps({"uretim": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "seriler": MANIFEST},
                       ensure_ascii=False, indent=1)
    for g in gizli:                         # sırlar hata metnine sızmasın
        metin = metin.replace(g, "***")
    open(os.path.join(KLASOR, "manifest.json"), "w", encoding="utf-8").write(metin)
    basarili = sum("hata" not in v for v in MANIFEST.values())
    print(f"\n{basarili}/{len(MANIFEST)} seri yazıldı")
    return 0 if basarili else 1


if __name__ == "__main__":
    sys.exit(main())
