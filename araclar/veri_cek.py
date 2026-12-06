"""Tahmin turu için uzun geçmiş piyasa verisi (6 Ara, kullanıcı isteği: 3-6-9 ay birikim tahmini).

Yalnız HERKESE AÇIK piyasa verisi çeker; kişisel adet/tutar YOK. Çıktı: veri/*.csv + veri/manifest.json.
Her seri ayrı denenir; biri düşerse diğerleri yazılır, manifest'te 'hata' görünür.
Çalıştırma: GitHub → Actions → "Tahmin verisi (aylık)" → Run workflow (ya da her ayın 2'si kendiliğinden).

6 Ara (veri kaynakları kademe 1 ve 3, kullanıcı onayı):
  (b) FRED: FRED_API_KEY varsa resmi API, yoksa/olmazsa fredgraph CSV; ikisi de düşerse yedek: ABD Hazinesi
      (reel faiz, başabaş = nominal − reel) ve New York Fed (fon faizi).
  (g, h) YALNIZ ARŞİV — radara bağlı değil, önce işe yarayıp yaramadıkları sınanacak:
      CFTC COT altın (fon yöneticilerinin net pozisyonu), GLD altın stoku (ton), Fed fon vadelisi (ZQ=F),
      GDELT Türkiye ekonomi haber tonu ve hacmi (birikerek), KAP fon bildirimleri (önce keşif).
"""
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import pandas as pd

KLASOR = "veri"
MANIFEST = {}
BEKLE = 0.0 if os.environ.get("VERI_TEST_HIZLI") else 1.0     # testlerde bekleme yok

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
    "fed_vadeli": ("ZQ=F", "30 günlük Fed fon vadelisi (100 − fiyat = piyasanın beklediği fon faizi) [arşiv]"),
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
    # 6 Ara (e): radardaki yeni TL stresi göstergelerinin geçmişi — tetik yapılmadan önce eşik sınaması için
    "dth_yurtici": ("TP.HPBITABLO4.2", "weekly", "2006-01-01"),
    "net_rezerv": ("TP.AB.N06", "weekly", "2006-01-01"),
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
                time.sleep(BEKLE * 3)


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


UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
HAZINE_URL = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
NYFED_EFFR = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"


def _seri_temizle(s, en_az=30):
    s = pd.to_numeric(s, errors="coerce").dropna()
    s = s[s.index.notna()].sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if len(s) < en_az:
        raise ValueError(f"az gözlem ({len(s)})")
    return s


def _fred_api(seri):
    import requests
    r = requests.get("https://api.stlouisfed.org/fred/series/observations", timeout=(15, 90),
                     params={"series_id": seri, "api_key": os.environ["FRED_API_KEY"], "file_type": "json",
                             "observation_start": "1990-01-01"})
    r.raise_for_status()
    obs = r.json().get("observations") or []
    return _seri_temizle(pd.Series({pd.Timestamp(o["date"]): o.get("value") for o in obs if o.get("date")}), en_az=2)


def _fred_csv(seri, deneme=3):
    import requests
    r, son = None, None
    for k in range(deneme):                                  # 6 Ara: ilk çalışmada üçü de zaman aşımına uğradı → tekrar dene
        try:
            r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": seri},
                             timeout=(15, 90), headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            break
        except Exception as e:
            son, r = e, None
            time.sleep(BEKLE * 5 * (k + 1))
    if r is None:
        raise son
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["tarih", "deger"]
    df["tarih"] = pd.to_datetime(df["tarih"], errors="coerce")
    return _seri_temizle(df.set_index("tarih")["deger"], en_az=2)


def _hazine(tip, sutun, bas_yil):
    """ABD Hazinesi günlük faiz eğrisi CSV'si, yıl yıl. sutun: '10 yr' gibi (boşluk/harf büyüklüğü fark etmez)."""
    import requests
    hedef = sutun.replace(" ", "").lower()
    parca, hata = [], []
    for y in range(bas_yil, datetime.now().year + 1):
        try:
            r = requests.get(HAZINE_URL.format(y=y), params={"type": tip, "field_tdr_date_value": y, "page": "", "_format": "csv"},
                             timeout=(15, 60), headers=UA)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text.lstrip("\ufeff")))
            kol = next((c for c in df.columns if str(c).replace(" ", "").lower() == hedef), None)
            tc = next((c for c in df.columns if str(c).strip().lower() == "date"), None)
            if kol is None or tc is None:
                raise ValueError(f"sütun yok: {list(df.columns)[:8]}")
            parca.append(pd.Series(pd.to_numeric(df[kol], errors="coerce").values,
                                   index=pd.to_datetime(df[tc], format="%m/%d/%Y", errors="coerce")))
        except Exception as e:
            hata.append(f"{y}:{type(e).__name__}")
    if not parca:
        raise ValueError("Hazine verisi alınamadı: " + ", ".join(hata[:5]))
    return _seri_temizle(pd.concat(parca))


