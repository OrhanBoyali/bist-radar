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
import json as _j, os
_SAY = {"gdelt": 0}
class _R:
    def __init__(self, t="", veri=None, durum=200, icerik=None):
        self.text, self._v, self.status_code = t, veri, durum
        self.content = icerik if icerik is not None else t.encode("utf-8")
    def raise_for_status(self):
        if self.status_code >= 400: raise RuntimeError(f"HTTP {self.status_code}")
    def json(self):
        if self._v is None: raise ValueError("JSON değil")
        return self._v
def get(url, params=None, timeout=None, headers=None):
    p = params or {}
    if "fred.stlouisfed.org" in url:
        if os.environ.get("VERI_MOCK_FRED_HATA"): raise TimeoutError("fred.stlouisfed.org Read timed out")
        return _R("observation_date,X\n2020-01-01,1.5\n2020-01-02,.\n2020-01-03,1.7\n")
    if "api.stlouisfed.org" in url:
        assert p.get("api_key"), "anahtar yok"
        return _R(veri={"observations": [{"date": "2020-01-0%d" % i, "value": "." if i == 2 else str(1.0 + i / 10)} for i in range(1, 6)]})
    if "home.treasury.gov" in url:
        yil = int(p["field_tdr_date_value"])
        if yil < 2024: return _R("Date,1 Mo\n", durum=200)                 # eski yıllarda sütun yok → atlanır
        reel = "real" in p["type"]
        kol = "10 YR" if reel else "10 Yr"
        satir = "\n".join(f"{m:02d}/{d:02d}/{yil},{(1.8 if reel else 4.1) + d / 100:.2f}" for m in (1, 2) for d in range(1, 29))
        return _R("﻿Date,5 YR,%s\n" % kol + "\n".join(x.replace(",", ",1.0,", 1) for x in satir.splitlines()) + "\n")
    if "newyorkfed" in url:
        return _R(veri={"refRates": [{"effectiveDate": f"2024-03-{d:02d}", "percentRate": 5.33, "type": "EFFR"} for d in range(1, 32)]})
    if "publicreporting.cftc.gov" in url:
        import datetime as _dt
        return _R(veri=[{"report_date_as_yyyy_mm_dd": (_dt.date(2025, 1, 7) + _dt.timedelta(days=7 * i)).isoformat() + "T00:00:00.000",
                         "open_interest_all": "400000", "m_money_positions_long_all": str(150000 + i * 100),
                         "m_money_positions_short_all": "30000"} for i in range(60)])
    if "spdrgoldshares" in url and os.environ.get("VERI_MOCK_GLD_PDF"):
        return _R("", icerik=b"%PDF-1.5 bozuk dosya")
    if "spdrgoldshares" in url:
        on = "SPDR Gold Trust,,\nArchive,,\n"
        bas = "Date,GLD Close,Total Net Asset Value Tonnes in the Trust as at 4.15 p.m. NYT\n"
        import pandas as pd
        gov = "".join(f"{d.strftime('%d-%b-%Y')},200,{('HOLIDAY' if i == 3 else f'{870 + i / 10:,.2f}')}\n"
                      for i, d in enumerate(pd.bdate_range("2024-01-02", periods=150)))
        return _R(on + bas + gov)
    if "gdeltproject" in url:
        _SAY["gdelt"] += 1
        if os.environ.get("VERI_MOCK_GDELT_429") and _SAY["gdelt"] == 1:
            return _R("Too Many Requests", durum=429)
        if p.get("startdatetime"): return _R("Your search must be within the last 3 months.")
        import pandas as pd
        gunler = pd.date_range("2026-09-01", periods=90)
        if p["mode"] == "timelinetone":
            d = [{"date": g.strftime("%Y%m%dT000000Z"), "value": -1.5} for g in gunler]
        else:
            d = [{"date": g.strftime("%Y%m%dT000000Z"), "value": 120, "norm": 90000} for g in gunler]
        return _R(veri={"query_details": {}, "timeline": [{"series": "x", "data": d}]})
    if "kap.org.tr" in url and "YatirimFonlari" in url:
        # 6 Ara: gerçek sayfadaki gömülü kayıt biçimi (kurucu kimliği fon kodundan ÖNCE de geçer — eski hatanın sebebi)
        def kayit(fo, kod, ad, ko, kad):
            return ('\\"umbMemberOid\\":\\"%s\\",\\"umbMemberTitle\\":\\"%s\\",\\"fundOid\\":\\"%s\\",\\"fundId\\":\\"114\\",'
                    '\\"fundCode\\":\\"%s\\",\\"fundName\\":\\"%s\\",\\"fundType\\":\\"YF\\",\\"fundMemberOid\\":\\"%s\\",'
                    '\\"fundMemberTitle\\":\\"%s\\"}' % (ko, kad, fo, kod, ad, ko, kad))
        ak, akad = "4028e4a240e8d16e0140e8f3623d0043", "AK PORTFÖY YÖNETİMİ A.Ş."
        return _R("<html>" + kayit("33E5FED7E65700EAE0530A4A622B2AEA", "AKU", "AK PORTFÖY BIST 30", ak, akad)
                  + kayit("4028328c6cd92f59016d48acaafa5e75", "BGP", "AK PORTFÖY ÜÇÜNCÜ PARA PİYASASI", ak, akad)
                  + kayit("1111111111111111111111111111AAAA", "XXX", "BAŞKA FON", ak, akad) + "</html>")
    if "bildirim-sorgu-sonuc" in url:
        def b(t, n, bas):
            return '\\"publishDate\\":\\"%s\\",\\"disclosureIndex\\":%d,\\"title\\":\\"%s\\" ' % (t, n, bas)
        if p.get("member") == "33E5FED7E65700EAE0530A4A622B2AEA":
            return _R(b("29.11.2026 10:21:18", 1530826, "Fon Sürekli Bilgilendirme Formu") + b("02.12.2026 18:00:01", 1531001, "İzahname Değişikliği"))
        if p.get("fund") == "4028328c6cd92f59016d48acaafa5e75":
            return _R(b("01.12.2026 09:00:00", 1530900, "Fon Portföy Dağılım Raporu"))
        if p.get("member") == "4028e4a240e8d16e0140e8f3623d0043":
            return _R(b("05.11.2026 20:07:00", 1693461, "Finansal Rapor") + b("12.11.2026 11:18:34", 1697515, "Genel Açıklama"))
        return _R("<html>sonuç yok</html>")
    return _R("observation_date,X\n2020-01-01,1.5\n")
