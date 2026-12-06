"""6 Ara: araclar/esik_sinama.py birim testleri — ağsız, sentetik veriyle.
Çalıştır: python tests/test_esik_sinama.py"""
import os
import sys

import numpy as np
import pandas as pd

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "araclar"))
import esik_sinama as es  # noqa: E402


def sentetik_kur():
    """2015–2026: ayda ~%1,5 kayma + küçük gürültü; 2018-08 ve 2021-11'de sert sıçrama (kriz), 2016-07'de kriz dışı sıçrama."""
    rng = np.random.default_rng(7)
    gun = pd.bdate_range("2015-01-01", "2026-12-04")
    getiri = np.full(len(gun), 0.015 / 21) + rng.normal(0, 0.001, len(gun))
    s = pd.Series(getiri, index=gun)
    for bas, n, toplam in (("2018-08-06", 10, 0.30), ("2021-11-15", 15, 0.35), ("2016-07-18", 8, 0.10)):
        i = s.index.get_indexer([pd.Timestamp(bas)], method="bfill")[0]
        s.iloc[i:i + n] += toplam / n
    return 5 * np.exp(s.cumsum())


def main():
    sonuc = []
    kur = sentetik_kur()
    d20 = es.degisim_pct(kur, 20)

    # 1) olay birleştirme
    idx = pd.to_datetime(["2020-01-01", "2020-01-05", "2020-01-30", "2020-03-01"])
    ol = es.olaylar(pd.Series([True, True, True, True], index=idx))
    sonuc.append((len(ol) == 3 and ol[0][2] == 2, "Olaylar: 15 günden yakın alarm günleri tek olay, uzaktakiler ayrı olay sayılır"))

    # 2) geleceği görmeme: son günün değeri kendi eşiğini değiştirmez
    e1 = es.olagan_disi_esik(d20.dropna(), 252, 2.5, "yukari")
    d_boz = d20.dropna().copy()
    d_boz.iloc[-1] = 99.0
    e2 = es.olagan_disi_esik(d_boz, 252, 2.5, "yukari")
    sonuc.append((abs(e1.iloc[-1] - e2.iloc[-1]) < 1e-12, "Olağan dışılık eşiği bugünün değerini kullanmaz (geleceği görmeden hesap)"))

    # 3) uçtan uca: sabit ve olağan dışı ikisi de iki krizi yakalar; kriz dışı sıçrama boşuna alarm sayılır
    S = es.sina(d20, 4.0, "yukari", 252, [2.5])
    sb, od = S["sabit"], S["olagan_disi_k2.5"]
    yak = lambda v, ad: next(d["durum"] for d in v["donemler"] if d["donem"].startswith(ad))
    sonuc.append((yak(sb, "Ağustos 2018") == "yakaladı" and yak(sb, "Eylül–Aralık 2021") == "yakaladı",
                  "Sabit eşik (≥+%4): sentetik 2018 ve 2021 krizlerini yakalar"))
    sonuc.append((yak(od, "Ağustos 2018") == "yakaladı" and yak(od, "Eylül–Aralık 2021") == "yakaladı",
                  "Olağan dışılık eşiği: aynı krizleri yakalar"))
    sonuc.append((yak(sb, "2020 sonbaharı") == "kaçırdı", "Sıçrama olmayan dönem 'kaçırdı' görünür (yalancı isabet yok)"))
    sonuc.append((sb["kriz_disi_alarm"] >= 1 and any(x.startswith("2016-07") for x in sb["kriz_disi_ornek"]),
                  "Kriz dışı sıçrama (2016-07) boşuna alarm olarak sayılır ve tarihiyle listelenir"))
    sonuc.append((sb["sinanan_donem"] == 5 and isinstance(S["_bugun_deger"], float) and S["_bugun_tarih"] == "2026-12-04",
                  "Beş dönemin hepsi sınanır; bugünkü değer ve tarih rapora girer"))

    # 4) veri dışı dönem
    kisa = d20[d20.index >= "2022-01-01"]
    S2 = es.sina(kisa, 4.0, "yukari", 252, [2.5])
    sonuc.append((yak(S2["sabit"], "Ağustos 2018") == "veri yok" and S2["sabit"]["sinanan_donem"] == 2,
                  "Verinin kapsamadığı dönem 'veri yok' sayılır, başarı oranına katılmaz"))

    # 5) aşağı yönlü (rezerv) ve temizleme
    haf = pd.date_range("2012-01-06", "2026-12-04", freq="W-FRI")
    rng = np.random.default_rng(3)
    rez = pd.Series(100 + rng.normal(0, 0.8, len(haf)).cumsum() * 0.2 + 100, index=haf)
    i = rez.index.get_indexer([pd.Timestamp("2025-03-21")], method="bfill")[0]
    rez.iloc[i:] *= 0.85
    S3 = es.sina(es.degisim_pct(rez, 4), -5.0, "asagi", 104, [2.5])
    sonuc.append((yak(S3["sabit"], "Mart 2025") == "yakaladı" and yak(S3["olagan_disi_k2.5"], "Mart 2025") == "yakaladı",
                  "Rezerv (aşağı yönlü): sabit ve olağan dışılık eşiği Mart 2025 erimesini yakalar"))
    kirli = kur.copy()
    kirli.iloc[1000] *= 1.5
    sonuc.append((len(es.temizle_kur(kirli)) == len(kur) - 1, "Kur verisindeki tek günlük saçma baskı (%50 sıçrama) atılır"))

    # 6) rapor
    md = es.rapor_md({"kur20": S, "rezerv4": {"hata": "deneme"}}, "test")
    sonuc.append(("| Yöntem |" in md and "Veri alınamadı: deneme" in md and "Ağustos 2018" in md,
                  "Rapor: tablo yazılır; veri alınamayan gösterge hata metniyle görünür"))

    ok = 0
    for i, (g, ad) in enumerate(sonuc, 1):
        print(f"{'✓ GEÇTİ' if g else '✗ KALDI'} | {i} — {ad}")
        ok += bool(g)
    print(f"\n{ok}/{len(sonuc)} eşik sınaması testi geçti")
    return 0 if ok == len(sonuc) else 1


if __name__ == "__main__":
    sys.exit(main())