_HAZINE_ONBELLEK = {}


def hazine_reel_10y():
    if "reel" not in _HAZINE_ONBELLEK:                 # başabaş hesabı da kullanır → bir kez çekilir
        _HAZINE_ONBELLEK["reel"] = _hazine("daily_treasury_real_yield_curve", "10 yr", 2003)
    return _HAZINE_ONBELLEK["reel"]


def hazine_basabas_10y():
    n = _hazine("daily_treasury_yield_curve", "10 yr", 2003)
    r = hazine_reel_10y()
    return _seri_temizle((n - r).dropna())


def nyfed_fon_faizi():
    import requests
    r = requests.get(NYFED_EFFR, params={"startDate": "2000-07-03", "endDate": datetime.now().strftime("%Y-%m-%d")},
                     timeout=(15, 90), headers=UA)
    r.raise_for_status()
    ref = r.json().get("refRates") or []
    return _seri_temizle(pd.Series({pd.Timestamp(x["effectiveDate"]): x.get("percentRate") for x in ref if x.get("effectiveDate")}))


FRED_YEDEK = {"abd_reel_10y": ("hazine:reel_10y", hazine_reel_10y),
              "abd_basabas_10y": ("hazine:nominal_10y-reel_10y", hazine_basabas_10y),
              "fed_faizi": ("nyfed:effr", nyfed_fon_faizi)}


def fred_cek():
    """6 Ara (b): FRED_API_KEY → resmi API; yoksa/olmazsa fredgraph CSV; o da olmazsa Hazine / New York Fed."""
    for ad, (seri, acik) in FRED.items():
        denenen = []
        yollar = ([("fred-api", lambda seri=seri: _fred_api(seri))] if os.environ.get("FRED_API_KEY") else [])
        yollar += [("fred", lambda seri=seri: _fred_csv(seri, 2 if os.environ.get("FRED_API_KEY") else 3)),
                   (FRED_YEDEK[ad][0], FRED_YEDEK[ad][1])]
        for kaynak, fn in yollar:
            try:
                s = fn()
                _kaydet(ad, s.to_frame("deger"), kaynak if ":" in kaynak else f"{kaynak}:{seri}", acik)
                if denenen:
                    MANIFEST[ad]["onceki_denemeler"] = denenen
                break
            except Exception as e:
                denenen.append(f"{kaynak}: {type(e).__name__}: {str(e)[:120]}")
        else:
            _hata(ad, f"fred:{seri}", ValueError(" | ".join(denenen)))


# ---- 6 Ara (g, h): ARŞİV kaynakları — radara bağlı değil -------------------------------------------------------------
COT_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"     # CFTC ayrıştırılmış rapor (yalnız vadeli)
GLD_URL = "https://www.spdrgoldshares.com/assets/dynamic/GLD/GLD_US_archive_EN.csv"
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_SORGU = '(turkey OR turkish) (lira OR inflation OR economy OR "central bank")'
KAP_FON_LISTE = "https://www.kap.org.tr/tr/YatirimFonlari/YF"
KAP_BILDIRIM = "https://www.kap.org.tr/tr/bildirim-sorgu-sonuc"


