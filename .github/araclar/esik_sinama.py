"""Eşik sınaması (6 Ara, kullanıcı kararı: alarm eşiklerine refleks — önce geçmişte sına, sonra gölge dönem).

Ne yapar: Radarın TL stresi alarmlarından geçmişi uzun olan ikisini yıllar boyunca yeniden oynatır ve
"sabit eşik" ile "olağan dışılık eşiği" (son bir/iki yılın olağan hareketine göre) yöntemlerini karşılaştırır:
  1) Dolar/TL 20 iş günü değişimi  — sabit: ≥ +%4
  2) Brüt döviz rezervi 4 hafta değişimi — sabit: ≤ −%5
Ölçü: bilinen TL stres dönemlerinden kaçını yakaladı, ne kadar erken, kriz dışında kaç kez boşuna çaldı.

Kişisel veri yok, yalnız herkese açık piyasa verisi. Çıktı: output/esik_sinama.md (okunur) + .json.
Çalıştırma: GitHub → Actions → "Eşik sınaması" → Run workflow (EVDS_API_KEY sırrı gerekir).
Radarın kendisine dokunmaz; kararlar hâlâ sabit eşiklerle verilir.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

# Elle seçilmiş, iyi bilinen TL stres dönemleri (başlangıç, bitiş, ad). Pencere: dönemden 30 gün öncesi dahil.
STRES_DONEMLERI = [
    ("2018-07-15", "2018-09-30", "Ağustos 2018 kur krizi"),
    ("2020-07-15", "2020-11-15", "2020 sonbaharı rezerv erimesi ve kur kayması"),
    ("2021-09-23", "2021-12-31", "Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü"),
    ("2023-05-29", "2023-08-31", "Haziran 2023 seçim sonrası kur ayarlaması"),
    ("2025-03-19", "2025-05-15", "Mart 2025 şoku"),
]
ONCEDEN_GUN = 30          # dönem başlangıcından bu kadar önceki alarm "erken uyarı" sayılır
BIRLESTIR_GUN = 15        # aralarında bu kadar günden az boşluk olan alarm günleri tek olay sayılır


def temizle_kur(s):
    """Yahoo TRY=X'te ara sıra tek günlük saçma baskılar olur: 5 günlük kayan medyandan %8'den fazla sapan gözlem atılır."""
    s = s.dropna().astype(float)
    s = s[s > 0]
    med = s.rolling(5, center=True, min_periods=3).median()
    return s[(s / med - 1).abs() <= 0.08]


def degisim_pct(s, n):
    return (s / s.shift(n) - 1) * 100


def olagan_disi_esik(deg, pencere, k, yon, min_gozlem=None):
    """Her gün için eşik = önceki 'pencere' gözlemin medyanı ± k × sağlam oynaklık (1,4826 × MAD).
    shift(1): bugünün değeri kendi eşiğini etkilemez (geleceği görmeden)."""
    min_gozlem = min_gozlem or max(20, pencere // 2)
    gecmis = deg.shift(1).rolling(pencere, min_periods=min_gozlem)
    med = gecmis.median()
    mad = gecmis.apply(lambda x: np.median(np.abs(x - np.median(x))), raw=True) * 1.4826
    return med + k * mad if yon == "yukari" else med - k * mad


def olaylar(alarm, birlestir_gun=BIRLESTIR_GUN):
    """True günleri olaylara böler: [(başlangıç, bitiş, gün_sayısı)]."""
    gunler = list(alarm[alarm.fillna(False).astype(bool)].index)
    out = []
    for g in gunler:
        if out and (g - out[-1][1]).days <= birlestir_gun:
            out[-1] = (out[-1][0], g, out[-1][2] + 1)
        else:
            out.append((g, g, 1))
    return out


def degerlendir(alarm, donemler=STRES_DONEMLERI, onceden_gun=ONCEDEN_GUN):
    """Olayları stres dönemleriyle eşleştirir. Bir olay, dönem penceresiyle [baş−onceden, bitiş] çakışırsa isabet."""
    ol = olaylar(alarm)
    veri_bas, veri_son = (alarm.index.min(), alarm.index.max()) if len(alarm) else (None, None)
    donem_sonuc, isabetli = [], set()
    for bas, bit, ad in donemler:
        b, e = pd.Timestamp(bas), pd.Timestamp(bit)
        if veri_bas is None or e < veri_bas or b > veri_son:
            donem_sonuc.append({"donem": ad, "durum": "veri yok"})
            continue
        pb = b - timedelta(days=onceden_gun)
        es = [i for i, (ob, oe, _) in enumerate(ol) if ob <= e and oe >= pb]
        isabetli.update(es)
        if es:
            ilk = ol[es[0]][0]
            donem_sonuc.append({"donem": ad, "durum": "yakaladı", "ilk_alarm": ilk.strftime("%Y-%m-%d"),
                                "baslangica_gore_gun": int((ilk - b).days)})
        else:
            donem_sonuc.append({"donem": ad, "durum": "kaçırdı"})
    yanlis = [ol[i] for i in range(len(ol)) if i not in isabetli]
    yil = max((veri_son - veri_bas).days / 365.25, 0.1) if veri_bas is not None else None
    sinanan = [d for d in donem_sonuc if d["durum"] != "veri yok"]
    return {
        "yakalanan": sum(d["durum"] == "yakaladı" for d in sinanan), "sinanan_donem": len(sinanan),
        "ortalama_gecikme_gun": (round(float(np.mean([d["baslangica_gore_gun"] for d in sinanan if d["durum"] == "yakaladı"])), 1)
                               if any(d["durum"] == "yakaladı" for d in sinanan) else None),
        "kriz_disi_alarm": len(yanlis),
        "kriz_disi_yillik": round(len(yanlis) / yil, 2) if yil else None,
        "kriz_disi_ornek": [ob.strftime("%Y-%m-%d") for ob, _, _ in yanlis[-6:]],
        "alarm_gunu": int(alarm.fillna(False).astype(bool).sum()),
        "donemler": donem_sonuc,
    }


def sina(deg, sabit_esik, yon, pencere, k_listesi):
    """Sabit eşik + birkaç k değeri için olağan dışılık eşiği; her biri için değerlendirme ve bugünkü durum."""
    deg = deg.dropna()
    sonuc = {}
    sabit = deg >= sabit_esik if yon == "yukari" else deg <= sabit_esik
    sonuc["sabit"] = {"tanim": f"{'≥' if yon == 'yukari' else '≤'} {sabit_esik:+g}%", **degerlendir(sabit),
                      "bugun_alarm": bool(sabit.iloc[-1]), "bugun_esik": sabit_esik}
    for k in k_listesi:
        esik = olagan_disi_esik(deg, pencere, k, yon)
        al = (deg >= esik) if yon == "yukari" else (deg <= esik)
        al = al & esik.notna()
        sonuc[f"olagan_disi_k{k:g}"] = {"tanim": f"son {pencere} gözlemin olağanı {'+' if yon == 'yukari' else '−'} {k:g} × oynaklık",
                                        **degerlendir(al), "bugun_alarm": bool(al.iloc[-1]),
                                        "bugun_esik": round(float(esik.iloc[-1]), 2) if pd.notna(esik.iloc[-1]) else None}
    sonuc["_bugun_deger"] = round(float(deg.iloc[-1]), 2)
    sonuc["_bugun_tarih"] = deg.index[-1].strftime("%Y-%m-%d")
    sonuc["_veri"] = f"{deg.index[0]:%Y-%m-%d} → {deg.index[-1]:%Y-%m-%d} ({len(deg)} gözlem)"
    return sonuc


def rapor_md(S, uretim):
    L = [f"# Eşik sınaması — {uretim}", "",
         "Radarın iki TL stresi alarmı yıllar boyunca yeniden oynatıldı. **Sabit eşik** (bugün kullanılan) ile "
         "**olağan dışılık eşiği** (son bir/iki yılın olağan hareketine göre kendiliğinden ayarlanan) karşılaştırılıyor.",
         "Bir alarm, stres döneminden en fazla 30 gün önce ya da dönem içinde çaldıysa **yakaladı** sayılır. "
         "Dönem dışındaki alarmlar **boşuna alarm**dır. Stres dönemleri elle seçildi: "
         + "; ".join(f"{a} ({b[:7]})" for b, _, a in STRES_DONEMLERI) + ".", ""]
    for ad, baslik in (("kur20", "Dolar/TL — 20 iş günü değişimi"), ("rezerv4", "Brüt döviz rezervi — 4 haftalık değişim")):
        s = S.get(ad)
        L += [f"## {baslik}", ""]
        if not isinstance(s, dict) or "hata" in s:
            L += [f"Veri alınamadı: {(s or {}).get('hata')}", ""]
            continue
        L += [f"Veri: {s['_veri']} · bugün: **{s['_bugun_deger']:+.2f}%** ({s['_bugun_tarih']})", "",
              "| Yöntem | Eşik (bugün) | Yakalanan dönem | İlk alarm, dönem başına göre (gün; eksi = önce) | Boşuna alarm (toplam / yılda) | Bugün alarm? |",
              "|---|---|---|---|---|---|"]
        for y, v in s.items():
            if y.startswith("_"):
                continue
            L.append(f"| {v['tanim']} | {v['bugun_esik']} | {v['yakalanan']}/{v['sinanan_donem']} | "
                     f"{v['ortalama_gecikme_gun'] if v['ortalama_gecikme_gun'] is not None else '—'} | "
                     f"{v['kriz_disi_alarm']} / {v['kriz_disi_yillik']} | {'EVET' if v['bugun_alarm'] else 'hayır'} |")
        L += ["", "Dönem ayrıntısı:", ""]
        for y, v in s.items():
            if y.startswith("_"):
                continue
            L.append(f"- **{v['tanim']}**: " + "; ".join(
                f"{d['donem']} → {d['durum']}" + (f" ({d['ilk_alarm']}, başlangıca göre {d['baslangica_gore_gun']:+d} gün)" if d.get("ilk_alarm") else "")
                for d in v["donemler"]) + (f" · son boşuna alarmlar: {', '.join(v['kriz_disi_ornek'])}" if v["kriz_disi_ornek"] else ""))
        L.append("")
    return "\n".join(L)


def veri_kur():
    import yfinance as yf
    df = yf.download("TRY=X", period="max", interval="1d", progress=False, auto_adjust=False)
    c = df["Close"]
    c = c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c
    c.index = pd.to_datetime(c.index).tz_localize(None)
    return temizle_kur(c)


def veri_rezerv():
    try:                                   # 2 Ara: tradingview-screener PyPI'dan kalktı; borsapy açılırken ister → boş modül
        import tradingview_screener  # noqa: F401
    except Exception:
        import types
        sys.modules["tradingview_screener"] = types.SimpleNamespace(Query=None, col=None)
    import borsapy as bp
    son_hata = None
    for bas in ("2006-01-01", "2012-01-01", "2016-01-01"):      # uzun aralık reddedilirse daha kısasıyla dene
        try:
            df = bp.evds_series("TP.AB.N07", start=bas, frequency="weekly")
            break
        except Exception as e:
            son_hata = e
    else:
        raise son_hata
    df = df.to_frame() if isinstance(df, pd.Series) else df
    if not isinstance(df.index, pd.DatetimeIndex):                # radarın to_dt_index'i ile aynı mantık
        for c in df.columns:
            if str(c).lower() in ("date", "tarih", "datetime", "timestamp", "time"):
                df = df.set_index(c)
                break
        df.index = pd.to_datetime(df.index, errors="coerce")
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    sayi = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not sayi:
        raise ValueError(f"rezerv: sayısal sütun yok {list(df.columns)[:5]}")
    s = df[sayi[0]].dropna()
    return s[s.index.notna()].sort_index()


def main():
    uretim = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    S = {}
    try:
        kur = veri_kur()
        S["kur20"] = sina(degisim_pct(kur, 20), 4.0, "yukari", 252, [2.0, 2.5, 3.0])
    except Exception as e:
        S["kur20"] = {"hata": f"{type(e).__name__}: {str(e)[:200]}"}
    try:
        rez = veri_rezerv()
        S["rezerv4"] = sina(degisim_pct(rez, 4), -5.0, "asagi", 104, [2.0, 2.5, 3.0])
    except Exception as e:
        S["rezerv4"] = {"hata": f"{type(e).__name__}: {str(e)[:200]}"}
    for anahtar in ("EVDS_API_KEY",):                 # sır hata metnine sızmasın
        v = os.environ.get(anahtar)
        if v:
            for s in S.values():
                if isinstance(s, dict) and "hata" in s:
                    s["hata"] = s["hata"].replace(v, "***")
    os.makedirs("output", exist_ok=True)
    json.dump({"uretim": uretim, "sonuc": S}, open("output/esik_sinama.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open("output/esik_sinama.md", "w", encoding="utf-8").write(rapor_md(S, uretim))
    print(open("output/esik_sinama.md", encoding="utf-8").read())
    return 0 if all("hata" not in (s or {}) for s in S.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
