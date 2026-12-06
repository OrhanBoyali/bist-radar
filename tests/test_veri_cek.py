"""6 Ara: araclar/veri_cek.py birim testi — ağsız. Sahte yfinance/borsapy/requests modülleriyle çalıştırır:
seriler yazılır, biri düşerse diğerleri etkilenmez, sırlar manifest'e sızmaz, kişisel veri yazılmaz.
Çalıştır: python tests/test_veri_cek.py"""
import json
import os
import subprocess
import sys
import tempfile

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SAHTE_YF = r'''
import pandas as pd, numpy as np
def download(sem, **k):
    if sem == "^VIX":
        raise RuntimeError("yahoo geçici hata")
    i = pd.bdate_range("2020-01-01", "2020-03-31")
    c = np.linspace(10, 20, len(i))
    df = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Adj Close": c, "Volume": 1}, index=i)
    df.columns = pd.MultiIndex.from_product([df.columns, [sem]])
    return df
'''
SAHTE_BP = r'''
import pandas as pd, numpy as np
def evds_series(kod, start=None, frequency=None):
    if kod == "TP.TUKFIY2025.GENEL":
        raise ValueError("SIR123 anahtarı reddedildi")
    i = pd.date_range("2020-01-01", periods=60, freq="D")
    return pd.DataFrame({kod: np.arange(60.0)}, index=i)
class Fund:
    def __init__(self, k): self.k = k
    def history(self, period="1mo"):
        i = pd.bdate_range("2021-01-01", periods=400)
        return pd.DataFrame({"Price": np.linspace(1, 2, 400)}, index=i)
class FX:
    def __init__(self, a): pass
    def history(self, period="1y"):
        i = pd.bdate_range("2021-01-01", periods=100)
        return pd.DataFrame({"Close": np.linspace(1000, 2000, 100)}, index=i)
'''
SAHTE_REQ = r'''
class _R:
    def __init__(self, t): self.text = t
    def raise_for_status(self): pass
def get(url, params=None, timeout=None, headers=None):
    return _R("observation_date,X\n2020-01-01,1.5\n2020-01-02,.\n2020-01-03,1.7\n")
'''


def main():
    mock = tempfile.mkdtemp()
    for ad, icerik in (("yfinance.py", SAHTE_YF), ("borsapy.py", SAHTE_BP), ("requests.py", SAHTE_REQ)):
        open(os.path.join(mock, ad), "w").write(icerik)
    calisma = tempfile.mkdtemp()
    env = dict(os.environ, PYTHONPATH=mock, EVDS_API_KEY="SIR123", FONOLOJI_KEY="FONSIR")
    r = subprocess.run([sys.executable, os.path.join(KOK, "araclar", "veri_cek.py")], cwd=calisma, env=env,
                       capture_output=True, text=True, timeout=120)
    man_yol = os.path.join(calisma, "veri", "manifest.json")
    man_metin = open(man_yol, encoding="utf-8").read() if os.path.exists(man_yol) else ""
    man = json.loads(man_metin)["seriler"] if man_metin else {}
    dosyalar = set(os.listdir(os.path.join(calisma, "veri"))) if os.path.isdir(os.path.join(calisma, "veri")) else set()
    sonuc = [
        (r.returncode == 0, "Betik hatasız biter (bazı seriler düşse de)"),
        ("ons_altin_usd.csv" in dosyalar and man.get("ons_altin_usd", {}).get("satir") == 65,
         "Yahoo serisi CSV olarak yazılır, satır sayısı manifest'te"),
        ("hata" in man.get("vix", {}) and "xu100.csv" in dosyalar, "Bir Yahoo serisi düşerse yalnız o işaretlenir, diğerleri yazılır"),
        ("aofm.csv" in dosyalar and man.get("aofm", {}).get("kaynak") == "evds:TP.APIFON4:daily", "EVDS serisi frekansı açıkça verilerek yazılır"),
        ("SIR123" not in man_metin and "***" in man_metin, "EVDS anahtarı hata metnine sızmaz (*** ile gizlenir)"),
        (man.get("abd_reel_10y", {}).get("satir") == 2, "FRED CSV okunur, eksik gözlem ('.') atılır"),
        (all(f"fon_{k}.csv" in dosyalar for k in ("YLB", "ZBJ", "BGP", "TIE", "AKU")), "Beş fonun fiyat geçmişi yazılır"),
        ("gram_altin_doviz.csv" in dosyalar, "Karşılaştırma için doviz.com gram altın yazılır"),
        (not any(k in man_metin for k in ("adet", "128126", "61544")), "Manifest'te kişisel adet/tutar yok"),
    ]
    ok = 0
    for i, (g, ad) in enumerate(sonuc, 1):
        print(f"{'✓ GEÇTİ' if g else '✗ KALDI'} | {i} — {ad}")
        ok += bool(g)
    if ok != len(sonuc):
        print(r.stdout[-1500:], r.stderr[-1500:])
    print(f"\n{ok}/{len(sonuc)} veri çekme testi geçti")
    return 0 if ok == len(sonuc) else 1


if __name__ == "__main__":
    sys.exit(main())