def cot_altin():
    import requests
    r = requests.get(COT_URL, timeout=(15, 90), headers=UA, params={
        "cftc_contract_market_code": "088691", "$order": "report_date_as_yyyy_mm_dd", "$limit": 5000,
        "$select": "report_date_as_yyyy_mm_dd,open_interest_all,m_money_positions_long_all,m_money_positions_short_all"})
    r.raise_for_status()
    df = pd.DataFrame(r.json())
    if df.empty:
        raise ValueError("boş yanıt")
    df.index = pd.to_datetime(df["report_date_as_yyyy_mm_dd"], errors="coerce")
    out = pd.DataFrame({"acik_pozisyon": pd.to_numeric(df["open_interest_all"], errors="coerce"),
                        "fon_uzun": pd.to_numeric(df["m_money_positions_long_all"], errors="coerce"),
                        "fon_kisa": pd.to_numeric(df["m_money_positions_short_all"], errors="coerce")}).dropna()
    out["fon_net"] = out["fon_uzun"] - out["fon_kisa"]
    out["fon_net_pay_pct"] = (out["fon_net"] / out["acik_pozisyon"] * 100).round(2)
    if len(out) < 50:
        raise ValueError(f"az gözlem ({len(out)})")
    _kaydet("cot_altin", out, "cftc:72hh-3qpy:088691", "COT altın (COMEX): fon yöneticilerinin uzun/kısa/net pozisyonu [arşiv]")


ONS_TON = 32150.7466                   # 1 metrik ton = 32.150,75 troy ons