'''


def _calistir(mock, ek=None, tohum=None):
    calisma = tempfile.mkdtemp()
    for ad, icerik in (tohum or {}).items():            # önceden birikmiş arşiv (GDELT birleştirme testi)
        os.makedirs(os.path.join(calisma, "veri"), exist_ok=True)
        open(os.path.join(calisma, "veri", ad), "w", encoding="utf-8").write(icerik)
    env = dict(os.environ, PYTHONPATH=mock, EVDS_API_KEY="SIR123", FONOLOJI_KEY="FONSIR", VERI_TEST_HIZLI="1")
    env.update(ek or {})
    r = subprocess.run([sys.executable, os.path.join(KOK, "araclar", "veri_cek.py")], cwd=calisma, env=env,
                       capture_output=True, text=True, timeout=180)
    man_yol = os.path.join(calisma, "veri", "manifest.json")
    man_metin = open(man_yol, encoding="utf-8").read() if os.path.exists(man_yol) else ""
    man = json.loads(man_metin)["seriler"] if man_metin else {}
    dosyalar = set(os.listdir(os.path.join(calisma, "veri"))) if os.path.isdir(os.path.join(calisma, "veri")) else set()
    oku = lambda ad: open(os.path.join(calisma, "veri", ad), encoding="utf-8").read() if ad in dosyalar else ""
    return r, man, man_metin, dosyalar, oku


def main():
    mock = tempfile.mkdtemp()
    for ad, icerik in (("yfinance.py", SAHTE_YF), ("borsapy.py", SAHTE_BP), ("requests.py", SAHTE_REQ)):
        open(os.path.join(mock, ad), "w").write(icerik)
    r, man, man_metin, dosyalar, oku = _calistir(mock, tohum={"gdelt_tr_ekonomi.csv": "tarih,ton,hacim\n2026-05-01,-2.0,80\n2026-05-02,-2.1,81\n",
                                                               "kap_fon_bildirimleri.csv": "tarih,fon,bildirim_no,baslik\n01.01.2026 10:00:00,AKU,999999,eski\n"})
    r2, man2, man_metin2, _, _ = _calistir(mock, {"FRED_API_KEY": "FREDSIR987"})
    r3, man3, _, _, _ = _calistir(mock, {"VERI_MOCK_FRED_HATA": "1"})
    gdelt = oku("gdelt_tr_ekonomi.csv")
    kap = oku("kap_fon_bildirimleri.csv")
    import csv as _csv, io as _io
    _kr = list(_csv.DictReader(_io.StringIO(kap)))
    kap_fon = {}
    for x in _kr:
        if x.get("kapsam") == "fon":
            kap_fon.setdefault(x["fon"], []).append(x["bildirim_no"])
    kap_kurucu = sorted(x["bildirim_no"] for x in _kr if x.get("kapsam") == "kurucu")
    eski_kap_atildi = "999999" not in kap
    r4, man4, _, _, _ = _calistir(mock, {"VERI_MOCK_GLD_PDF": "1", "VERI_MOCK_GDELT_429": "1"})
    _gk = ("import sys, json; sys.path.insert(0, %r); import veri_cek as v\n"
           "m = 'Date GLD Close Ounces Tonnes\\n 03-Dec-2026 372.10 28,122,977.585 874.71 HOLIDAY\\n04-Dec-2026 371.5 1,234 '"
           "'27,971,149.542 870.00 05-Dec-2026 HOLIDAY'\n"
           "s = v._gld_metin_coz(m); print(json.dumps([round(x, 2) for x in s.values]))") % os.path.join(KOK, "araclar")
    try:
        gld_birim = json.loads(subprocess.run([sys.executable, "-c", _gk], capture_output=True, text=True, timeout=60,
                                              env=dict(os.environ, PYTHONPATH=mock)).stdout.strip().splitlines()[-1])
    except Exception:
        gld_birim = None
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
        # --- 6 Ara (b): FRED anahtarı + yedekler ---
        (man2.get("abd_reel_10y", {}).get("kaynak") == "fred-api:DFII10" and man2.get("abd_reel_10y", {}).get("satir") == 4,
         "FRED anahtarı varsa resmi API kullanılır, eksik gözlem atılır"),
        ("FREDSIR987" not in man_metin2, "FRED anahtarı manifest'e sızmaz"),
        (man3.get("abd_reel_10y", {}).get("kaynak") == "hazine:reel_10y" and man3["abd_reel_10y"].get("satir") == 168,
         "FRED düşerse 10 yıllık reel faiz ABD Hazinesi'nden (yıllar birleşir, sütunsuz yıllar atlanır)"),
        (man3.get("abd_basabas_10y", {}).get("kaynak") == "hazine:nominal_10y-reel_10y" and man3["abd_basabas_10y"].get("satir") == 168,
         "FRED düşerse başabaş enflasyon = Hazine nominal − reel"),
        (man3.get("fed_faizi", {}).get("kaynak") == "nyfed:effr" and "onceki_denemeler" in man3.get("fed_faizi", {}),
         "FRED düşerse Fed fon faizi New York Fed'den; denenen yollar manifest'te"),
        (r2.returncode == 0 and r3.returncode == 0, "Anahtarlı ve FRED'siz çalışmalar da hatasız biter"),
        # --- 6 Ara (g, h): arşiv kaynakları ---
        ("cot_altin.csv" in dosyalar and "fon_net" in oku("cot_altin.csv") and man.get("cot_altin", {}).get("satir") == 60,
         "Arşiv: CFTC COT altın net pozisyonu yazılır"),
        ("gld_ton.csv" in dosyalar and man.get("gld_ton", {}).get("satir") == 149,
         "Arşiv: GLD altın stoku (ton) yazılır; tatil satırı atılır, başlık öncesi satırlar atlanır"),
        ("fed_vadeli.csv" in dosyalar, "Arşiv: Fed fon vadelisi (ZQ=F) yazılır"),
        ("hacim" in gdelt.splitlines()[0] and "2026-05-01" in gdelt and man.get("gdelt_tr_ekonomi", {}).get("satir") == 92,
         "Arşiv: GDELT ton/hacim (son 3 ay) yazılır, eski arşivle birleşir"),
        (man4.get("gdelt_tr_ekonomi", {}).get("satir") == 90, "Arşiv: GDELT 'çok istek' (429) verirse bekleyip yeniden dener"),
        (kap_fon.get("AKU") == ["1530826", "1531001"] and kap_fon.get("BGP") == ["1530900"],
         "KAP: bildirimler fonun KENDİ kimliğiyle alınır (kurucunun değil); ikinci sorgu biçimi de denenir"),
        (kap_kurucu == ["1693461", "1697515"] and "XXX" not in kap and "kap_kesif.json" in dosyalar,
         "KAP: kurucu şirket bildirimleri ayrı kapsamla bir kez yazılır, başka fonlar alınmaz"),
        (eski_kap_atildi, "KAP: 6 Ara öncesi yanlış etiketli dosya yenisiyle birleştirilmez"),
        (gld_birim == [874.71, 870.0] and "hata" in man4.get("gld_ton", {}) and r4.returncode == 0,
         "GLD: PDF metninden ton (ons ile doğrulanarak) okunur; bozuk PDF yalnız o seriyi düşürür"),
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