def _gld_metin_coz(metin):
    """6 Ara: GLD arşivi CSV yerine PDF geldi. PDF metninde her tarihten sonraki sayılar bir kayıt sayılır;
    'ons' (≥1 milyon) ile 'ton' (ons ÷ 32.150,75, %0,5 içinde) eşleşen çift bulunursa ton alınır (kendini doğrulayan okuma)."""
    tarih_re = re.compile(r"\b(\d{1,2}-[A-Za-z]{3}-\d{2,4})\b")
    parca = tarih_re.split(str(metin))
    kayit = {}
    for k in range(1, len(parca) - 1, 2):
        t = pd.to_datetime(parca[k], format="%d-%b-%Y", errors="coerce")
        if pd.isna(t):
            t = pd.to_datetime(parca[k], format="%d-%b-%y", errors="coerce")
        if pd.isna(t):
            continue
        sayilar = [float(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+", parca[k + 1])]
        onslar = [x for x in sayilar if x >= 1e6]
        for ons in onslar:
            ton = next((x for x in sayilar if 100 <= x <= 5000 and abs(x - ons / ONS_TON) <= x * 0.005), None)
            if ton is not None:
                kayit[t] = ton
                break
    return pd.Series(kayit, dtype=float).sort_index()


def gld_stok():
    import requests
    r = requests.get(GLD_URL, timeout=(15, 90), headers=UA)
    r.raise_for_status()
    icerik = r.content or b""
    if icerik[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("arşiv PDF olarak geliyor ama pypdf kurulu değil")
        metin = "\n".join((sy.extract_text() or "") for sy in PdfReader(io.BytesIO(icerik)).pages)
        s = _gld_metin_coz(metin)
        if len(s) < 100:
            open(os.path.join(KLASOR, "gld_tani.txt"), "w", encoding="utf-8").write(metin[:3000])
            raise ValueError(f"GLD PDF'inden {len(s)} gün okunabildi (tanı: veri/gld_tani.txt, {len(metin)} karakter)")
        _kaydet("gld_ton", s.to_frame("ton"), "spdr:GLD_US_archive(pdf)", "GLD altın fonunun elindeki altın (ton) [arşiv]")
        return
    satirlar = r.text.lstrip("﻿").splitlines()
    bas = next((i for i, x in enumerate(satirlar[:60]) if "date" in x.lower() and "tonnes" in x.lower()), None)
    if bas is None:
        raise ValueError(f"başlık satırı yok (ilk satır: {satirlar[0][:80] if satirlar else ''!r})")
    df = pd.read_csv(io.StringIO("\n".join(satirlar[bas:])), skipinitialspace=True)
    tc = next(c for c in df.columns if str(c).strip().lower() == "date")
    kc = next(c for c in df.columns if "tonnes" in str(c).lower())
    idx = pd.to_datetime(df[tc].astype(str).str.strip(), format="%d-%b-%Y", errors="coerce")
    if idx.isna().mean() > 0.5:                         # biçim değişmişse genel okuma (gün önce)
        idx = pd.to_datetime(df[tc].astype(str).str.strip(), dayfirst=True, errors="coerce")
    ton = pd.to_numeric(df[kc].astype(str).str.replace(",", "").str.strip(), errors="coerce")
    s = _seri_temizle(pd.Series(ton.values, index=idx), en_az=100)
    _kaydet("gld_ton", s.to_frame("ton"), "spdr:GLD_US_archive", "GLD altın fonunun elindeki altın (ton) [arşiv]")


def _gdelt(mod, **ek):
    """6 Ara: ilk gerçek çalışmada 429 (çok istek) → bekleyip 3 kez daha dener."""
    import requests
    for k in range(4):
        r = requests.get(GDELT_URL, timeout=(15, 90), headers=UA,
                         params={"query": GDELT_SORGU, "mode": mod, "format": "json", **ek})
        if r.status_code != 429:
            break
        time.sleep(BEKLE * 20 * (k + 1))
    r.raise_for_status()
    try:
        tl = (r.json().get("timeline") or [])
    except ValueError:
        raise ValueError(f"JSON değil: {r.text[:120]!r}")
    if not tl:
        raise ValueError(f"zaman serisi yok: {r.text[:120]!r}")
    kayit = {}
    for x in tl[0].get("data") or []:
        t = pd.to_datetime(str(x.get("date", ""))[:8], format="%Y%m%d", errors="coerce")
        if pd.notna(t):
            kayit[t] = {"deger": x.get("value"), **({"toplam": x.get("norm")} if "norm" in x else {})}
    if not kayit:
        raise ValueError("boş zaman serisi")
    return pd.DataFrame.from_dict(kayit, orient="index").sort_index()


def gdelt_ton():
    """GDELT haber tonu ve hacmi. API yalnız son 3 ayı verir → her ay eskiyle birleştirilir (arşiv birikir)."""
    yol = os.path.join(KLASOR, "gdelt_tr_ekonomi.csv")
    eski = pd.read_csv(yol, index_col=0, parse_dates=True) if os.path.exists(yol) else pd.DataFrame()
    parca = {}
    for ad, mod in (("ton", "timelinetone"), ("hacim", "timelinevolraw")):
        time.sleep(BEKLE * 6)                            # GDELT: 5 sn'de en fazla 1 istek
        df = _gdelt(mod, timespan="3months")
        parca[ad] = df["deger"]
        if ad == "hacim" and "toplam" in df:
            parca["hacim_toplam"] = df["toplam"]
    yeni = pd.DataFrame(parca)
    tum = yeni.combine_first(eski) if not eski.empty else yeni
    tum = tum[[c for c in ("ton", "hacim", "hacim_toplam") if c in tum.columns]]
    _kaydet("gdelt_tr_ekonomi", tum, "gdelt:doc2", f"Türkiye ekonomi haberleri: ortalama ton ve haber sayısı ({GDELT_SORGU}) [arşiv]")


_KAP_FON = re.compile(r'fundOid\\?":\\?"([0-9A-Fa-f]{32})\\?".{0,120}?fundCode\\?":\\?"([A-Z0-9]{2,5})\\?".{0,800}?'
                      r'fundMemberOid\\?":\\?"([0-9A-Fa-f]{32})\\?",\\?"fundMemberTitle\\?":\\?"([^"\\]+)', re.S)
_KAP_BILDIRIM = re.compile(r'publishDate\\?":\\?"([^"\\]+)\\?".*?disclosureIndex\\?":(\d+).*?title\\?":\\?"([^"\\]+)', re.S)


def _kap_bildirimler(requests, params):
    rr = requests.get(KAP_BILDIRIM, params=params, timeout=(15, 60), headers=UA)
    return rr.status_code, _KAP_BILDIRIM.findall(rr.text or "")


def kap_fon_bildirim():
    """KAP bildirimleri. 6 Ara ilk çalışma dersi: fon kodunun yanındaki İLK kimlik kurucu şirketinkiydi (AKU ve BGP aynı
    kimliği aldı → Ak Portföy'ün şirket bildirimleri). Artık fon listesindeki kayıt çözülür: fundOid (fonun kendisi) ve
    fundMemberOid (kurucu). Fon düzeyi bildirimler 'fon', kurucu şirketinkiler 'kurucu' kapsamıyla ayrı yazılır.
    Fon düzeyi sorgu biçimi henüz doğrulanmadı → denenen yollar veri/kap_kesif.json'a yazılır."""
    import requests
    r = requests.get(KAP_FON_LISTE, timeout=(15, 60), headers=UA)
    html = r.text or ""
    fonlar = {}
    for fo, kod, ko, kad in _KAP_FON.findall(html):
        if kod in FONLAR and kod not in fonlar:
            fonlar[kod] = {"fon_oid": fo, "kurucu_oid": ko, "kurucu": kad}
    tani = {"zaman": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "liste_http": r.status_code,
            "liste_uzunluk": len(html), "fonlar": fonlar, "fon_sorgusu": {}, "kurucu_sorgusu": {}}
    satir = []
    for kod, b in fonlar.items():
        for ad, prm in (("member", {"member": b["fon_oid"]}), ("fund", {"fund": b["fon_oid"]})):
            try:
                http, bul = _kap_bildirimler(requests, prm)
            except Exception as e:
                tani["fon_sorgusu"].setdefault(kod, []).append(f"{ad}: {type(e).__name__}")
                continue
            tani["fon_sorgusu"].setdefault(kod, []).append(f"{ad}: HTTP {http}, {len(bul)} bildirim")
            time.sleep(BEKLE)
            if bul:
                satir += [{"tarih": t, "kapsam": "fon", "fon": kod, "kurucu": b["kurucu"], "bildirim_no": int(n), "baslik": bas}
                          for t, n, bas in bul[:60]]
                break
    for ko, kad in {b["kurucu_oid"]: b["kurucu"] for b in fonlar.values()}.items():
        try:
            http, bul = _kap_bildirimler(requests, {"member": ko})
            tani["kurucu_sorgusu"][kad] = f"HTTP {http}, {len(bul)} bildirim"
            satir += [{"tarih": t, "kapsam": "kurucu", "fon": "", "kurucu": kad, "bildirim_no": int(n), "baslik": bas}
                      for t, n, bas in bul[:60]]
        except Exception as e:
            tani["kurucu_sorgusu"][kad] = f"{type(e).__name__}: {str(e)[:80]}"
        time.sleep(BEKLE)
    json.dump(tani, open(os.path.join(KLASOR, "kap_kesif.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not fonlar:
        raise ValueError(f"fon listesinde kayıt çözülemedi (HTTP {r.status_code}, {len(html)} karakter; keşif: veri/kap_kesif.json)")
    if not satir:
        raise ValueError("bildirim okunamadı (keşif: veri/kap_kesif.json)")
    yol = os.path.join(KLASOR, "kap_fon_bildirimleri.csv")
    df = pd.DataFrame(satir)
    if os.path.exists(yol):
        eski = pd.read_csv(yol, dtype={"fon": str}, keep_default_na=False)
        if "kapsam" in eski.columns:                     # 6 Ara öncesi (yanlış etiketli) dosya birleştirilmez
            df = pd.concat([eski, df], ignore_index=True)
    df = df.drop_duplicates(["kapsam", "fon", "kurucu", "bildirim_no"], keep="last")
    df["t"] = pd.to_datetime(df["tarih"], format="%d.%m.%Y %H:%M:%S", errors="coerce")
    df = df.sort_values("t").drop(columns="t")
    df.to_csv(yol, index=False)
    fon_n = int((df["kapsam"] == "fon").sum())
    MANIFEST["kap_fon_bildirimleri"] = {"kaynak": "kap:bildirim-sorgu", "satir": int(len(df)), "sutunlar": list(df.columns),
                                        "aciklama": f"Portföy fonlarımızın ({fon_n}) ve kurucu şirketlerinin "
                                                    f"({len(df) - fon_n}) KAP bildirimleri [arşiv]"}
    if not fon_n:
        MANIFEST["kap_fon_bildirimleri"]["not"] = "fon düzeyi sorgu sonuç vermedi — yalnız kurucu şirket bildirimleri (keşif dosyasına bak)"
    print(f"✓ kap_fon_bildirimleri: {len(df)} satır (fon {fon_n})")


def arsiv_cek():
    for ad, fn in (("cot_altin", cot_altin), ("gld_ton", gld_stok), ("gdelt_tr_ekonomi", gdelt_ton),
                   ("kap_fon_bildirimleri", kap_fon_bildirim)):
        try:
            fn()
        except Exception as e:
            _hata(ad, "arsiv", e)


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
    for adim in (yahoo_cek, evds_cek, fred_cek, fon_cek, gram_doviz_cek, arsiv_cek):
        try:
            adim()
        except Exception as e:
            _hata(adim.__name__, "genel", e)
    gizli = [os.environ.get(k) for k in ("EVDS_API_KEY", "FONOLOJI_KEY", "FRED_API_KEY") if os.environ.get(k)]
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
