#!/usr/bin/env python3
"""
BIST RADAR — TEST DÜZENEĞİ
Gerçek kaynaklar yerine tests/mock/ içindeki sahte borsapy ve yfinance ile betiği baştan sona çalıştırır,
bilinen hata senaryolarının doğru ele alındığını kontrol eder.

KURAL: Betiğe her yeni özellik eklendiğinde buraya en az bir test eklenir.
       Canlıya almadan önce: python tests/test_radar.py  → hepsi GEÇTİ olmalı.
"""
import json, os, shutil, subprocess, sys, tempfile

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOCK = os.path.join(KOK, "tests", "mock")

EVREN = {}

def _varsayilan_an():
    """17 Eki: testler hafta sonu/öğleden sonra çalıştırılınca ağır pencere açılmıyor ve bazı testler düşüyordu
    (saate bağımlılık, hata #17 benzeri). Varsayılan an: Türkiye saatiyle en son iş günü 09:17 (sabah ağır penceresi)."""
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    g = _dt.now(_tz(_td(hours=3))).date()
    tatil = _tam_tatiller()
    while g.weekday() >= 5 or g.strftime("%Y-%m-%d") in tatil:      # 30 Eki: resmi tatil de atlanır
        g -= _td(days=1)
    return f"{g:%Y-%m-%d} 09:17"

def _tam_tatiller():
    """30 Eki: betikteki tam gün tatil listesini (TATIL_VARSAYILAN) metinden okur — testler tatil gününe düşmesin."""
    import re
    kaynak = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bist_radar.py"), encoding="utf-8").read()
    return set(re.findall(r'"(\d{4}-\d{2}-\d{2})": "tam"', kaynak))
_AN = _varsayilan_an()

def calistir_klasor(tmp, ek_env=None):
    """Aynı klasörde tekrar çalıştır (önbellek/çökme testleri)."""
    env = dict(os.environ, EVDS_API_KEY="test", FONOLOJI_KEY="test", PYTHONPATH=MOCK, RADAR_TEST_HIZLI="1", RADAR_TEST_NOW=_AN, RADAR_MOCK_BUGUN=_AN[:10]); env.update(ek_env or {})
    subprocess.run([sys.executable, "bist_radar.py"], cwd=tmp, env=env, capture_output=True, timeout=300)
    with open(os.path.join(tmp, "output", "radar.json"), encoding="utf-8") as f:
        return json.load(f)

def calistir(tohum=None, ek_env=None, kok=None):
    tmp = tempfile.mkdtemp()
    EVREN["son"] = tmp
    for ad, icerik in (kok or {}).items():          # 6 Eki: ana klasöre dosya (ör. ayarlar.json)
        os.makedirs(os.path.dirname(os.path.join(tmp, ad)), exist_ok=True)      # 22 Ara: veri/ alt klasörü
        open(os.path.join(tmp, ad), "w", encoding="utf-8").write(icerik)
    if tohum:                                  # önceden birikmiş dosyalarla başlatma (kalıcılık testi)
        os.makedirs(os.path.join(tmp, "output"), exist_ok=True)
        for ad, icerik in tohum.items():
            json.dump(icerik, open(os.path.join(tmp, "output", ad), "w", encoding="utf-8"))
    else:
        EVREN["klasor"] = tmp
    shutil.copy(os.path.join(KOK, "bist_radar.py"), tmp)
    env = dict(os.environ, EVDS_API_KEY="test", FONOLOJI_KEY="test", PYTHONPATH=MOCK, RADAR_TEST_HIZLI="1", RADAR_TEST_NOW=_AN, RADAR_MOCK_BUGUN=_AN[:10]); env.update(ek_env or {})
    subprocess.run([sys.executable, "bist_radar.py"], cwd=tmp, env=env, capture_output=True, timeout=300)
    with open(os.path.join(tmp, "output", "radar.json"), encoding="utf-8") as f:
        return json.load(f)

def birim_tarih_hizalama():
    """28 Eyl yanlış alarmının birim testi: fon fiyat tarihi ↔ endeksin bir önceki işlem günü."""
    kod = ("import bist_radar as br\n"
           "k=[{'t':'2026-09-24','k':100.0},{'t':'2026-09-25','k':100.16},{'t':'2026-09-28','k':98.11}]\n"
           "print(br.onceki_islem_gunu_getirisi(k,'2026-09-28'), br.onceki_islem_gunu_getirisi(k,'2026-09-29'))")
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK)
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60).stdout.split()
    return [float(x) for x in out] if len(out) == 2 else [None, None]

def firsat_radari_birim():
    """31 Eki: fırsat radarının kuralları sentetik verilerle (her varlık sınıfı) + bildirim bir kez / süren not / kalkan not."""
    kod = r"""
import json, bist_radar as br
def R(usdt="NORMAL", gz=-10.0, a10=-1.0, nz=-3.0, panik="YOK"):
    return {"tetikler": {"usdt_prim": {"durum": usdt}, "dolar_makasi_puan": 17.0, "brut_rezerv_4hafta_pct": -1.0,
                         "gram_altin_zirveden_pct": gz, "mevduat_tl_1ay_brut": 42.7, "varlik_sinifi_olgun": ["TL mevduat (1 ay, brüt)"],
                         "reel_getiri": {"YLB": {"brut_30g_pct": 2.9, "durum": "OK"}}, "rakip_olgun_adaylar": {"TIE": [{"kod": "AKU", "fark_1y": 7, "aday_gun": 23}],
                         "YLB": [{"kod": "EIL", "fark_1y": 47.6, "aday_gun": 20}, {"kod": "IRY", "fark_1y": 2.6, "aday_gun": 20}],
                         "BGP": [{"kod": "ZZA", "fark_1y": 2.0, "aday_gun": 21}, {"kod": "ZZB", "fark_1y": 1.5, "aday_gun": 21}]},
                         "borsa_plani": {"panik_dibi": {"durum": panik}}, "bist_dolar": {"dipten_pct": 1.0},
                         "kuresel_akis": {"turkiye_vs_gelismekte": {"durum": "NORMAL"}, "kuresel_kredi": {"durum": "NORMAL"}}},
            "kuresel": {"abd_10y": {"aylik_degisim_pct": a10}, "usdtry_yahoo": {"aylik_degisim_pct": 1.0},
                        "nasdaq": {"zirveden_pct": nz}, "sp500": {"zirveden_pct": -2.0}},
            "bist100": {"rsi14_tamamlanmis": 25.0}, "tcmb": {"aofm": {"oran": 37.0, "30g_once": 37.0}},
            "rakip_tarama": {"para_piyasasi": {"siralama": [{"kod": "IRY", "ozel_payi": 41.69}, {"kod": "ZZB", "ozel_payi": 2.0},
                                                            {"kod": "EIL", "ozel_payi": 3.41}, {"kod": "YLB", "3a": 9.0}]},
                             "tahvil_adaylari": {"adaylar": [{"kod": "GUX", "3a": 10.0}]}},
            "tahvil_analiz": {"fonlar": {"YOT": {"kalibrasyon": {"uygulandi": True}, "senaryo": {"basabas_verim_degisimi_puan": -3.8,
                              "senaryolar": [{"verim_degisimi_puan": 0, "fark_puan": -3.6}]}},
                                         "GUX": {"etkin_sure": {"guven": "iyi"}, "kalibrasyon": {"uygulandi": True}, "senaryo": {"senaryolar": [{"verim_degisimi_puan": 0, "fark_puan": 1.2}]}}}}}
o1 = br.firsat_radari(R(usdt="ALARM", gz=-20.0, a10=-8.0, nz=-20.0, panik="ALARM"))
h1 = dict(br.HEALTH)
br.HEALTH.clear()
o2 = br.firsat_radari(R(usdt="ALARM", gz=-20.0, a10=-8.0, nz=-20.0, panik="ALARM"))
h2 = dict(br.HEALTH)
br.HEALTH.clear()
o3 = br.firsat_radari(R())
h3 = dict(br.HEALTH)
br.AYAR["mevduat_gercek_teklif"] = {"oran": 38.0, "tarih": "2026-10-30", "banka": "test"}
o4 = br.firsat_radari(R())
br.AYAR["mevduat_gercek_teklif"] = {"oran": 38.0, "tarih": "2026-09-01", "banka": "test"}
o5 = br.firsat_radari(R())
br.HEALTH.clear()
o6 = br.firsat_radari(R(gz=-25.0, a10=1.0))     # 19 Kas: Fed gevşemiyor (faiz yükseliyor) → basamak yine çalışır
h6 = dict(br.HEALTH)
o7 = br.firsat_radari(R(gz=-17.0, a10=1.0))
br.HEALTH.clear()
o8 = br.firsat_radari(R(gz=-31.0, a10=1.0))
h8 = dict(br.HEALTH)
# 24 Kas: 3 günden eski kalkış → yeniden açılınca yine bildirim
br.firsat_radari(R(gz=-10.0, a10=1.0))
import os as _os
_d = json.load(open(br.FIRSAT_FILE, encoding="utf-8"))
for _x in (_d.get("_kalkan") or {}).values():
    _x["kalkti"] = "2026-10-20"
json.dump(_d, open(br.FIRSAT_FILE, "w", encoding="utf-8"))
br.HEALTH.clear()
o9 = br.firsat_radari(R(gz=-20.0, a10=1.0))
h9 = dict(br.HEALTH)
# 22 Ara (KHP olayı): TEFAS'ta işlem görmeyen aday önbellekten gelse de önerilmez; 1 yılı dolmamış adayda "None" yazmaz
br.HEALTH.clear()
_r = R()
_r["tetikler"]["rakip_olgun_adaylar"] = {"YLB": [{"kod": "KHX", "fark_1y": None, "aday_gun": 20}, {"kod": "PRX", "fark_1y": 2.6, "aday_gun": 27}],
                                         "BGP": [{"kod": "GNC", "fark_1y": None, "aday_gun": 22}], "ZBJ": [{"kod": "KHX", "fark_1y": None, "aday_gun": 20}]}
_r["rakip_tarama"]["para_piyasasi"]["siralama"] = [{"kod": "KHX", "ozel_payi": 0.7, "tefas_durum": "TEFAS'ta İşlem Görmüyor", "tefas_kapali": False},
    {"kod": "PRX", "ozel_payi": 0.0, "tefas_durum": "AKTİF"}, {"kod": "GNC", "ozel_payi": 0.0, "tefas_durum": "AKTİF"}]
o10 = br.firsat_radari(_r)
h10 = dict(br.HEALTH)
# 24 Ara (YFV yanlış alarmı): güvenilmez süre tahmini ya da gerçekte geride kalan fon için giriş sinyali verilmez; ÇIK etkilenmez
br.CEPHANE = ["YLB"]
def yfv(f):
    r = R(); f(r); br.HEALTH.clear(); o = br.firsat_radari(r)
    return [an(o, "tahvil"), br.HEALTH.get("firsat_tahvil_gir_GUX_guven", "")]
sev = lambda h, k: str(h.get(k, ""))[:5]
an = lambda o, v: [x["anahtar"] for x in o["varliklar"].get(v, {}).get("sinyaller", []) if x["yon"] != "SUSTURULDU"]
gux = lambda r: r["tahvil_analiz"]["fonlar"]["GUX"]
yf = {"guvenilmez": yfv(lambda r: gux(r)["etkin_sure"].update(guven="güvenilmez")), "sure_yok": yfv(lambda r: gux(r).pop("etkin_sure")),
      "geride": yfv(lambda r: r["rakip_tarama"]["tahvil_adaylari"]["adaylar"][0].update({"3a": 7.6})),
      "veri_yok": yfv(lambda r: r["rakip_tarama"].pop("tahvil_adaylari")), "iyi": yfv(lambda r: None)}
print(json.dumps({"yfv": yf, "ozet1": o1["ozet"], "altin1": an(o1, "altin"), "tahvil1": an(o1, "tahvil"), "tahvil3": an(o3, "tahvil"),
   "tahvil_not1": h1.get("firsat_tahvil_tl_stres", ""), "borsa1": an(o1, "borsa"),
   "mevduat1": an(o1, "mevduat"), "ppf1": an(o1, "para_piyasasi"),
   "ppf_sinyal1": [x["sinyal"] for x in o1["varliklar"].get("para_piyasasi", {}).get("sinyaller", [])],
   "suphe1": sorted(k for k in h1 if k.endswith("_suphe")), "yurtdisi1": [x["yon"] for x in o1["varliklar"]["yurtdisi"]["sinyaller"]],
   "uyari1": sorted(k for k, v in h1.items() if k.startswith("firsat_") and str(v).startswith("UYARI")),
   "not2": sorted(k for k, v in h2.items() if k.startswith("firsat_") and str(v).startswith("NOT")),
   "uyari2": sorted(k for k, v in h2.items() if k.startswith("firsat_") and str(v).startswith("UYARI")),
   "kalkti3": sorted(k for k in h3 if k.endswith("_kalkti")), "altin3": o3["ozet"]["altin"],
   "mevduat4": o4["ozet"]["mevduat"], "mvkaynak4": o4["varliklar"]["mevduat"]["bekle"]["kaynak"], "mevduat5": o5["ozet"]["mevduat"],
   "ozel1": sorted(k for k in h1 if k.endswith("_ozel")), "ozel_metin1": h1.get("firsat_rotasyon_YLB_IRY_ozel", ""),
   "altin6": an(o6, "altin"), "ozet6": o6["ozet"]["altin"], "altin7": an(o7, "altin"), "altin8": an(o8, "altin"),
   "oneri6": [x.get("oneri", "") for x in o6["varliklar"]["altin"]["sinyaller"]],
   "basamak6": o6["varliklar"]["altin"]["bekle"]["basamaklar"],
   "yeniden6": [sev(h6, "firsat_altin_basamak_1"), sev(h6, "firsat_altin_basamak_2")],
   "yeniden8": [sev(h8, "firsat_altin_basamak_1"), sev(h8, "firsat_altin_basamak_2"), sev(h8, "firsat_altin_basamak_3")],
   "eski9": sev(h9, "firsat_altin_basamak_1"),
   "tefas10": {x["anahtar"]: x["sinyal"] for x in o10["varliklar"].get("para_piyasasi", {}).get("sinyaller", [])},
   "tefas_not10": sorted(k for k, v in h10.items() if k.endswith("_tefas") and str(v).startswith("NOT"))}, ensure_ascii=False))
"""
    tmp = tempfile.mkdtemp()
    open(os.path.join(tmp, "ayarlar.json"), "w", encoding="utf-8").write(json.dumps(
        {"fonlar": {"YLB": "cephane", "BGP": "cephane", "YOT": "tahvil", "TIE": "borsa"}, "firsat_sustur": ["rotasyon_TIE", "yurtdisi_hisse", "rotasyon_BGP_ZZA"]}))
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-10-30 18:52")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tmp).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return {}

def piyasa_takvimi_birim():
    """30 Eki: tatil/yarım gün, sonraki iş günü, TÜFE ve PPK tarihleri (gerçek takvimle sabit tarihlerde)."""
    kod = ("import json, bist_radar as br\n"
           "from datetime import date\n"
           "o=br.piyasa_takvimi()\n"
           "print(json.dumps({'yarin': o['sonraki_hafta_ici_gun']['durum'], 'tufe': o['sonraki_tufe'], 'ppk': o['sonraki_ppk'],"
           " 'onceki': str(br.onceki_is_gunu(date(2026,10,30))), 'sonraki': str(br.sonraki_is_gunu(date(2026,10,28))),"
           " 'tatil29': br.is_gunu(date(2026,10,29)), 'yarim28': br.is_gunu(date(2026,10,28)), 'tufe_ocak': str(br._tufe_gunu(2027,1)),"
           " 'not': br.HEALTH.get('piyasa_takvimi_yarin','')}, ensure_ascii=False))")
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-10-27 09:17")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return {}

def haftalik_kapanis_birim():
    """24 Eki: pazartesi seans içinde (son bar kısmi) 'son bitmiş hafta' bir önceki cuma olmalı (eskiden 2 hafta önceki okunuyordu)."""
    kod = ("import pandas as pd, bist_radar as br\n"
           "idx=pd.bdate_range('2026-10-12','2026-10-26')\n"
           "c=[100.0]*5+[90.0]*5+[85.0]\n"
           "df=pd.DataFrame({'Open':c,'High':c,'Low':c,'Close':c,'Volume':[1e6]*len(c)},index=idx)\n"
           "o=br.summarize(df,'test')\n"
           "h=o['haftalik_kapanis']['son_biten_hafta']\n"
           "print(o['son_bar_kismi_mi'], h['k'], h['onceki_k'], h['hafta_sonu'])")
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-10-26 11:17")
    return subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout.split()

def tv_paket_birim():
    """2 Ara: tradingview-screener PyPI'dan kalktı. borsapy açılırken onu ister; paket yoksa radar yerine boş modül koyar,
    borsapy yine açılır, paketin sınıfları kullanılınca anlaşılır bir hata verir."""
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "borsapy"))
    with open(os.path.join(d, "borsapy", "__init__.py"), "w") as f:
        f.write("from tradingview_screener import Query, col\n")      # gerçek borsapy 0.11.0 gibi: açılışta ister
    kod = ("import bist_radar as br\n"
           "from tradingview_screener import Query\n"
           "try:\n    Query(); q='calisti'\nexcept ImportError: q='ImportError'\n"
           "print(br.HEALTH['borsapy_import'], br.TV_PAKET, br.bp is not None, q)")
    env = dict(os.environ, PYTHONPATH=d + os.pathsep + KOK, RADAR_TEST_NOW="2026-12-02 08:17")
    r = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp())
    return r.stdout.split()

def abd_seans_birim():
    """5 Kas (hata #29): ABD verisi NY seansı açıkken kısmi sayılır (yaz/kış saati dahil); zoneinfo yoksa yedek kural aynı sonucu verir."""
    vakalar = [("2026-11-05 18:52", "2026-11-05"),   # NY 10:52 (EST) seans içi → kısmi
               ("2026-11-06 08:17", "2026-11-05"),   # NY gece yarısı sonrası, bar dünün → tamam
               ("2026-11-05 17:00", "2026-11-05"),   # NY 09:00 açılış öncesi → tamam
               ("2026-10-30 16:45", "2026-10-30"),   # yaz saati (EDT): NY 09:45 → kısmi
               ("2026-11-05 18:52", "2026-11-04")]   # bugün bar yok (ABD tatili gibi) → tamam
    sonuc = []
    for an, son in vakalar:
        kod = ("import sys, pandas as pd, bist_radar as br\n"
               f"idx=pd.bdate_range(end='{son}', periods=30); c=[100.0]*30\n"
               "df=pd.DataFrame({'Open':c,'High':c,'Low':c,'Close':c,'Volume':[1e6]*30},index=idx)\n"
               "a=br.summarize(df,'t',with_ma=False,bist=False,abd=True)['son_bar_kismi_mi']\n"
               "b=br.summarize(df,'t',with_ma=False,bist=False)['son_bar_kismi_mi']\n"
               "o1=br._ny_simdi().utcoffset()\n"
               "sys.modules['zoneinfo']=None\n"
               "o2=br._ny_simdi().utcoffset()\n"
               "print(a, b, o1==o2)")
        env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW=an)
        sonuc.append(subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True,
                                    timeout=60, cwd=tempfile.mkdtemp()).stdout.split())
    return sonuc

def ders_birim():
    """6 Ara (tahmin turu dersleri): mevsimsel reel ölçü, beklenen fon getirisi, TL stresi sonrası bekleme."""
    kod = r"""
import json, bist_radar as br
o = {}
o["ocak"] = br.reel_durum(2.8, 8.9, 3.58, 5.6)
o["kotu"] = br.reel_durum(2.0, 6.0, 2.5, 7.5)
o["eski"] = br.reel_durum(2.8, None, 1.11, None)
o["bek"] = [br.beklenen_ppf(39, 36), br.beklenen_ppf(None, 36), br.beklenen_ppf(39, None)]
d, b1 = br.stres_sonrasi(1, None, "2026-12-07")
d2, b2 = br.stres_sonrasi(0, d, "2026-12-20")
d3, b3 = br.stres_sonrasi(0, d2, "2027-01-04")
d4, b4 = br.stres_sonrasi(0, d3, "2027-03-10")
d5, b5 = br.stres_sonrasi(1, d2, "2027-01-10")
d6, b6 = br.stres_sonrasi(0, None, "2027-01-10")
o["stres"] = [b1, b2, b3, b4, b5, b6, d5.get("stres_baslangic"), d3.get("son_stres_tarihi")]
print(json.dumps(o))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-12-07 10:17")
    r = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp())
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"hata": (r.stderr or r.stdout)[-600:]}

def veri_kaynak_birim():
    """6 Ara (veri kaynakları kademe 1–2): TCMB faiz tablosu okuma, politika faizi kararı (değişiklik / sabit tutma /
    okunamadı / elle daha yeni), haftalık rezerv tablosu metni, swap hariç rezerv ve DTH göstergesi, kur çapraz kontrolü."""
    kod = r"""
import json, os, bist_radar as br, pandas as pd, numpy as np
from datetime import date
MOCK_YOL = os.environ["RADAR_MOCK_YOL"]
o = {}
o["sayi"] = [br._tr_sayi(x) for x in ("38,00", "36.00", "-29.066", "(1.234,5)", "-", "0", "136.657", "abc")]
o["tarih"] = [str(br._tr_tarih(x)) for x in ("23.10.2026", "12.12.25", "2026-10-23")]
html = ("<table><tr><th>Tarih</th><th>Borç Alma</th><th>Borç Verme</th></tr>"
        "<tr><td>20.05.2010</td><td>-</td><td>7,00</td></tr><tr><td>12.12.2025</td><td>-</td><td>38,00</td></tr>"
        "<tr><td>23.10.2026</td><td>-</td><td>36,00</td></tr><tr><td>23.01.2026</td><td>-</td><td>37,00</td></tr></table>")
t = br.tcmb_repo_tablosu(html)
o["tablo"] = [len(t), str(t[-1][0]), t[-1][1], str(t[0][0])]
tk = ["2026-10-22", "2026-12-10", "2027-01-21", "2027-03-18"]
M1 = {"oran": 37.0, "karar_tarihi": "2026-09-10", "sonraki_ppk": "2026-10-22"}
M2 = {"oran": 36.0, "karar_tarihi": "2026-10-22", "sonraki_ppk": "2026-12-10"}
O1 = {"oran": 36.0, "yururluk": "2026-10-23", "kaynak": "TCMB"}
def k(m, oto, g):
    s, n = br.politika_karar(m, oto, tk, g)
    return [s["oran"], s["karar_tarihi"], s["sonraki_ppk"], s["kaynak"], [x[0] for x in n], " ".join(x[1] for x in n)]
o["degisim"] = k(M1, O1, date(2026, 12, 4))
o["bekle"] = k(M2, O1, date(2026, 12, 11))
o["sabit"] = k(M2, O1, date(2026, 12, 15))
o["sessiz"] = k(M2, O1, date(2026, 12, 31))
o["yok"] = k(M2, None, date(2026, 12, 15))
o["elle_yeni"] = k({"oran": 35.0, "karar_tarihi": "2026-12-10", "sonraki_ppk": "2027-01-21"}, O1, date(2026, 12, 15))
o["yarin"] = k(M2, {"oran": 34.5, "yururluk": "2026-12-11", "kaynak": "TCMB"}, date(2026, 12, 10))
rt = ("ULUSLARARASI REZERVLER VE DÖVİZ LİKİDİTESİ (milyon ABD doları) 27.11.2026\n"
      "I. Resmi rezerv varlıkları ve diğer döviz varlıkları (yaklaşık piyasa değeri)\n A. Resmi rezerv varlıkları 136.657\n"
      " (1) Döviz rezervleri 124.868\n (4) Altın 11.789\n"
      "II. Döviz cinsinden öngörülen kısa vadeli net akışlar Toplam 1 aya kadar 1-3 ay 3 ay-1 yıl\n"
      " 1. Döviz kredi, menkul kıymet ve mevduatları -38.486 -4.899 -9.100 -24.487\n"
      " 2. Forward ve futures'larda döviz cinsinden yurt içi paraya karşı toplam açık ve fazla pozisyonlar "
      "(swapların vadeli bacağı dahil)\n (a) Açık pozisyonlar -29.066 -12.753 0 -16.313\n (b) Fazla pozisyonlar 0 0 0 0")
o["rt"] = br.rt_metin_coz(rt)
o["rt_bozuk"] = br.rt_metin_coz("II. Döviz varlıklarından önceden belirlenmiş\n (a) Açık pozisyonlar (-) -29.066 -12.753 0 -9.000")
gercek = open(os.path.join(MOCK_YOL, "rt_metin_20261127.txt"), encoding="utf-8").read()
o["rt_gercek"] = br.rt_metin_coz(gercek)
o["rt_yok"] = br.rt_metin_coz("tablo bulunamadı")
R = {"evds_resmi": {"net_uluslararasi_rezerv": {"son": 1371396618.0, "tarih": "2026-11-27"}, "usd_tcmb": {"son": 50.9},
                    "dth_yurtici": {"son_mlr_usd": 223.9, "4hafta_degisim_mlr_usd": 5.4, "tarih": "2026-11-27"}},
     "rezerv_rt": {"tablo_tarihi": "2026-11-27", "swap_acik_mn_usd": 29066.0, "rezerv_toplam_mn_usd": 136657.0, "dogrulandi": True}}
g, gecmis = br.tl_stres_gosterge(R, {"2026-10-30": {"swap_haric_mlr_usd": 1.0, "surum": 2}, "2026-10-23": {"swap_haric_mlr_usd": 9.0}},
                                 swap_goster=True)
o["gosterge"] = [g["swap_haric_net_rezerv"]["swap_haric_mlr_usd"], g["swap_haric_net_rezerv"]["4hafta_degisim_mlr_usd"],
                 g["swap_haric_net_rezerv"]["net_mlr_usd"], g["dth"]["uyari_isareti"], sorted(gecmis), "tetik DEĞİL" in g["not"]]
g2, _ = br.tl_stres_gosterge({"evds_resmi": {}}, {}, swap_goster=True)
o["gosterge_bos"] = sorted(g2)
g3, gec3 = br.tl_stres_gosterge(R, {"2026-12-04": {"swap_haric_mlr_usd": -15.8}}, swap_goster=False)
g4, _ = br.tl_stres_gosterge({**R, "rezerv_rt": {**R["rezerv_rt"], "dogrulandi": False}}, {}, swap_goster=True)
o["gosterge_dogrulanmamis"] = "swap_haric_mlr_usd" in (g4.get("swap_haric_net_rezerv") or {})
o["gosterge_gizli"] = ["GÖSTERİLMİYOR" in g3["swap_haric_net_rezerv"]["durum"], "swap_haric_mlr_usd" in g3["swap_haric_net_rezerv"], gec3]
idx = pd.bdate_range(end="2026-12-04", periods=40)
br._SERI["doviz_usd"] = pd.DataFrame({"Close": np.linspace(45.0, 49.0, 40)}, index=idx)
br.HEALTH.clear()
kc = br.kur_capraz({"kuresel": {"usdtry_yahoo": {"son_fiyat": 50.0, "aylik_degisim_pct": 1.0}}, "doviz_altin": {"USD": {"last": 49.0}}})
o["kur"] = [kc["seviye_fark_pct"], kc["20g_fark_puan"], kc["tl_stres_20g_pct"], kc["tl_stres_kaynak"], sorted(br.HEALTH)]
br.HEALTH.clear()
kc2 = br.kur_capraz({"kuresel": {"usdtry_yahoo": {"hata": "yok"}}, "doviz_altin": {"USD": {"last": 49.0}}})
o["kur_yedek"] = [kc2["tl_stres_20g_pct"], kc2["tl_stres_kaynak"], sorted(br.HEALTH)]
br.HEALTH.clear()
kc3 = br.kur_capraz({"kuresel": {"usdtry_yahoo": {"son_fiyat": 49.1, "aylik_degisim_pct": 4.4}}, "doviz_altin": {"USD": {"last": 49.0}}})
o["kur_uyumlu"] = sorted(br.HEALTH)
# 14 Ara: EVDS kopukluğu — alınamayan seri önceki iyi veriyle birleştirilir
_y = {"a": {"kod": "A", "hata": "alınamadı"}, "b": {"kod": "B", "son": 2.0}, "c": {"kod": "C", "hata": "alınamadı"}}
_o = {"a": {"kod": "A", "son": 1.0, "tarih": "2026-12-04"}, "b": {"kod": "B", "son": 1.0}, "c": {"kod": "C", "hata": "eski"}}
_m, _k = br.evds_birlestir(_y, _o)
o["evds_birlestir"] = [_m["a"].get("son"), _m["a"].get("onceki_veri"), _m["a"].get("son_deneme_hata"), _m["b"].get("son"),
                       "hata" in _m["c"], _k, br.evds_birlestir(_y, None)[1], br.evds_birlestir(_y, _m)[0]["a"].get("tarih")]
# 15 Ara: alım-satım bildirimi (telefona) — sınıflama, kapılar, bir kez bildirme
o["as_mi"] = [br.alim_satim_mi("firsat_doviz", "UYARI: x"), br.alim_satim_mi("ozel_tahvil_BGP", "UYARI: x"),
              br.alim_satim_mi("borsa_plani_azalt1", "UYARI: BORSA PLANI — x"), br.alim_satim_mi("pozisyon_YOT", "UYARI: POZİSYON KURALI — x"),
              br.alim_satim_mi("pozisyon_YOT", "UYARI: pozisyon takibi hesaplanamadı"), br.alim_satim_mi("evds_tufe", "HATA: x")]
_kapi = {**br.BILDIRIM_VARSAYILAN, "gram_altin_alt": 5650,
         "hatirlatmalar": [{"tarih": (br.NOW - br.timedelta(days=1)).strftime("%Y-%m-%d"), "metin": "vade"},
                           {"tarih": (br.NOW - br.timedelta(days=10)).strftime("%Y-%m-%d"), "metin": "eski"}]}
_sig = lambda a, yon="DEĞERLENDİR", **k: {"anahtar": a, "yon": yon, "sinyal": a, "oneri": "o", **k}
_R = {"gram_altin_canli": {"canli": 5600.0}, "tetikler": {"nasdaq_zirveden_pct": -21.0, "firsat_radari": {"varliklar": {
        "doviz": {"sinyaller": [_sig("doviz_gecis", "AL/ARTIR")]},
        "yurtdisi": {"sinyaller": [_sig("yurtdisi_hisse")]},
        "altin": {"sinyaller": [_sig("altin_basamak_1", "AL/ARTIR")]},
        "para_piyasasi": {"sinyaller": [_sig("rotasyon_YLB", kosullar={"adaylar": [{"kod": "PRD"}]}),
                                        _sig("rotasyon_ZBJ", kosullar={"adaylar": [{"kod": "KUC"}]})]}}}},
      "rakip_tarama": {"para_piyasasi": {"siralama": [
        {"kod": "PRD", "g": [["a", 0.5e9], ["b", 1.1e9], ["c", 1.2e9], ["d", 1.3e9], ["e", 1.4e9]]},
        {"kod": "KUC", "g": [["b", 1.1e9], ["c", 0.9e9], ["d", 1.3e9], ["e", 1.4e9]]}]}}}
_S = {"borsa_plani_azalt1": "UYARI: BORSA PLANI — günlük kapanış 12250 ≥ 12200 → sat", "borsa_plani_koruma": "OK",
      "ozel_tahvil_BGP": "UYARI: BGP payı %9.8", "ozel_tahvil_ZBJ": "NOT: ZBJ işaretli",
      "pozisyon_YOT": "UYARI: pozisyon takibi hesaplanamadı (x)", "evds_tufe": "HATA: x"}
o["kapilar"] = sorted("hatirlatma_dun" if k == "hatirlatma_" + _kapi["hatirlatmalar"][0]["tarih"] else k
                     for k in br.bildirim_kapilari(_R, _S, _kapi, ars=[]))
_kapi2 = {**_kapi, "gram_altin_alt": None, "nasdaq_zirveden_alt": -25.0, "hatirlatmalar": []}
_R["tetikler"]["firsat_radari"]["varliklar"]["yurtdisi"]["sinyaller"] = [_sig("yurtdisi_hisse", "AL/ARTIR")]
o["kapilar2"] = sorted(br.bildirim_kapilari(_R, {}, _kapi2, ars=[]))
_y1, _d1 = br.bildirim_sec({"a": 1, "b": 1}, {}, "2026-12-15 10:17")
_y2, _d2 = br.bildirim_sec({"a": 1, "b": 1}, _d1, "2026-12-15 11:17")
_y3, _d3 = br.bildirim_sec({"a": 1}, _d2, "2026-12-16 10:17")            # b kapandı
_y4, _d4 = br.bildirim_sec({"a": 1, "b": 1}, _d3, "2026-12-17 10:17")    # b 2 gün sonra açıldı → yok
_y5, _d5 = br.bildirim_sec({"a": 1, "b": 1}, _d3, "2026-12-19 10:17")    # b kapandığı görüldükten 3 gün sonra açıldı → yeniden
o["bildirim_sec"] = [_y1, _y2, _y3, _y4, _y5, _d2["a"]["bildirildi"], _d3["a"]["son_acik"]]
# 17 Ara: AOFM yedeği ve eksik veride mevduat sinyali yok
_iyi = {"oran": 39.0, "30g_once": 37.0, "tarih": "2026-12-16"}
o["aofm_yedek"] = [br.aofm_yedek({"oran": 38.0, "tarih": "2026-12-17"}, _iyi, "2026-12-17")[1],
                   br.aofm_yedek({"hata": "alınamadı"}, _iyi, "2026-12-17")[0].get("oran"),
                   br.aofm_yedek({"hata": "alınamadı"}, _iyi, "2026-12-17")[1],
                   br.aofm_yedek({"hata": "alınamadı"}, _iyi, "2026-12-30")[1],
                   br.aofm_yedek(None, None, "2026-12-17")[1]]
# 19 Ara: bağlantı hatası tanıma (EVDS devre kesici)
o["baglanti"] = [br.baglanti_hatasi_mi(Exception("API Error: EVDS REST request failed: _ssl.c:1001: The handshake operation timed out")),
                 br.baglanti_hatasi_mi(ConnectionError("Max retries exceeded")), br.baglanti_hatasi_mi(OSError("[Errno 101] Network is unreachable")),
                 br.baglanti_hatasi_mi(ValueError("12 ay kur beklentisi bulunamadı")), br.baglanti_hatasi_mi(KeyError("TP.X"))]
# 22 Ara: kural sınavı
import numpy as _np, pandas as _pd
_t = _pd.bdate_range("2023-01-02", periods=900)
_x = _np.arange(900)
_sr = lambda g: _pd.Series(100 * (1 + g) ** _x, index=_t)
_ao = _pd.Series(38.0, index=_t)
_s = br.sinav_yap({"ref": _sr(.0013), "borsa": _sr(.0004), "altin": _sr(.0022), "dolar": _sr(.0008), "abd_hisse": _sr(.0013)}, _ao, 39.0)
o["sinav"] = [_s[k]["hukum"] for k in ("borsa", "altin", "dolar", "abd_hisse")] + [_s["borsa"]["bagimsiz_dilim"] >= 4]
o["sinav_faiz_uzak"] = br.sinav_yap({"ref": _sr(.0013), "borsa": _sr(.0004)}, _ao, 60.0)["borsa"]["hukum"]
# hüküm bant seçimine bağlıysa SINIRDA: faiz 38'ken altın iyi, 45'ken kötü
_ao2 = _pd.Series([38.0] * 450 + [45.0] * 450, index=_t)
_al = _pd.Series(_np.concatenate([100 * 1.0022 ** _np.arange(450), 100 * 1.0022 ** 449 * .9995 ** _np.arange(1, 451)]), index=_t)
_s2 = br.sinav_yap({"ref": _sr(.0013), "altin": _al}, _ao2, 38.0)["altin"]
o["sinav_bant"] = [_s2["hukum"], [b["hukum"] for b in _s2["bantlar"]][0]]
_h = lambda h: {"borsa": {"hukum": h}}
_d0 = br.sinav_durum(_h("GEÇTİ"), {}, "2026-12-01")
_d1 = br.sinav_durum(_h("KALDI"), _d0, "2026-12-10")
_d2 = br.sinav_durum(_h("KALDI"), _d1, "2026-12-14")
_d3 = br.sinav_durum(_h("KALDI"), _d1, "2026-12-15")
_d4 = br.sinav_durum(_h("GEÇTİ"), _d2, "2026-12-15")
o["sinav_durum"] = [_d0["borsa"].get("degisti"), _d1["borsa"]["hukum"], _d2["borsa"]["hukum"], _d3["borsa"]["hukum"], _d3["borsa"]["degisti"], "aday" in _d4["borsa"]]
_bg = br.NOW.strftime("%Y-%m-%d")
_ks = lambda **k: {"ad": "X", "kazanma_pct": 40, "ort_fark_puan": -3, "degisti": _bg, **k}
br.BORSA = ["AKU"]
o["sinav_kapi"] = sorted(br.bildirim_kapilari({"kural_sinavi": {"varliklar": {
    "borsa": _ks(elde=True, kesin_hukum="KALDI"), "altin": _ks(elde=True, kesin_hukum="GEÇTİ"),
    "dolar": _ks(elde=False, kesin_hukum="GEÇTİ"), "abd_hisse": _ks(elde=False, kesin_hukum="KALDI"),
    "eski": _ks(elde=True, kesin_hukum="KALDI", degisti="2026-01-01")}}}, {}, {**br.BILDIRIM_VARSAYILAN, "hatirlatmalar": []}, ars=[]))
o["kural_yasi"] = br.kural_yasi({"a": {"tarih": "2026-12-01", "aofm": 39.0}, "b": {"tarih": "2026-11-01", "aofm": 39.0},
                                 "c": {"tarih": "2026-12-20", "aofm": 36.5}}, 39.0, "2026-12-22")
# 14 Ara: kaynak karnesi "1 gündür başarı yok" hafta sonunu saymaz
from datetime import datetime as _dt
o["hafta_ici"] = [round(br.hafta_ici_saniye(_dt(2026, 12, 11, 18, 52), _dt(2026, 12, 14, 8, 17)) / 3600, 2),
                  round(br.hafta_ici_saniye(_dt(2026, 12, 9, 18, 52), _dt(2026, 12, 10, 20, 0)) / 3600, 2),
                  round(br.hafta_ici_saniye(_dt(2026, 12, 4, 18, 52), _dt(2026, 12, 14, 8, 17)) / 3600, 2)]
print(json.dumps(o, ensure_ascii=False, default=str))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-12-04 10:17", RADAR_MOCK_YOL=MOCK)
    r = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp())
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"hata": (r.stderr or r.stdout)[-800:]}

def rt_pdf_yap(yol):
    """6 Ara: test için haftalık rezerv tablosu PDF'i (reportlab yoksa None → PDF testi atlanır)."""
    try:
        from reportlab.pdfgen import canvas
    except Exception:
        return None
    c = canvas.Canvas(yol)
    satirlar = ["ULUSLARARASI REZERVLER VE DOVIZ LIKIDITESI (milyon ABD dolari) 27.11.2026",
                "A. Resmi rezerv varliklari 136.657", "(1) Doviz rezervleri 124.868",
                "II. Doviz cinsinden ongorulen kisa vadeli net akislar Toplam 1 aya kadar 1-3 ay 3 ay-1 yil",
                "1. Doviz kredi, menkul kiymet ve mevduatlari -38.486 -4.899 -9.100 -24.487",
                "2. Forward ve futures'larda doviz cinsinden yurt ici paraya karsi acik ve fazla pozisyonlar",
                "(a) Acik pozisyonlar -29.066 -12.753 0 -16.313", "(b) Fazla pozisyonlar 0 0 0 0"]
    for i, x in enumerate(satirlar):
        c.drawString(40, 800 - 18 * i, x)
    c.save()
    return yol

def borsa_refleks_birim():
    """5 Ara: borsa planı refleksi saf hesabı — kapalı/açık, tohum, adım, kapanış tarihi şartı, taban, asla yükselmez,
    ulaşılmış hedef, iz süren korumanın yükselmesi, başlangıç değişince sıfırlanma, toplu (kaçırılmış) adımlar."""
    kod = r"""
import json, bist_radar as br
K = [{"ad":"azalt1","tip":"gunluk_kapanis_ustu","seviye":12200,"islem":"a"},
     {"ad":"azalt2","tip":"gunluk_kapanis_ustu","seviye":12600,"islem":"b"},
     {"ad":"plan1","tip":"gunluk_kapanis_ustu","seviye":14000,"islem":"c","gerceklesti":True},
     {"ad":"koruma","tip":"haftalik_kapanis_alti","seviye":10500,"islem":"k","gerceklesti":True}]
RF = {"aktif":True,"baslangic":"2026-12-07","hedef_adim_gun":42,"hedef_adim_oran":0.3333,"hedef_taban_pct":3.0,"iz_koruma_pct":7.0}
P = {"kurallar":K,"refleks":RF}
def sev(kr): return {k["ad"]:k["seviye"] for k in kr}
o = {}
kr,d,n = br.borsa_refleks({"kurallar":K,"refleks":{**RF,"aktif":False}}, None, 10922, "2026-12-04", 10922, "2026-12-04", "2026-12-05")
o["kapali"] = [sev(kr), d, n]
kr,d0,n = br.borsa_refleks(P, None, 10922, "2026-12-04", 10922, "2026-12-04", "2026-12-05")
o["tohum"] = [sev(kr), d0["sonraki_adim"], d0["en_yuksek_haftalik"], n]
kr,d,n = br.borsa_refleks(P, d0, 10922, "2027-01-15", 10922, "2027-01-15", "2027-01-18")
o["kapanis_eski"] = [sev(kr)["azalt1"], len(d["adimlar"])]
kr,d1,n = br.borsa_refleks(P, d0, 10922, "2027-01-18", 10922, "2027-01-15", "2027-01-18")
o["adim1"] = [sev(kr), [k.get("seviye_ilk") for k in kr if k["ad"]=="azalt1"], len(n), d1["sonraki_adim"]]
kr,d1b,n = br.borsa_refleks(P, d1, 10950, "2027-01-19", 10950, "2027-01-15", "2027-01-19")
o["tekrar_yok"] = [len(d1b["adimlar"]), sev(kr)["azalt1"], n]
kr,d2,n = br.borsa_refleks(P, d1, 11600, "2027-03-01", 11600, "2027-02-26", "2027-03-01")
o["adim2_taban"] = sev(kr)
kr,d3,n = br.borsa_refleks(P, d1, 12100, "2027-03-01", 12100, "2027-02-26", "2027-03-01")
o["ulasilmis"] = sev(kr)["azalt1"]
kr,d4,n = br.borsa_refleks(P, d0, 12000, "2027-01-08", 12000, "2027-01-08", "2027-01-09")
o["iz_yukselir"] = sev(kr)["iz_koruma"]
kr,d5,n = br.borsa_refleks(P, d4, 11000, "2027-01-15", 11000, "2027-01-15", "2027-01-16")
o["iz_inmez"] = sev(kr)["iz_koruma"]
kr,d6,n = br.borsa_refleks({"kurallar":K,"refleks":{**RF,"baslangic":"2027-02-01"}}, d1, 11000, "2027-02-05", 11000, "2027-02-05", "2027-02-06")
o["sifir"] = [len(d6["adimlar"]), d6["en_yuksek_haftalik"], sev(kr)["azalt1"]]
kr,d7,n = br.borsa_refleks(P, None, 10922, "2027-03-02", 10922, "2027-02-26", "2027-03-02")
o["toplu"] = [len(d7["adimlar"]), sev(kr)["azalt1"], d7["sonraki_adim"]]
kr,d8,n = br.borsa_refleks({"kurallar":K,"refleks":{**RF,"iz_koruma":{"gerceklesti":True}}}, None, 10922, "2026-12-04", 10922, "2026-12-04", "2026-12-05")
o["iz_yapildi"] = [k["gerceklesti"] for k in kr if k["ad"]=="iz_koruma"]
print(json.dumps(o))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK)
    r = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp())
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"hata": (r.stderr or r.stdout)[-600:]}

def gram_canli_birim():
    """5 Kas (hata #29): canlı gram = ons × kur / 31,1035 × kalibrasyon; zirve eski tepeden; saçma değerde borsapy'ye dönülür."""
    kod = r"""
import json, pandas as pd, bist_radar as br
idx = pd.bdate_range(end="2026-11-05", periods=40)
g = pd.Series(6500.0, index=idx); g.iloc[2] = 7549.0           # eski zirve (kalibrasyon penceresinin dışında)
g = g.iloc[:-1]                                                 # borsapy bir gün geride (bugünün kapanışı yok)
kur = pd.Series(50.0, index=idx)
ons = pd.Series(6500.0 * 31.1034768 / 50.0 / 1.01, index=idx); ons.iloc[-1] *= 1.02   # piyasa primi %1; bugün ons +%2
br._SERI.update({"gram": pd.DataFrame({"Close": g}), "Y:ons_altin": pd.DataFrame({"Close": ons}), "Y:usdtry_yahoo": pd.DataFrame({"Close": kur})})
a = br.gram_altin_canli({})
br._SERI["Y:ons_altin"] = pd.DataFrame({"Close": ons * 1.15})   # %15 sapma → şüpheli (kalibrasyon da bozulur)
b = br.gram_altin_canli({})
br._SERI.pop("Y:usdtry_yahoo")
c = br.gram_altin_canli({})
print(json.dumps({"a": a, "b": b.get("durum"), "c": c.get("durum"), "not": "gram_altin_canli" in br.HEALTH}, ensure_ascii=False))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-11-05 18:52")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return {}

def fon_geride_birim():
    """9 Kas: diğer fonlar bugünün fiyatındayken bir fon dünkünde kalırsa NOT (bildirim yok); 2+ gün → eski bayat UYARI."""
    kod = r"""
import json, bist_radar as br
R = {"bist30": {}, "fonlar": {"YLB": {"fiyat_tarihi": "2026-11-09"}, "AKU": {"fiyat_tarihi": "2026-11-09"},
                               "TIE": {"fiyat_tarihi": "2026-11-06"}, "BGP": {"fiyat_tarihi": "2026-11-04"}}}
o = br.fon_tutarlilik(R)
print(json.dumps({"h": br.HEALTH, "tie": o.get("TIE"), "ylb": o.get("YLB")}, ensure_ascii=False))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-11-09 17:17")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return {}

def tahvil_aday_birim():
    """1 Ara (hata #31): tahvil modeli adayları yalnızca TL sabit getirili fonlar; döviz/yabancı fonlar ve özel payı >%10 olanlar çıkar."""
    kod = r"""
import json, pandas as pd, bist_radar as br
df = pd.DataFrame([
  {"fund_code": "TDX", "name": "ÖRNEK YABANCI BORÇLANMA ARAÇLARI FONU", "_n": "ORNEK YABANCI BORCLANMA ARACLARI FONU"},
  {"fund_code": "ZPX", "name": "ÖRNEK KATILIM DÖVİZ KİRA SERTİFİKASI FONU", "_n": "ORNEK KATILIM DOVIZ KIRA SERTIFIKASI FONU"},
  {"fund_code": "YFX", "name": "ÖRNEK KİRA SERTİFİKALARI KATILIM FONU", "_n": "ORNEK KIRA SERTIFIKALARI KATILIM FONU"},
  {"fund_code": "TGX", "name": "ÖRNEK DIŞI BORÇLANMA ARAÇLARI FONU", "_n": "ORNEK DISI BORCLANMA ARACLARI FONU"},
  {"fund_code": "TLX", "name": "ÖRNEK BORÇLANMA ARAÇLARI FONU", "_n": "ORNEK BORCLANMA ARACLARI FONU"}])
df["elenen"] = None
for c in ("return_1m", "return_3m", "return_1y"):
    df[c] = 1.0
k = {"TDX": {"kamu_payi": 88, "ozel_payi": 5.6, "buyukluk": 5e8}, "ZPX": {"kamu_payi": 86, "ozel_payi": 0, "buyukluk": 9e8},
     "YFX": {"kamu_payi": 75, "ozel_payi": 15.3, "buyukluk": 7e8}, "TLX": {"kamu_payi": 90, "ozel_payi": 2, "buyukluk": 9e8},
     "TGX": {"kamu_payi": 95, "ozel_payi": 0, "buyukluk": 9e8, "tefas_durum": "TEFAS'ta İşlem Görmüyor"}}
print(json.dumps([a["kod"] for a in br.tahvil_adaylari(df, k, set())["adaylar"]]))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK)
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return ["HATA", out[-200:]]

def risk_primi_bekleme_birim():
    """2 Ara: Ziraat hata verince 3 saat yeniden denenmez (her istek 30 sn → çalışmayı uzatmasın)."""
    kod = r"""
import json, pandas as pd, bist_radar as br
idx = pd.bdate_range(end="2026-12-01", periods=40)
br._SERI["Y:abd_5y"] = pd.DataFrame({"Close": [4.0] * len(idx)}, index=idx)
say = [0]
_eski = br.bp.eurobonds
def _say(*a, **k):
    say[0] += 1
    return _eski(*a, **k)
br.bp.eurobonds = _say
m = []
for _ in range(2):
    try:
        br.risk_primi(br.R if hasattr(br, "R") else {})
        m.append("OK")
    except Exception as e:
        m.append(str(e)[:80])
print(json.dumps({"say": say[0], "m": m}, ensure_ascii=False))
"""
    env = dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, RADAR_TEST_NOW="2026-12-02 08:17", RADAR_MOCK_EUROBOND_HATA="1")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp()).stdout
    try:
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return {"hata": out[-300:]}

def sozlesme_kontrol():
    """9 Eki (hata #22): Sahte kütüphane gerçeğinden farklıysa testler geçer ama canlı kırılır.
    (1) Betiğin bp.<fonksiyon>(...) çağrılarında kullandığı anahtar kelimeler GERÇEK borsapy imzasında var mı?
    (2) Sahte evds_search'ün döndürdüğü sütunlar gerçek borsapy kaynağında üretiliyor mu?"""
    import ast, inspect, importlib.util
    try:
        import borsapy as gercek
    except Exception:
        return {"ok": True, "gercek": False, "sorun": []}
    sorun = []
    agac = ast.parse(open(os.path.join(KOK, "bist_radar.py"), encoding="utf-8").read())
    for n in ast.walk(agac):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "bp":
            ad = n.func.attr
            f = getattr(gercek, ad, None)
            if f is None:
                sorun.append(f"bp.{ad} gerçek borsapy'de yok"); continue
            try:
                imza = inspect.signature(f)
            except (TypeError, ValueError):
                continue
            serbest = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in imza.parameters.values())
            for kw in n.keywords:
                if kw.arg and not serbest and kw.arg not in imza.parameters:
                    sorun.append(f"bp.{ad}(…{kw.arg}=…) gerçek imzada yok")
    spec = importlib.util.spec_from_file_location("sahte_bp", os.path.join(MOCK, "borsapy.py"))
    sahte = importlib.util.module_from_spec(spec); spec.loader.exec_module(sahte)
    # 15 Eki: TradingView sağlayıcısı (tahvil faizi yedeği) — gerçek imza betiğin kullandığı parametreleri içeriyor mu
    try:
        from borsapy._providers.tradingview import get_tradingview_provider, TradingViewProvider
        _im = inspect.signature(TradingViewProvider.get_history)
        for _p in ("symbol", "period", "interval", "exchange"):
            if _p not in _im.parameters:
                sorun.append(f"TradingViewProvider.get_history gerçek imzasında '{_p}' yok")
    except Exception as e:
        sorun.append(f"TradingView sağlayıcısı içe aktarılamadı: {type(e).__name__}: {e}")
    # 15 Eki: İş Yatırım tarama ekranı (yabancı oranı toplu)
    try:
        _af = inspect.signature(gercek.Screener.add_filter)
        for _p in ("criteria", "min", "max"):
            if _p not in _af.parameters:
                sorun.append(f"Screener.add_filter gerçek imzasında '{_p}' yok")
        from borsapy._providers.isyatirim_screener import IsyatirimScreenerProvider
        if IsyatirimScreenerProvider.CRITERIA_MAP.get("foreign_ratio") != "40":
            sorun.append("İş Yatırım kriter kodu değişmiş: foreign_ratio != 40 (betik criteria_40 okuyor)")
        if 'f"criteria_{key}"' not in inspect.getsource(IsyatirimScreenerProvider.screen):
            sorun.append("İş Yatırım tarama sonucu artık criteria_<id> sütunu üretmiyor")
    except Exception as e:
        sorun.append(f"Screener sözleşmesi kontrol edilemedi: {type(e).__name__}: {e}")
    kaynak = inspect.getsource(gercek.EVDS.search)
    for sutun in sahte.evds_search("gösterge").columns:
        if f'"{sutun}"' not in kaynak:
            sorun.append(f"sahte evds_search sütunu '{sutun}' gerçekte üretilmiyor")
    if sorun:
        print("SÖZLEŞME SORUNLARI:", *sorun, sep="\n  ")
    return {"ok": not sorun, "gercek": True, "sorun": sorun}

def hiz_siniri_yuku(cagri=250, dakikada=40, retry_after=48):
    """31 Ara: dakikada sınırlı çağrıya izin veren kaynakta bütün yük (bugünkü ~195 çağrının üstünde) eksiksiz biter mi?"""
    kod = ("import bist_radar as br, requests\n"
           "S = {'n': 0}\n"
           "class Y:\n"
           "    def __init__(s, k): s.status_code = k; s.headers = {'retry-after': '%d'}\n"
           "    def raise_for_status(s): pass\n"
           "    def json(s): return {}\n"
           "def get(*a, **k):\n"
           "    S['n'] += 1\n"
           "    return Y(429) if S['n'] %% %d == 0 else Y(200)\n"
           "requests.get = get\n"
           "ok = 0\n"
           "for i in range(%d):\n"
           "    try: br.fonoloji_get('/x'); ok += 1\n"
           "    except br.FonolojiLimit: pass\n"
           "print('SONUC', ok, br.FONOLOJI_SAYAC['bekleme_sn'])" % (retry_after, dakikada + 1, cagri))
    env = dict(os.environ, PYTHONPATH=KOK, FONOLOJI_KEY="test", RADAR_TEST_HIZLI="1")
    out = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True, timeout=60, cwd=tempfile.mkdtemp())
    son = [x for x in out.stdout.splitlines() if x.startswith("SONUC")]
    return (int(son[0].split()[1]), float(son[0].split()[2])) if son else (0, out.stderr[-300:])


def main():
    hz = birim_tarih_hizalama()
    # 5 Eki: enflasyon günü kuralı birim testi (4 durum)
    _tk = ("import bist_radar as br\nfrom datetime import datetime as D\n"
           "print(br.tufe_yenile_gerekli('2026-08-01', D(2026,10,5,11,0)), br.tufe_yenile_gerekli('2026-09-01', D(2026,10,5,11,0)),"
           " br.tufe_yenile_gerekli('2026-08-01', D(2026,10,5,9,0)), br.tufe_yenile_gerekli('2026-08-01', D(2026,10,15,11,0)))")
    tufe_k = subprocess.run([sys.executable, "-c", _tk], env=dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK),
                            capture_output=True, text=True, timeout=60).stdout.split()
    # 3 Eki: gizli anahtar maskeleme birim testi
    _gz = subprocess.run([sys.executable, "-c", "import bist_radar as br; print(br._gizle('istek hatasi: anahtar=gizli12345xyz'))"],
                         env=dict(os.environ, PYTHONPATH=MOCK + os.pathsep + KOK, FONOLOJI_KEY="gizli12345xyz"),
                         capture_output=True, text=True, timeout=60).stdout.strip()
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    class _d:   # 3 Eki: testler de Türkiye saatiyle çalışır (betikle aynı gün sınırı)
        @staticmethod
        def today(): return _dt.strptime(_AN[:10], "%Y-%m-%d").date()      # 2 Oca 2027: radarın test günüyle aynı (tatilde son iş günü)
    _gecmis = [(_d.today() - _td(days=i)).strftime("%Y-%m-%d") for i in range(40, 5, -1) if (_d.today() - _td(days=i)).weekday() < 5]
    d_olgun = calistir({"aday_izleme.json": {"YLB": {"ZPX": {"ilk": _gecmis[0], "gunler": _gecmis}}}})
    olgun_ylb = [a["kod"] for a in d_olgun["tetikler"].get("rakip_olgun_adaylar", {}).get("YLB", [])]
    import pandas as _pd
    _bugun_tr = _pd.Timestamp(_d.today())
    _isg = [(_bugun_tr - _pd.offsets.BDay(i)).strftime("%Y-%m-%d") for i in range(12, 0, -1)]
    _eski = (_d.today() - _td(days=35)).strftime("%Y-%m-%d")
    d_sinif = calistir({"sinif_izleme.json": {"Kısa vadeli borçlanma": {"gunler": _isg},
                                              "Enflasyona endeksli": {"gunler": _isg[:5]}},
                        "fon_kunye.json": {**{f"KB{i}": {"t": _eski, "buyukluk": 1e9, "g": [[_eski, 1e9]]} for i in range(3)},
                                           # 6 Eki: eski çalışmanın yanlış işaretlediği künye (tek seferlik onarımla temizlenmeli)
                                           "OS0": {"t": _d.today().strftime("%Y-%m-%d"), "buyukluk": 7.5e8, "kunye_kaynak": "borsapy",
                                                   "fonoloji_denendi": _d.today().strftime("%Y-%m-%d")},
                                           # 3 Eki: bugün çekilmiş ama portföyü olmayan (eski kod) künye → yenilenmeli
                                           "YLB": {"t": _d.today().strftime("%Y-%m-%d"), "buyukluk": 1e11, "kunye_kaynak": "fonoloji"},
                                           # 6 Eki: bugün TEFAS'tan (borsapy) gelmiş portföysüz künye → Fonoloji yeniden denenmeli
                                           "PB1": {"t": _d.today().strftime("%Y-%m-%d"), "buyukluk": 7.5e8, "kunye_kaynak": "borsapy"}}})
    kunye_sonra = json.load(open(os.path.join(EVREN["son"], "output", "fon_kunye.json"), encoding="utf-8"))
    akis_kamu = (((d_sinif.get("rakip_tarama") or {}).get("varlik_siniflari") or {}).get("siniflar") or {}).get(
        "Kamu borçlanma (devlet tahvili)", {}).get("akis_30g_pct")
    sinif_olgun = d_sinif["tetikler"].get("varlik_sinifi_olgun", [])
    import csv as _csv
    d = calistir(); T = d["tetikler"]
    _ana = EVREN["son"]
    k = T.get("k3_donus_kapisi", {}); fon = d.get("fonlar_borsapy") or d.get("fonlar", {})   # borsapy filtre testleri ham borsapy verisine bakar
    d_cokme = calistir_klasor(_ana, {"RADAR_TEST_COKME": "1"})   # aynı klasörde kontrollü çökme
    _aj = lambda x: json.dumps(x, ensure_ascii=False)
    d_ayar_ozel = calistir(kok={"ayarlar.json": _aj({"fonlar": {"YLB": "cephane", "XYZ": "cephane", "TIE": "borsa"},
        "politika_faizi": {"oran": 35.0, "karar_tarihi": "2026-10-22", "sonraki_ppk": "2026-12-11"}})})
    d_ayar_bozuk = calistir(kok={"ayarlar.json": "{ bozuk json"})
    d_ayar_gecersiz = calistir(kok={"ayarlar.json": _aj({"fonlar": {"YLB": "yanlis_rol"}, "stopaj_ppf": 5})})
    d_429 = calistir(ek_env={"RADAR_MOCK_429": "3"})
    d_429k = calistir(ek_env={"RADAR_MOCK_429_KUNYE": "1"})
    _k429 = json.load(open(os.path.join(EVREN["son"], "output", "fon_kunye.json"), encoding="utf-8"))
    _giris = (_pd.Timestamp(_d.today()) - _pd.offsets.BDay(20)).strftime("%Y-%m-%d")
    _gelecek = (_pd.Timestamp(_d.today()) + _pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    def _poz(**deg):
        kural = {"giris_tarihi": _giris, "kiyas": "YLB", "kar_sarti_puan": 2, "kar_tarihi": "2099-01-31",
                 "zaman_duragi_tarihi": "2099-12-11", "zarar_siniri_pct": -4, "baslangic_politika_faizi": 37.0}
        kural.update(deg)
        return _aj({"fonlar": {"YLB": "cephane", "BGP": "cephane", "YOT": "tahvil", "TIE": "borsa"},
                    "pozisyon_kurallari": {"YOT": kural}})
    d_poz = calistir(kok={"ayarlar.json": _poz()})
    d_poz_zarar = calistir(kok={"ayarlar.json": _poz(zarar_siniri_pct=50)})
    d_poz_bekl = calistir(kok={"ayarlar.json": _poz(giris_tarihi=_gelecek)})
    d_poz_gecersiz = calistir(kok={"ayarlar.json": _aj({"pozisyon_kurallari": {"YOT": {"giris_tarihi": _giris}}})})
    # 7 Eki tahvil altyapısı: banka teyitli giriş fiyatı ile zarar sınırına yakın senaryo (getiri ≈ −%3,5)
    sys.path.insert(0, MOCK); import requests as _mreq; sys.path.pop(0)
    _p_son = _mreq.get("https://x/v1/funds/YOT/history", {"period": "1y"}).json()["points"][-1]["price"]
    d_poz_yakin = calistir(kok={"ayarlar.json": _poz(giris_fiyati=round(_p_son / 0.965, 6))})
    # 19 Eki: kıyas fona göre (göreli) zarar sınırı — aynı −%3,5 senaryosunda fark ≈ −3,5 − YLB getirisi
    _gf = round(_p_son / 0.965, 6)
    d_poz_goreli = calistir(kok={"ayarlar.json": _poz(giris_fiyati=_gf, goreli_zarar_puan=-1)})
    _fy = ((d_poz_yakin.get("pozisyon_takip") or {}).get("YOT") or {}).get("fark_puan") or -4.0
    d_poz_goreli_yakin = calistir(kok={"ayarlar.json": _poz(giris_fiyati=_gf, goreli_zarar_puan=round(_fy / 0.85, 2))})
    d_poz_goreli_bozuk = calistir(kok={"ayarlar.json": _poz(goreli_zarar_puan=1)})
    # 20 Eki (hata #25): para piyasası fonlarındaki özel sektör tahvili payı alarmı
    _gun5 = (_pd.Timestamp(_AN[:10]) - _pd.Timedelta(days=5)).strftime("%Y-%m-%d")
    _gun60 = (_pd.Timestamp(_AN[:10]) - _pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    d_osba_yuksek = calistir(ek_env={"RADAR_MOCK_OSBA": "YLB:12"})
    d_osba_artis = calistir(tohum={"ozel_tahvil_gecmis.json": {_gun5: {"ZBJ": 1.0}, _gun60: {"ZBJ": 0.0}}},
                            ek_env={"RADAR_MOCK_OSBA": "ZBJ:6.5"})
    d_osba_eski = calistir(tohum={"ozel_tahvil_gecmis.json": {_gun60: {"ZBJ": 0.0}}}, ek_env={"RADAR_MOCK_OSBA": "ZBJ:6.5"})
    d_osba_yakin = calistir(ek_env={"RADAR_MOCK_OSBA": "BGP:8"})
    d_osba_izleme = calistir(kok={"ayarlar.json": _aj({"fonlar": {"YLB": "cephane", "IJV": "izleme", "TIE": "borsa"}})},
                             ek_env={"RADAR_MOCK_OSBA": "IJV:30"})
    # 13 Ara: "gördüm" işareti (ozel_tahvil_onay) — işaretli seviye + 2 puana / %10'a kadar bildirim yok
    _gun1 = (_pd.Timestamp(_AN[:10]) - _pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    _gun40 = (_pd.Timestamp(_AN[:10]) - _pd.Timedelta(days=40)).strftime("%Y-%m-%d")
    _osba_tohum = {"ozel_tahvil_gecmis.json": {_gun5: {"ZBJ": 1.0}}}
    _onay = lambda sev, t, ek=None: _aj({"ozel_tahvil_onay": {"ZBJ": {"seviye": sev, "tarih": t}, **(ek or {})}})
    d_onay = calistir(tohum=_osba_tohum, kok={"ayarlar.json": _onay(6.5, _gun1)}, ek_env={"RADAR_MOCK_OSBA": "ZBJ:7.2"})
    d_onay_asim = calistir(tohum=_osba_tohum, kok={"ayarlar.json": _onay(6.5, _gun1)}, ek_env={"RADAR_MOCK_OSBA": "ZBJ:8.6"})
    d_onay_eski = calistir(tohum=_osba_tohum, kok={"ayarlar.json": _onay(6.5, _gun40)}, ek_env={"RADAR_MOCK_OSBA": "ZBJ:7.2"})
    d_onay_yuksek = calistir(kok={"ayarlar.json": _onay(6.5, _gun1, {"YLB": {"seviye": 11.5, "tarih": _gun1}})},
                             ek_env={"RADAR_MOCK_OSBA": "YLB:12"})
    d_onay_bozuk = calistir(tohum=_osba_tohum, kok={"ayarlar.json": _aj({"ozel_tahvil_onay": {"ZBJ": {"seviye": "yedi"}}})},
                            ek_env={"RADAR_MOCK_OSBA": "ZBJ:7.2"})
    # 14 Ara: EVDS'ye bağlanılamayan ağır çalışma — önceki iyi veri korunur; eksik TL stresi koşulu son "var" değeriyle taşınır
    d_evds_koru = calistir(tohum={"radar.json": d}, ek_env={"RADAR_MOCK_EVDS_HATA": "1", "RADAR_AGIR": "true"})
    _gun20 = (_pd.Timestamp(_AN[:10]) - _pd.Timedelta(days=20)).strftime("%Y-%m-%d")
    _tl_dosya = lambda: json.load(open(os.path.join(EVREN["son"], "output", "tl_stres_durum.json"), encoding="utf-8"))
    _tl_tohum = lambda t: {"tl_stres_durum.json": {"durum": "STRES", "son_stres_tarihi": t, "stres_baslangic": _gun20,
                                                   "son_kosullar": {"rezerv_dususu": {"deger": True, "tarih": t}}}}
    d_enf_yedek = calistir(ek_env={"RADAR_MOCK_ENFLASYON_HATA": "1"})            # 24 Ara: yalnız yedek düştü
    d_enf_ikisi = calistir(ek_env={"RADAR_MOCK_ENFLASYON_HATA": "1", "RADAR_MOCK_EVDS_HATA": "1"})
    d_evds_geri = calistir(tohum={"radar.json": d_evds_koru})          # 22 Ara: ertesi hafif çalışma eksik serileri hemen tamamlar
    d_evds_sinir = calistir(tohum={"radar.json": {**d_evds_koru, "evds_tekrar": 5}}, ek_env={"RADAR_MOCK_EVDS_HATA": "1"})
    d_tl_tasi = calistir(tohum=_tl_tohum(_gun1), ek_env={"RADAR_MOCK_EVDS_HATA": "1"}); _tl_tasi_dosya = _tl_dosya()
    d_tl_eski = calistir(tohum=_tl_tohum(_gun20), ek_env={"RADAR_MOCK_EVDS_HATA": "1"}); _tl_eski_dosya = _tl_dosya()
    _tls = lambda x: ((((x.get("tetikler") or {}).get("firsat_radari") or {}).get("ortak") or {}).get("tl_stres") or {})
    # 22 Ara: kural sınavı uçtan uca (sentetik veri/ arşivi) + arşiv yokken not
    _sinav_gun = _pd.bdate_range(end=_AN[:10], periods=900)
    _sinav_csv = lambda g, b=100.0: "tarih,fiyat\n" + "".join(f"{t:%Y-%m-%d},{b * (1 + g) ** i:.6f}\n" for i, t in enumerate(_sinav_gun))
    _sinav_veri = {"veri/fon_YLB.csv": _sinav_csv(.0013), "veri/fon_AKU.csv": _sinav_csv(.0002), "veri/aofm.csv": _sinav_csv(0, 38.0),
             "veri/usdtry_yahoo.csv": _sinav_csv(.0008, 30.0), "veri/ons_altin_usd.csv": _sinav_csv(.0014, 2000.0), "veri/sp500.csv": _sinav_csv(.0002, 5000.0)}
    d_sinav = calistir(kok={**_sinav_veri, "ayarlar.json": _aj({"fonlar": {"YLB": "cephane", "AKU": "borsa"},
                       "kural_sinavlari": {"borsa_plani": {"tarih": "2026-01-05", "aofm": 38.0}}})})
    _sinav_dosya = json.load(open(os.path.join(EVREN["son"], "output", "kural_sinavi.json"), encoding="utf-8"))
    # 15 Ara: telefona alım-satım bildirimi — bir kez; deneme bildirimi; çalışma kimliği
    _bk = {"ayarlar.json": _aj({"bildirim_kapilari": {"gram_altin_alt": 7000}})}
    d_bildirim = calistir(kok=_bk, ek_env={"RADAR_BILDIRIM_TEST": "true", "GITHUB_RUN_ID": "7"})
    _bd = json.load(open(os.path.join(EVREN["son"], "output", "bildirim_durum.json"), encoding="utf-8"))
    _bk1 = json.load(open(os.path.join(EVREN["son"], "output", "koruma_durum.json"), encoding="utf-8"))
    # 22 Ara: kapı ikinci çalışmada teyit edilince çalar, üçüncüde susar
    d_bildirim2 = calistir(tohum={"bildirim_durum.json": _bd, "koruma_durum.json": _bk1}, kok=_bk, ek_env={"RADAR_TEST_NOW": _AN[:10] + " 10:17"})
    _bd2, _bk2 = (json.load(open(os.path.join(EVREN["son"], "output", f), encoding="utf-8")) for f in ("bildirim_durum.json", "koruma_durum.json"))
    d_bildirim3 = calistir(tohum={"bildirim_durum.json": _bd2, "koruma_durum.json": _bk2}, kok=_bk, ek_env={"RADAR_TEST_NOW": _AN[:10] + " 11:17"})
    d_kaba = calistir(kok={"ayarlar.json": _poz()}, ek_env={"EVDS_API_KEY": "", "RADAR_MOCK_TV_HATA": "1"})   # verim geçmişi yok → kaba tahmin
    # 9 Eki: EVDS'de gösterge seri yok (canlıdaki gerçek durum) → bilgi notu, Issue yok, aday listesi dosyada, haftada bir yeniden arama
    d_vyok = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_MOCK_EVDS_VERIM_YOK": "1", "RADAR_MOCK_TV_HATA": "1"})
    _vyok_dosya = json.load(open(os.path.join(EVREN["son"], "output", "verim_evds.json"), encoding="utf-8"))
    d_vyok2 = calistir_klasor(EVREN["son"], {"RADAR_MOCK_EVDS_VERIM_YOK": "1", "RADAR_AGIR": "true"})
    d_vkod = calistir(kok={"ayarlar.json": _aj({**json.loads(_poz()), "verim_evds_kodu": "TP.DIBS.G2Y"})},
                      ek_env={"RADAR_MOCK_EVDS_VERIM_YOK": "1"})
    sozlesme = sozlesme_kontrol()
    # 15 Eki: tahvil faizi kaynağı (doviz.com) bozuldu → yedekler
    d_th1 = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_MOCK_TAHVIL_HATA": "1", "RADAR_MOCK_DOVIZ_SAYFA": "yeni"})
    d_th2 = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_MOCK_TAHVIL_HATA": "1", "RADAR_MOCK_DOVIZ_SAYFA": "bot"})
    _tani = json.load(open(os.path.join(EVREN["son"], "output", "tahvil_tani.json"), encoding="utf-8"))
    for _i in range(4):                                     # art arda 4 bozuk birincil, yedek çalışıyor
        d_th2b = calistir_klasor(EVREN["son"], {"RADAR_MOCK_TAHVIL_HATA": "1", "RADAR_MOCK_DOVIZ_SAYFA": "bot"})
    d_th3 = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_MOCK_TAHVIL_HATA": "1", "RADAR_MOCK_TV_HATA": "1"})
    d_tvh = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_AGIR": "true", "RADAR_MOCK_EVDS_VERIM_YOK": "1"})
    # 15 Eki: yanlış ama "başarılı" kaynak verisi, bozuk arşiv kaydı, Fonoloji zaman aşımı
    d_sacma = calistir(tohum={"verim_gecmisi.json": {"2026-10-14": {"2Y": 3.29, "5Y": 2.35, "10Y": 3.01, "None": 4.05},
                                                     "2026-10-13": {"2Y": 39.58, "5Y": 38.62, "10Y": 35.52}}},
                       ek_env={"RADAR_MOCK_TAHVIL_SACMA": "1", "RADAR_MOCK_DOVIZ_SAYFA": "yeni"})
    _ars_sacma = json.load(open(os.path.join(EVREN["son"], "output", "verim_gecmisi.json"), encoding="utf-8"))
    d_yt1 = calistir(ek_env={"RADAR_AGIR": "true"})
    d_yt2 = calistir(ek_env={"RADAR_AGIR": "true", "RADAR_MOCK_TARAMA_HATA": "1"})
    # 17 Eki: borsa planı (kullanıcı kararı B) + panik dibi alarmı
    _gercek_ayar = json.load(open(os.path.join(KOK, "ayarlar.json"), encoding="utf-8"))
    _bp = json.load(open(os.path.join(KOK, "tests", "mock", "borsa_plani_ornek.json"), encoding="utf-8"))["borsa_plani"]   # 22 Ara: canlı plan kapandı
    def _plan(refleks=None, **degis):
        import copy
        bp_ = copy.deepcopy(_bp)
        bp_.pop("refleks", None)            # 5 Ara: eski testler refleksiz; refleks testi açıkça verir
        if refleks:
            bp_["refleks"] = refleks
        for k in bp_["kurallar"]:
            k["gerceklesti"] = False       # 1 Ara: gerçek ayarda koruma "yapıldı"; testler mekanizmayı sıfırdan dener
            k.update(degis.get(k["ad"], {}))
        return _aj({**json.loads(_poz()), "borsa_plani": bp_, "panik_dibi": _gercek_ayar["panik_dibi"]})
    d_plan = calistir(kok={"ayarlar.json": _plan()})
    d_plan2 = calistir(kok={"ayarlar.json": _plan(azalt1={"gerceklesti": True}, azalt2={"gerceklesti": True}, koruma={"seviye": 20000})})
    d_panik = calistir(kok={"ayarlar.json": _plan()}, ek_env={"RADAR_MOCK_PANIK": "1"})
    # 5 Ara: refleks (hedef zamanla iner + iz süren koruma) — gerçek ayardaki blokla uçtan uca
    _rf_gercek = _bp.get("refleks") or {}
    d_refleks = calistir(kok={"ayarlar.json": _plan(refleks={**_rf_gercek, "aktif": True})})
    _rf_dosya = json.load(open(os.path.join(EVREN["son"], "output", "borsa_refleks.json"), encoding="utf-8"))
    d_refleks_bozuk = calistir(kok={"ayarlar.json": _plan(refleks={"aktif": "evet", "baslangic": "2026-12-07"})})
    _rfb = borsa_refleks_birim()
    _ders = ders_birim()
    # 6 Ara: veri kaynakları kademe 1–2 (politika faizi otomatik, kur/BIST çapraz, DTH, swap hariç rezerv)
    _vk = veri_kaynak_birim()
    d_tcmb_yeni = calistir(ek_env={"RADAR_MOCK_TCMB": "yeni"})
    d_tcmb_bozuk = calistir(ek_env={"RADAR_MOCK_TCMB": "bozuk"})
    _rt_pdf = rt_pdf_yap(os.path.join(tempfile.mkdtemp(), "rt.pdf"))
    d_rt = calistir(ek_env={"RADAR_MOCK_RT_PDF": _rt_pdf}) if _rt_pdf else None
    _rt_gecmis_var = bool(d_rt) and os.path.exists(os.path.join(EVREN["son"], "output", "rezerv_gecmis.json"))
    _rt_tani_yol = os.path.join(EVREN["son"], "output", "rezerv_tani.json")
    _rt_tani_metin = (bool(d_rt) and os.path.exists(_rt_tani_yol)
                      and "Forward" in json.load(open(_rt_tani_yol, encoding="utf-8")).get("metin", ""))
    calistir(ek_env={"RADAR_TEST_NOW": _AN[:10] + " 18:55"})
    _ars = os.path.join(EVREN["son"], "output", "gunluk_arsiv.csv")
    _ars_bas = open(_ars, encoding="utf-8").readline() if os.path.exists(_ars) else ""
    # 6 Ara: mevduat sinyali beklenen fon getirisini de geçmeli — mock AOFM ~%37 → beklenen ~%36,3
    d_mev_yuksek = calistir(kok={"ayarlar.json": json.dumps({**_gercek_ayar, "mevduat_gercek_teklif": {"oran": 45.0, "tarih": "2026-12-06", "banka": "test"}}, ensure_ascii=False)})
    d_mev_sinir = calistir(kok={"ayarlar.json": json.dumps({**_gercek_ayar, "mevduat_gercek_teklif": {"oran": 38.5, "tarih": "2026-12-06", "banka": "test"}}, ensure_ascii=False)})
    # 17 Ara: AOFM alınamadı → beklenen fon getirisi yok → mevduat sinyali ÇIKMAZ; önceki AOFM varsa o kullanılır
    _mev45 = {"ayarlar.json": json.dumps({**_gercek_ayar, "mevduat_gercek_teklif": {"oran": 45.0, "tarih": "2026-12-06", "banka": "test"}}, ensure_ascii=False)}
    d_mev_aofm_yok = calistir(kok=_mev45, ek_env={"RADAR_MOCK_EVDS_HATA": "1"})
    d_mev_aofm_yedek = calistir(tohum={"radar.json": d_mev_yuksek}, kok=_mev45, ek_env={"RADAR_MOCK_EVDS_HATA": "1"})
    # 24 Eki (kullanıcı kararı A): koruma kuralına "panik haftası" istisnası
    _kor = _plan(koruma={"seviye": 12000})
    d_kor_ertele = calistir(kok={"ayarlar.json": _kor}, ek_env={"RADAR_MOCK_HAFTA_PANIK": "1"})
    d_kor_ikinci = calistir(kok={"ayarlar.json": _kor}, ek_env={"RADAR_MOCK_HAFTA_PANIK": "2"})
    d_kor_yavas = calistir(kok={"ayarlar.json": _kor}, ek_env={"RADAR_MOCK_HAFTA_PANIK": "3"})
    _hafta_birim = haftalik_kapanis_birim()
    # 30 Eki: küresel para akışı, USDT primi, piyasa takvimi, kalibrasyon
    _takvim = piyasa_takvimi_birim()
    _fr = firsat_radari_birim()
    d_tur = calistir(ek_env={"RADAR_MOCK_TUR_DUSUS": "1", "RADAR_MOCK_KREDI_STRES": "1"})
    # 25 Ara: dünya turu — dört sessiz ölçüm çılgınca oynasa da, hiç okunamasa da radarın geri kalanı AYNI kalmalı
    # (sahte borsa fiyatları Python'un karma tohumuna bağlı; tohum sabitlenmezse aynı çalışma bile kendinden farklı çıkıyor)
    d_dn = {ad: calistir(kok={"ayarlar.json": _aj(_gercek_ayar)}, ek_env={"PYTHONHASHSEED": "0", **ek}) for ad, ek in
            (("normal", {}), ("sicrama", {"RADAR_MOCK_DUNYA_SICRAMA": "1"}), ("hata", {"RADAR_MOCK_DUNYA_HATA": "1"}), ("bayat", {"RADAR_MOCK_DUNYA_BAYAT": "1"}))}
    def _geri_kalan(x):
        return json.dumps({"tetikler": x["tetikler"], "bildirim": x["bildirim"], "kuresel": x["kuresel"], "kural": x.get("kural_sinavi"),
                           "issue": x["saglik"]["issue_tetikleyen"], "ariza": x["saglik"]["ariza_tetikleyen"]}, sort_keys=True, ensure_ascii=False)
    _dn_ayni = {ad: _geri_kalan(x) == _geri_kalan(d_dn["normal"]) for ad, x in d_dn.items()}
    # hafif çalışma: ölçüm yeniden okunmaz, sabahki değer tarihiyle taşınır
    d_dn_hafif = calistir(tohum={"radar.json": d_dn["normal"]}, kok={"ayarlar.json": _aj(_gercek_ayar)},
                          ek_env={"RADAR_MOCK_DUNYA_HATA": "1", "RADAR_TEST_NOW": _AN[:10] + " 14:17"})
    # 1 Ara: Türkiye dolar borç risk primi (CDS yerine) + tahvil aday filtresi
    d_rpa = calistir(ek_env={"RADAR_MOCK_RISK_PRIMI_ARTIS": "1"})
    d_rph = calistir(ek_env={"RADAR_MOCK_EUROBOND_HATA": "1"})
    _tad = tahvil_aday_birim()
    _rpb = risk_primi_bekleme_birim()
    # 5 Kas (hata #29): canlı gram altın + ABD seans içi işareti
    _abd = abd_seans_birim()
    # 2 Ara: tradingview-screener kalktı → boş modül + genişlik doğrudan TradingView'dan
    _tvp = tv_paket_birim()
    d_tv_hata = calistir(ek_env={"RADAR_MOCK_TV_HATA": "1"})
    _gram = gram_canli_birim()
    d_ons = calistir(ek_env={"RADAR_MOCK_ONS_SICRAMA": "1"})
    d_ons_bozuk = calistir(ek_env={"RADAR_MOCK_ONS_BOZUK": "1"})
    # 9 Kas: Brent çapraz kontrolü aynı günün kapanışlarıyla
    d_brent_gunici = calistir(ek_env={"RADAR_MOCK_BRENT_GUNICI": "1"})
    _geride = fon_geride_birim()
    d_brent_celiski = calistir(ek_env={"RADAR_MOCK_BRENT_CELISKI": "1"})
    d_brent_gec = calistir(ek_env={"RADAR_MOCK_BRENT_GECKAPANIS": "1"})
    d_usdt_yedek = calistir(ek_env={"RADAR_MOCK_BTCTURK_HATA": "1"})
    _an_gun = _pd.Timestamp(_AN[:10])
    _usdt_gecmis = {(_an_gun - _pd.offsets.BDay(i)).strftime("%Y-%m-%d"): 0.8 for i in range(1, 8)}
    d_usdt_alarm = calistir(tohum={"usdt_prim_gecmis.json": _usdt_gecmis}, ek_env={"RADAR_MOCK_USDT_PRIM": "4.0"})
    d_usdt_yeni = calistir(ek_env={"RADAR_MOCK_USDT_PRIM": "4.0"})
    d_tatil_aksam = calistir(ek_env={"RADAR_TEST_NOW": "2026-10-29 18:17"})
    d_kalib = calistir(kok={"ayarlar.json": _poz()}, ek_env={"RADAR_AGIR": "true"})
    d_bizim_sifir = calistir(ek_env={"RADAR_MOCK_BIZIM_SIFIR": "YLB", "RADAR_AGIR": "true"})
    d_tatil_ayar = calistir(kok={"ayarlar.json": _aj({"tatiller": [{"tarih": "2026-11-02", "tur": "yanlis"}]})})
    d_plan_bozuk = calistir(kok={"ayarlar.json": _aj({"borsa_plani": {"kurallar": [{"ad": "x", "tip": "yanlis", "seviye": 12000, "islem": "?"}]}})})
    d_fz1 = calistir(ek_env={"RADAR_MOCK_FONO_TIMEOUT": "YLB"})
    d_fz2 = calistir(ek_env={"RADAR_MOCK_FONO_TIMEOUT_HEP": "YLB"})
    # 12 Eki: sabah ağır çalışması 40 dk'da iptal edildi → süre bütçesi + sert sınır
    calistir()                                             # önceki veriyi üreten temel çalışma
    _sure_klasor = EVREN["son"]
    d_butce = calistir_klasor(_sure_klasor, {"RADAR_BUTCE_DK": "0", "RADAR_AGIR": "true"})
    d_sert = calistir_klasor(_sure_klasor, {"RADAR_SERT_DK": "0.05", "RADAR_TEST_YAVAS": "8",
                                            "RADAR_TEST_NOW": "2026-10-12 08:17"})
    # 12 Eki öğlen: TEFAS hiç yanıt vermiyor (gerçek olay) → devre kesici, sadece taramanın tekrarı, yabancı oranı süre sınırı
    calistir(ek_env={"RADAR_TEST_NOW": "2026-10-09 19:00"})      # önceki gün akşamı: sağlam veri
    _tf = EVREN["son"]
    d_tf1 = calistir_klasor(_tf, {"RADAR_MOCK_TEFAS_TIMEOUT": "1", "RADAR_TEST_NOW": "2026-10-12 08:17",
                                  "RADAR_YABANCI_SURE_SN": "0", "RADAR_MOCK_TARAMA_HATA": "1"})
    _sayac2 = os.path.join(_tf, "tefas_sayac_saatlik.txt")
    d_tf2 = calistir_klasor(_tf, {"RADAR_MOCK_TEFAS_TIMEOUT": "1", "RADAR_TEST_NOW": "2026-10-12 10:17",
                                  "RADAR_MOCK_SAYAC": _sayac2})
    _cagri2 = open(_sayac2).read().split() if os.path.exists(_sayac2) else []
    for _sa in ("11:17", "12:17", "13:17"):                      # kullanıcı kararı: alınana kadar her saat denenir (sınır yok)
        d_tf5 = calistir_klasor(_tf, {"RADAR_MOCK_TEFAS_TIMEOUT": "1", "RADAR_TEST_NOW": f"2026-10-12 {_sa}"})
    d_tf3 = calistir_klasor(_tf, {"RADAR_TEST_NOW": "2026-10-12 14:17"})
    d_yedek = calistir(ek_env={"RADAR_MOCK_FON_HATA": "YLB,IJV", "RADAR_MOCK_HISTORY_HATA": "1"})  # 6 Eki: TEFAS boş + rakip geçmişleri hata
    rt = d.get("rakip_tarama") or {}; pp = rt.get("para_piyasasi") or {}
    vs = rt.get("varlik_siniflari") or {}
    _taf = ((d_poz.get("tahvil_analiz") or {}).get("fonlar") or {})
    ta_yot, ta_kb0 = _taf.get("YOT") or {}, _taf.get("KB0") or {}
    def _sen(t, dy):
        return next((x["fark_puan"] for x in ((t.get("senaryo") or {}).get("senaryolar") or []) if x["verim_degisimi_puan"] == dy), 0)
    ta = rt.get("tahvil_adaylari") or {}
    _p = os.path.join(EVREN["klasor"], "output", "fon_evreni.csv")
    _rows = list(_csv.DictReader(open(_p, encoding="utf-8"))) if os.path.exists(_p) else []
    ev_satir = len(_rows); ev_bayrak = {r["kod"]: r for r in _rows}
    def adaylar(grup, kod):
        return [a["kod"] for a in ((rt.get(grup) or {}).get("bizim", {}).get(kod, {}).get("gecis_adaylari") or [])]
    testler = [
        # (koşul, açıklama, eklendiği tarih/sebep)
        (fon["DLY"]["fiyat"] > 0,                                   "Sıfır fon fiyatı elenir (24 Eyl TEFAS DLY=0)"),
        (all(v.get("durum") != "ACIL" for v in T["reel_getiri"].values()), "Sıfır fiyat yanlış ACİL alarmı üretmez"),
        (fon["YLB"]["fiyat"] < 6,                                   "Tek günde %15+ sıçrayan fiyat elenir"),
        ("fon_YLB_veri" in d["saglik"]["hatali_moduller"],          "Şüpheli fiyat sağlık raporuna düşer"),
        (k.get("yabanci_net_alici") is True,                        "Dönüş kapısı yabancıyı EVDS'den sonra okur (24 Eyl sıra hatası)"),
        (k.get("ma200_ustu_2gun") and k.get("genislik_katilim"),    "Dönüş kapısı MA200 ve genişlik şartlarını algılar"),
        (k.get("TETIK") is True,                                    "Üç şart birlikte → dönüş kapısı açılır"),
        (str(T.get("aofm_30g_yon", "")).startswith("GEVŞEME"),      "Fiili faiz 40→37 gevşemesi algılanır (günlük frekans)"),
        (str(T.get("tufe_kaynak", "")).startswith("TÜİK"),          "Resmi TÜFE (EVDS) kullanılır"),
        (T.get("dolar_makasi_puan") is not None,                    "Dolar makası hesaplanır"),
        (bool(d.get("fon_akis")) and "YLB" in d["fon_akis"],        "Fon büyüklük/yatırımcı kaydı tutulur"),
        (d["genislik"].get("hisse_sayisi", 0) >= 100,               "Tüm piyasa genişliği tek taramayla gelir"),
        (str(d["genislik"].get("kaynak", "")).startswith("TradingView tarama") and d["genislik"].get("hisse_sayisi") == 580
         and d["genislik"].get("yukselen_orani_pct") == 60.0,     "Genişlik doğrudan TradingView'dan, sadece endeks üyeleriyle (580 hisse, %60)"),
        ((d.get("genislik_bist30") or {}).get("hisse_sayisi") == 30,  "BIST 30 genişliği de aynı yoldan gelir (30 üye)"),
        (_tvp == ["OK", "False", "True", "ImportError"],          "tradingview-screener yoksa borsapy yine açılır (boş modül), paket kullanılırsa anlaşılır hata"),
        ("hata" in d_tv_hata["genislik"] and "genislik_tum_piyasa" in d_tv_hata["saglik"].get("hatali_moduller", {}),
                                                                    "TradingView taraması düşerse genişlik 'alınamadı' olur ve sağlıkta görünür"),
        (T.get("reel_getiri_yontem", "").startswith("NET"),         "Reel getiri NET (stopaj sonrası) hesaplanır"),
        ("TIE" not in T.get("reel_getiri", {}),                     "Reel getiri sadece cephane fonlarına uygulanır"),
        # --- 7 Eki tahvil altyapısı: faiz duyarlılığı, senaryo, verim geçmişi ---
        (1.3 <= ((ta_yot.get("etkin_sure") or {}).get("sure_yil") or 0) <= 1.7 and ((ta_yot.get("etkin_sure") or {}).get("r2") or 0) >= 0.5,
                                                                    "Tahvil: YOT'un faiz duyarlılığı (~1,5 yıl) veriden doğru hesaplanır"),
        (3.6 <= ((ta_kb0.get("etkin_sure") or {}).get("sure_yil") or 0) <= 4.4, "Tahvil: uzun vadeli fonun (~4 yıl) daha yüksek duyarlılığı ayırt edilir"),
        (_sen(ta_yot, -2) > 0 and _sen(ta_yot, 2) < 0,             "Senaryo: faiz düşerse tahvil fonu para piyasasını geçer, yükselirse geride kalır"),
        (isinstance((ta_yot.get("senaryo") or {}).get("basabas_verim_degisimi_puan"), (int, float)), "Senaryo: başabaş faiz değişimi hesaplanır"),
        ((d_poz.get("verim_evds") or {}).get("kod") == "TP.DIBS.G2Y", "Verim: EVDS'de 2 yıllık gösterge serisi adla bulunur (5 yıllık seçilmez)"),
        ((d_poz.get("verim_arsivi") or {}).get("gun_sayisi", 0) >= 1, "Verim: günlük tahvil faizi arşivi tutulur"),
        # --- 9 Eki: EVDS gösterge serisi bulunamazsa (canlı durum) ---
        (str(d_vyok["saglik"]["tum_moduller"].get("verim_evds", "")).startswith("NOT:")
         and "verim_evds" not in d_vyok["saglik"].get("issue_tetikleyen", []),
                                                                    "Verim: EVDS'de seri yoksa bilgi notu düşer, Issue (bildirim) açılmaz"),
        (any("TP.MKNETHAR.M2" in str(x) for x in _vyok_dosya.get("adaylar", [])) and _vyok_dosya.get("kod") is None,
                                                                    "Verim: incelenen EVDS adayları dosyaya yazılır (gerçek sütun adlarıyla okunur)"),
        ("yeniden aranacak" in str((d_vyok2.get("verim_evds") or {}).get("durum", "")),
                                                                    "Verim: bulunamayan seri her çalışmada değil haftada bir yeniden aranır"),
        ("KABA TAHMİN" in str((((d_vyok.get("tahvil_analiz") or {}).get("fonlar") or {}).get("YOT") or {}).get("sure_kaynagi"))
         and d_vyok["saglik"]["tum_moduller"].get("tahvil_analiz") == "OK",
                                                                    "Verim: seri yokken tahvil analizi çalışmaya devam eder (kaba tahmin etiketiyle)"),
        ((d_vkod.get("verim_evds") or {}).get("kod") == "TP.DIBS.G2Y" and "elle" in str((d_vkod.get("verim_evds") or {}).get("ad")),
                                                                    "Verim: ayarlar.json'daki 'verim_evds_kodu' ile seri elle verilebilir"),
        # --- 12 Eki: süre yönetimi ---
        (str(d_butce["saglik"]["tum_moduller"].get("rakip_tarama", "")).startswith("NOT: süre")
         and "rakip_tarama" not in d_butce["saglik"].get("issue_tetikleyen", [])
         and bool((d_butce.get("rakip_tarama") or {}).get("para_piyasasi")),
                                                                    "Süre: bütçe dolunca ağır tarama atlanır, önceki tarama korunur, bildirim açılmaz"),
        ("rakip_tarama" not in (d_butce.get("agir_tekrar_denenecek") or []),
                                                                    "Süre: bütçeyle atlanan tarama her saat yeniden denenmez (akşam çalışması yapar)"),
        (bool(d_butce.get("tahvil_analiz")),                       "Süre: tahvil analizi atlanırsa önceki sonuç korunur"),
        (isinstance(d_butce["saglik"].get("en_yavas_moduller_sn"), dict) and d_butce["saglik"]["en_yavas_moduller_sn"]
         and isinstance(d_butce.get("calisma_suresi_dk"), (int, float)),
                                                                    "Süre: her modülün süresi ölçülür, en yavaşlar raporlanır"),
        ("sert süre" in str(d_sert.get("cokme", "")) and bool((d_sert.get("bist100") or {}).get("son_fiyat")),
                                                                    "Süre: sert sınırda çalışma kesilir, önceki veri korunur (iş iptal edilmez)"),
        (d_sert.get("agir_slot") == "2026-10-12-sabah",            "Süre: sert sınıra takılan ağır pencere kullanılmış sayılır (saatlik deneme zinciri olmaz)"),
        # --- 12 Eki: TEFAS kesintisi ---
        (str(d_tf1["saglik"]["tum_moduller"].get("tefas_devre", "")).startswith("NOT:")
         and any("bu turda atlandı" in str(v) for k, v in d_tf1["saglik"]["tum_moduller"].items() if k.startswith("yedek_borsapy_fon_")),
                                                                    "TEFAS: iki ağ hatasından sonra diğer TEFAS çağrıları denenmez (devre kesici)"),
        (not any(k.startswith(("fon_bilgi_", "fon_ucret_")) or k in [f"fon_{c}" for c in ("YLB", "IJV", "ZBJ", "BGP", "YOT", "TIE", "AKU")]
                 for k in d_tf1["saglik"].get("issue_tetikleyen", [])),
                                                                    "TEFAS: Fonoloji çalışırken yedek bilgi/ücret hataları bildirim açmaz"),
        (d_tf1.get("agir_slot") == "2026-10-12-sabah" and d_tf1.get("rakip_tekrar") == 1
         and bool((d_tf1.get("rakip_tarama") or {}).get("para_piyasasi")),
                                                                    "TEFAS: tarama başarısızsa ağır pencere tüketilir, önceki tarama korunur, tekrar sayacı başlar"),
        (_cagri2.count("screen") == 1 and len(_cagri2) <= 3,       "Döngü yok: saatlik tekrarda TEFAS'a en fazla 3 istek gider (tarama 1 kez, fon verisi devre kesiciyle 2)"),
        (d_tf2.get("rakip_tekrar") == 2 and not d_tf2.get("agir_calisma"),
                                                                    "TEFAS: sonraki saatte sadece tarama yeniden denenir (bütün ağır iş değil)"),
        (d_tf5.get("rakip_tekrar") == 5 and d_tf5.get("tefas_yedek_tekrar") == 5,
                                                                    "TEFAS: tarama ve yedek fon verisi alınana kadar her saat yeniden denenir (üst sınır yok)"),
        (d_tf1.get("tefas_yedek_tekrar") == 1 and not d_tf3.get("tefas_yedek_tekrar")
         and str(d_tf3.get("tefas_yedek_zamani", "")).startswith("2026-10-12 14") and bool(d_tf3.get("fonlar_borsapy", {}).get("YLB")),
                                                                    "TEFAS: düzelince yedek fon verisi (çapraz kontrol) aynı gün alınır, sayaç sıfırlanır"),
        (not d_tf3.get("rakip_tekrar") and str((d_tf3.get("rakip_tarama") or {}).get("zaman", "")).startswith("2026-10-12 14"),
                                                                    "TEFAS: düzelince tarama yenilenir ve sayaç sıfırlanır"),
        (str(d_tf5["saglik"]["tum_moduller"].get("kaynak_tefas", "")).startswith("UYARI")
         and "kaynak_tefas" in d_tf5["saglik"].get("issue_tetikleyen", []),
                                                                    "Karne: bir kaynak art arda başarısız olursa bildirim açılır (erişimi düzelt / yeni kaynak)"),
        ("kaynak_tefas" not in d_tf3["saglik"]["tum_moduller"]
         and {"08", "10", "11", "12", "13"} <= set(((d_tf3.get("kaynak_karnesi") or {}).get("tefas") or {}).get("basarisiz_saatler", {})),
                                                                    "Karne: kaynak düzelince uyarı kalkar; başarısız olduğu saatler kayıtlı"),
        (((d_tf3.get("kaynak_karnesi") or {}).get("fonoloji") or {}).get("ardisik_basarisiz") == 0
         and os.path.exists(os.path.join(_tf, "output", "kaynak_karnesi.json")),
                                                                    "Karne: her kaynağın geçmişi dosyada birikir (Fonoloji kesintisiz)"),
        (str(d_tf1["saglik"]["tum_moduller"].get("yabanci_orani", "")).startswith("NOT:")
         and "önceki veri" in str((d_tf1.get("yabanci") or {}).get("not_onbellek", "")),
                                                                    "Yabancı oranı: kaynak yavaşsa süre sınırında durur, önceki veri kullanılır, bildirim yok"),
        # --- 15 Eki: tahvil faizi yedekleri + TradingView geçmişi ---
        (d_th1.get("tahvil_kaynak") == "doviz.com (kendi okuma)" and str(d_th1["saglik"]["tum_moduller"].get("tahvil", "")).startswith("NOT")
         and "tahvil" not in d_th1["saglik"].get("issue_tetikleyen", [])
         and any(x.get("maturity") == "2Y" and abs(x.get("yield", 0) - 39.58) < 0.01 for x in d_th1.get("tahvil") or []),
                                                                    "Tahvil: borsapy okuyamazsa doviz.com sayfası kendi yöntemimizle okunur (tablo kimliğine bağlı değil)"),
        (str(d_th2.get("tahvil_kaynak", "")).startswith("TVC:TR02Y") and not any(k.startswith("tahvil") for k in d_th2["saglik"].get("issue_tetikleyen", [])),
                                                                    "Tahvil: sayfa da okunamazsa TradingView yedeği devreye girer, bildirim açılmaz"),
        (_tani.get("bot_isareti") is True and _tani.get("baslik") == "Just a moment...",
                                                                    "Tahvil: okunamayan sayfanın ne döndürdüğü tanı dosyasına yazılır (bot sayfası teşhisi)"),
        (str(d_th2b["saglik"]["tum_moduller"].get("kaynak_tahvil_faizi", "")).startswith("NOT")
         and "kaynak_tahvil_faizi" not in d_th2b["saglik"].get("issue_tetikleyen", []),
                                                                    "Karne: birincil kaynak bozuk ama yedeği çalışıyorsa uyarı değil not düşer"),
        ("tahvil" in d_th3["saglik"].get("issue_tetikleyen", []),  "Tahvil: bütün kaynaklar bozuksa bildirim açılır"),
        ((d_tvh.get("verim_tv") or {}).get("dogrulandi") is True and (d_tvh.get("verim_tv") or {}).get("kod") == "TVC:TR02Y"
         and (d_tvh.get("verim_tv") or {}).get("gozlem", 0) >= 400,
                                                                    "Tahvil: 2 yıllık faizin 2 yıllık geçmişi TradingView'den alınır, kendi arşivimizle doğrulanır"),
        (str((d_tvh.get("tahvil_analiz") or {}).get("verim_kaynagi", "")).startswith("TradingView")
         and 1.3 <= ((((d_tvh.get("tahvil_analiz") or {}).get("fonlar") or {}).get("YOT") or {}).get("etkin_sure") or {}).get("sure_yil", 0) <= 1.7,
                                                                    "Tahvil: EVDS'de seri yokken bile YOT'un faize duyarlılığı geçmiş veriden hesaplanır (kaba tahmin bitti)"),
        (abs((d_tvh.get("verim_tv") or {}).get("ortalama_fark_puan", 9) if (d_tvh.get("verim_tv") or {}).get("ortalama_fark_puan") is not None else 9) < 0.05,
                                                                    "Tahvil: TradingView yarıyıllık verimi yıllık bileşiğe çevrilir (birim farkı ~3,3 puan giderilir)"),
        (d_sacma.get("tahvil_kaynak") == "doviz.com (kendi okuma)" and "makul değil" in str(d_sacma["saglik"]["tum_moduller"].get("tahvil", "")),
                                                                    "Tahvil: kaynak 'çalıştı' ama değer saçmaysa (2Y=3,29) başarısız sayılır, yedeğe geçilir"),
        ("2026-10-14" not in _ars_sacma and _ars_sacma.get("2026-10-13", {}).get("2Y") == 39.58
         and all(5 <= v <= 80 for e in _ars_sacma.values() for v in e.values()),
                                                                    "Tahvil: arşivdeki bozuk kayıtlar temizlenir, sağlamlar korunur"),
        (d_fz1["saglik"]["tum_moduller"].get("fonoloji_YLB") == "OK" and d_fz1.get("fonlar_kaynak", {}).get("YLB") == "fonoloji",
                                                                    "Fonoloji: tek seferlik zaman aşımında bir kez daha denenir, veri gelir"),
        (str(d_fz2["saglik"]["tum_moduller"].get("fonoloji_YLB", "")).startswith("NOT") and "fonoloji_YLB" not in d_fz2["saglik"].get("issue_tetikleyen", [])
         and d_fz2.get("fonlar_kaynak", {}).get("YLB") == "borsapy",
                                                                    "Fonoloji: kalıcı zaman aşımında TEFAS yedeği kullanılır, bildirim değil not düşer"),
        (d_yt1.get("yabanci_kaynak") == "İş Yatırım tarama (toplu)" and (d_yt1.get("yabanci") or {}).get("bugun_ort_yabanci_orani") == 41.0,
                                                                    "Yabancı oranı: tek istekle (İş Yatırım tarama) alınır, sadece BIST 30 hisseleri kullanılır"),
        (d_yt2.get("yabanci_kaynak") == "hisse hisse (yedek)" and str(d_yt2["saglik"]["tum_moduller"].get("yabanci_orani_toplu", "")).startswith("NOT")
         and "yabanci_orani_toplu" not in d_yt2["saglik"].get("issue_tetikleyen", []),
                                                                    "Yabancı oranı: toplu tarama çalışmazsa eski yöntem yedek olarak devreye girer, bildirim açılmaz"),
        ((lambda bpk: bpk.get("azalt1") == "TETİKLENDİ" and bpk.get("azalt2") == "TETİKLENDİ" and bpk.get("plan1") == "BEKLİYOR"
                     and bpk.get("koruma") == "BEKLİYOR")({k["ad"]: k["durum"] for k in ((d_plan["tetikler"].get("borsa_plani") or {}).get("kurallar") or [])})
         and "borsa_plani_azalt1" in d_plan["saglik"].get("issue_tetikleyen", []),
                                                                    "Borsa planı: seviye görülünce kural tetiklenir ve bildirim açılır (12.200 / 12.600 azaltma)"),
        ((lambda bpk: bpk.get("azalt1") == "YAPILDI" and bpk.get("koruma") == "TETİKLENDİ")({k["ad"]: k["durum"] for k in ((d_plan2["tetikler"].get("borsa_plani") or {}).get("kurallar") or [])})
         and "borsa_plani_azalt1" not in d_plan2["saglik"]["tum_moduller"] and "borsa_plani_koruma" in d_plan2["saglik"].get("issue_tetikleyen", []),
                                                                    "Borsa planı: yapıldı işaretli kural susar; haftalık koruma seviyesi altında koruma tetiklenir"),
        (((d_panik["tetikler"].get("borsa_plani") or {}).get("panik_dibi") or {}).get("durum") == "ALARM"
         and "panik_dibi" in d_panik["saglik"].get("issue_tetikleyen", [])
         and ((d_plan["tetikler"].get("borsa_plani") or {}).get("panik_dibi") or {}).get("durum") == "YOK",
                                                                    "Panik dibi: sert düşüş + yüksek hacim + ertesi gün dönüş → alarm; normal günde alarm yok"),
        # 5 Ara: borsa planı refleksi (kullanıcı kararı: hedef zamanla iner + iz süren koruma)
        # 6 Ara: tahmin turu dersleri
        (_ders.get("ocak", {}).get("durum") == "OK" and _ders.get("ocak", {}).get("reel_net_pct", 0) < 0
         and _ders.get("ocak", {}).get("karar_olcusu", "").startswith("90"),
                                                                    "Ocak zammı: 30 günlük ölçü eksi gösterse de karar 90 gün / 3 ay TÜFE ile verilir (boşuna alarm yok)"),
        (_ders.get("kotu", {}).get("durum") == "ACIL",              "Gerçekten zayıf fon getirisi 90 günlük ölçüyle de ACİL olur"),
        (_ders.get("eski", {}).get("durum") == "OK" and _ders.get("eski", {}).get("karar_olcusu", "").startswith("30"),
                                                                    "90 gün verisi yoksa eski 30 gün ölçüsüne düşer ve bunu yazar"),
        (_ders.get("bek") == [37.1, None, 38.3],                    "Beklenen fon getirisi = 0,6×AOFM + 0,4×AOFM(30g önce) − 0,7 (eksik veride güvenli)"),
        ([b.get("durum") for b in (_ders.get("stres") or [{}] * 6)[:6]] == ["STRES", "BEKLE", "INDIR", "YOK", "STRES", "YOK"]
         and (_ders.get("stres") or [None] * 8)[1].get("kalan_gun") == 15 and (_ders.get("stres") or [None] * 8)[6] == "2027-01-10"
         and (_ders.get("stres") or [None] * 8)[7] == "2026-12-07",
                                                                    "TL stresi bitince 28 gün beklenir, sonra 'indir' sinyali; 90 gün sonra düşer; yeniden stres sayacı sıfırlar"),
        ((lambda v: v.get("ppf_beklenen_yillik") is not None and "fark_beklenen" in v)
         ((d_mev_yuksek["tetikler"].get("firsat_radari") or {}).get("varliklar", {}).get("mevduat", {}).get("bekle", {}))
         and any(x.get("anahtar") == "mevduat_teklif" and "beklenen" in x.get("sinyal", "")
                 for x in (d_mev_yuksek["tetikler"].get("firsat_radari") or {}).get("varliklar", {}).get("mevduat", {}).get("sinyaller", [])),
                                                                    "Yüksek teklif (%45) hem geçmiş hem beklenen fon getirisini 3 puan geçince mevduat sinyali çıkar"),
        (not any(x.get("anahtar") == "mevduat_teklif"
                 for x in (d_mev_sinir["tetikler"].get("firsat_radari") or {}).get("varliklar", {}).get("mevduat", {}).get("sinyaller", [])),
                                                                    "Sınırdaki teklif (%38,5) beklenen fon getirisini 3 puan geçmiyorsa mevduat sinyali çıkmaz"),
        (not any(x.get("anahtar") == "mevduat_teklif" for x in (d_mev_aofm_yok["tetikler"].get("firsat_radari") or {}).get("varliklar", {}).get("mevduat", {}).get("sinyaller", []))
         and str(d_mev_aofm_yok["saglik"]["tum_moduller"].get("mevduat_karsilastirma", "")).startswith("NOT:"),
                                                                    "Fonlama faizi alınamazsa mevduat sinyali çıkmaz (eksik veri kuralı gevşetmez), not düşülür"),
        (any(x.get("anahtar") == "mevduat_teklif" for x in (d_mev_aofm_yedek["tetikler"].get("firsat_radari") or {}).get("varliklar", {}).get("mevduat", {}).get("sinyaller", []))
         and str(d_mev_aofm_yedek["saglik"]["tum_moduller"].get("aofm_onceki_veri", "")).startswith("NOT:")
         and ((d_mev_aofm_yedek.get("tcmb") or {}).get("aofm") or {}).get("onceki_veri") is True,
                                                                    "Fonlama faizi alınamazsa önceki çalışmanın değeri kullanılır, kıyas yapılır ve not düşülür"),
        (all("karar_olcusu" in v for v in d["tetikler"].get("reel_getiri", {}).values()) and d["tetikler"].get("tufe_3ay") is not None,
                                                                    "Radar 3 aylık TÜFE'yi ve her fon için hangi ölçüyle karar verdiğini yazar"),
        ((d["tetikler"].get("firsat_radari") or {}).get("ortak", {}).get("tl_stres", {}).get("sonrasi", {}).get("durum") in ("STRES", "YOK"),
                                                                    "TL stresi sonrası durumu rapora girer"),
        (_rfb.get("kapali") == [{"azalt1": 12200, "azalt2": 12600, "plan1": 14000, "koruma": 10500}, None, []],
                                                                    "Refleks kapalıyken (aktif=false) kurallar eski sabit seviyelerinde kalır, iz koruma eklenmez"),
        (_rfb.get("tohum") == [{"azalt1": 12200, "azalt2": 12600, "plan1": 14000, "koruma": 10500, "iz_koruma": 10160.0}, "2027-01-18", 10922.0, []],
                                                                    "Refleks ilk gün: hedefler aynı; iz koruma = son haftalık kapanışın %7 altı (10.922 → 10.160); ilk adım 18 Oca"),
        (_rfb.get("kapanis_eski") == [12200, 0],                    "Adım günü gelse de o güne ait tamamlanmış kapanış yoksa hedef inmez (eski veriyle adım atılmaz)"),
        ((_rfb.get("adim1") or [None])[0] == {"azalt1": 11770.0, "azalt2": 12040.0, "plan1": 14000, "koruma": 10500, "iz_koruma": 10160.0}
         and (_rfb.get("adim1") or [0, 0, 0, 0])[1:] == [[12200], 1, "2027-03-01"],
                                                                    "1. adım: ulaşılmamış hedefler kapanışa mesafenin 1/3'ü kadar iner (12.200→11.770, 12.600→12.040); yapılmış kurallara dokunulmaz"),
        (_rfb.get("tekrar_yok") == [1, 11770.0, []],                "Aynı adım ikinci kez uygulanmaz (saatlik çalışmalar hedefi tekrar tekrar indirmez)"),
        ((_rfb.get("adim2_taban") or {}).get("azalt1") == 11770.0 and (_rfb.get("adim2_taban") or {}).get("azalt2") == 11950.0,
                                                                    "Taban: hedef kapanışın %3 üstünden aşağı inmez; hedef asla yükselmez (11.600'de: 11.770 kalır, 12.040→11.950)"),
        (_rfb.get("ulasilmis") == 11770.0,                          "Kapanış hedefin üstündeyse hedef değiştirilmez (kural kendisi tetiklenir)"),
        (_rfb.get("iz_yukselir") == 11160.0 and _rfb.get("iz_inmez") == 11160.0,
                                                                    "İz süren koruma: borsa 12.000'e çıkınca koruma 11.160'a kayar; sonra düşse de koruma aşağı inmez"),
        (_rfb.get("sifir") == [0, 11000.0, 12200],                  "Başlangıç tarihi değişirse refleks sıfırdan başlar (eski adımlar taşınmaz)"),
        (_rfb.get("toplu") == [2, 11490.0, "2027-04-12"],           "Kaçırılmış adımlar sırayla uygulanır (radar günlerce çalışmasa da takvim kaymaz)"),
        (_rfb.get("iz_yapildi") == [True],                          "İz koruma satışı yapıldı işaretlenince kural susar"),
        ((lambda bp_: (lambda kr: "iz_koruma" in kr and bp_.get("haftalik_kapanis") is not None
                       and kr["iz_koruma"]["seviye"] == round(bp_["haftalik_kapanis"] * (1 - float(_rf_gercek.get("iz_koruma_pct", 7.0)) / 100) / 10) * 10
                       and kr["iz_koruma"]["durum"] == "BEKLİYOR")({k["ad"]: k for k in bp_.get("kurallar") or []})
          )(d_refleks["tetikler"].get("borsa_plani") or {})
         and _rf_dosya.get("baslangic") == "2026-12-07" and _rf_dosya.get("en_yuksek_haftalik") is not None
         and "borsa_plani_iz_koruma" not in d_refleks["saglik"]["tum_moduller"],
                                                                    "Refleks uçtan uca: iz koruma rapora girer, durum dosyası (output/borsa_refleks.json) yazılır, ilk gün alarm yok"),
        ("borsa_plani" in str(d_refleks_bozuk["saglik"]["hatali_moduller"].get("ayarlar")),
                                                                    "Bozuk refleks ayarı (aktif 'evet') reddedilir ve sağlıkta görünür"),
        ({k["ad"]: k for k in ((d_kor_ertele["tetikler"].get("borsa_plani") or {}).get("kurallar") or [])}.get("koruma", {}).get("durum") == "ERTELENDİ (panik haftası)"
         and "borsa_plani_koruma_ertelendi" in d_kor_ertele["saglik"].get("issue_tetikleyen", [])
         and "borsa_plani_koruma" not in d_kor_ertele["saglik"]["tum_moduller"],
                                                                    "Koruma: seviyenin altına ilk inilen haftada panik günü varsa satış 1 hafta ertelenir ve bildirilir"),
        ({k["ad"]: k for k in ((d_kor_ikinci["tetikler"].get("borsa_plani") or {}).get("kurallar") or [])}.get("koruma", {}).get("durum") == "TETİKLENDİ"
         and "borsa_plani_koruma" in d_kor_ikinci["saglik"].get("issue_tetikleyen", []),
                                                                    "Koruma: ikinci hafta da altındaysa panik olsa bile satış tetiklenir"),
        ({k["ad"]: k for k in ((d_kor_yavas["tetikler"].get("borsa_plani") or {}).get("kurallar") or [])}.get("koruma", {}).get("durum") == "TETİKLENDİ"
         and "borsa_plani_koruma" in d_kor_yavas["saglik"].get("issue_tetikleyen", []),
                                                                    "Koruma: panik günü olmadan (yavaş düşüş) altında kapanış → satış tetiklenir"),
        (_hafta_birim == ["True", "90.0", "100.0", "2026-10-23"],
                                                                    "Haftalık kapanış: pazartesi seans içinde son bitmiş hafta doğru seçilir (2 hafta öncesi değil)"),
        ("borsa_plani" in str(d_plan_bozuk["saglik"]["hatali_moduller"].get("ayarlar")),
                                                                    "Borsa planı: ayarlar.json'da hatalı kural reddedilir, uyarı verilir"),
        (sozlesme["ok"],                                            "Sözleşme: sahte borsapy, gerçek borsapy ile aynı arama sütunlarını ve betiğin kullandığı parametreleri taşır"
                                                                    + ("" if sozlesme["gercek"] else " (gerçek borsapy yüklü değil — ATLANDI)")),
        ("KABA TAHMİN" in str((((d_kaba.get("tahvil_analiz") or {}).get("fonlar") or {}).get("YOT") or {}).get("sure_kaynagi")),
                                                                    "Tahvil: geçmiş veri yoksa duyarlılık 'KABA TAHMİN' diye açıkça etiketlenir"),
        (str(((d_poz_yakin.get("pozisyon_takip") or {}).get("YOT") or {}).get("giris_fiyati_kaynak", "")).startswith("banka"),
                                                                    "Pozisyon: bankadan teyitli giriş fiyatı esas alınır"),
        ("pozisyon_YOT_yakin" in d_poz_yakin["saglik"]["tum_moduller"] and "pozisyon_YOT_yakin" not in d_poz_yakin["saglik"].get("issue_tetikleyen", []),
                                                                    "Pozisyon: zarar sınırına yaklaşınca bildirimsiz erken not düşer"),
        # --- 3 Kas: mevduat sinyali gerçek teklifle kalibre ---
        (_fr.get("mevduat4") == "BEKLE" and "gerçek teklif" in _fr.get("mvkaynak4", "") and _fr.get("mevduat5") == "DEĞERLENDİR",
                                                                    "Fırsat radarı: son 30 günde alınmış gerçek banka teklifi varsa onunla kıyaslar; 30 gün geçince yeniden teklif ister"),
        # --- 2 Kas: yanlış rotasyon sinyali (hata #28) ---
        ("rotasyon_YLB" not in _fr.get("ppf1", []) and "firsat_rotasyon_YLB_EIL_suphe" in _fr.get("suphe1", []),
                                                                    "Fırsat radarı: gerçekçi olmayan fark (para piyasasında 47 puan) sinyal üretmez, şüphe notu düşer"),
        ("rotasyon_BGP" in _fr.get("ppf1", []) and any("ZZB" in x for x in _fr.get("ppf_sinyal1", [])),
                                                                    "Fırsat radarı: aday bazında susturma — susturulan aday atlanır, sıradaki aday önerilir"),
        ("getiri" in str((((d_bizim_sifir.get("rakip_tarama") or {}).get("para_piyasasi") or {}).get("bizim") or {}).get("YLB", {}).get("hata", ""))
         and "rakip_YLB_getiri_yok" in d_bizim_sifir["saglik"]["tum_moduller"],
                                                                    "Rakip tarama: bizim fonun getirisi 0/eksik gelirse karşılaştırma yapılmaz (sahte adaylar oluşmaz)"),
        # --- 31 Eki: fırsat radarı (otopilot) ---
        (set(_fr.get("altin1", [])) >= {"altin_tl_sigorta", "altin_basamak_1"} and _fr.get("ozet1", {}).get("altin") == "AL/ARTIR",
                                                                    "Fırsat radarı: TL stresinde ve zirveden −%18'de (1. basamak) altın sinyali verir"),
        # --- 19 Kas: kademeli altın alımı (Fed şartı yok) + geçiş adayında özel sektör borcu filtresi ---
        (_fr.get("altin6") == ["altin_basamak_1", "altin_basamak_2"] and _fr.get("ozet6") == "AL/ARTIR"
         and any("%22.5" in x and "Fed gevşemiyor" in x for x in _fr.get("oneri6", [])),
                                                                    "Altın basamakları: Fed faiz artırırken de −%24'te 1. ve 2. basamak (hedef pay %22,5) sinyali verir"),
        (_fr.get("altin7") == [] and _fr.get("altin8") == ["altin_basamak_1", "altin_basamak_2", "altin_basamak_3"]
         and [b.get("ulasildi") for b in _fr.get("basamak6", [])] == [True, True, False],
                                                                    "Altın basamakları: −%17'de sinyal yok, −%31'de üç basamak; raporda hangi basamağa ulaşıldığı görünür"),
        (_fr.get("yeniden6") == ["NOT: ", "UYARI"] and _fr.get("yeniden8") == ["NOT: ", "NOT: ", "UYARI"] and _fr.get("eski9") == "UYARI",
                                                                    "Bildirim tekrarı: 3 gün içinde kalkıp yeniden açılan sinyal yalnızca NOT verir; yeni basamak ve eski kalkış yine bildirir"),
        (_fr.get("ozel1") == ["firsat_rotasyon_YLB_IRY_ozel"] and "41.69" in _fr.get("ozel_metin1", "")
         and "rotasyon_YLB" not in _fr.get("ppf1", []) and any("ZZB" in x for x in _fr.get("ppf_sinyal1", [])),
                                                                    "Geçiş filtresi: özel sektör borcu %10'u aşan aday (IRY %41,7) önerilmez, not düşer; düşük riskli aday önerilir"),
        # --- 22 Ara: KHP olayı — kaynak kapalı fona "TEFAS'ta İşlem Görmüyor" diyor, 1 yıllık getiri boş ---
        (_fr.get("tefas10", {}).get("rotasyon_YLB", "").startswith("YLB yerine PRX") and "rotasyon_ZBJ" not in _fr.get("tefas10", {"rotasyon_ZBJ": 1})
         and _fr.get("tefas_not10") == ["firsat_rotasyon_YLB_KHX_tefas", "firsat_rotasyon_ZBJ_KHX_tefas"],
                                                                    "Geçiş filtresi: TEFAS'ta işlem görmeyen aday önerilmez, not düşer; işlem gören sıradaki aday önerilir"),
        ("1 yıllık geçmişi yok" in _fr.get("tefas10", {}).get("rotasyon_BGP", "") and "None" not in str(_fr.get("tefas10", "None")),
                                                                    "Geçiş metni: 1 yılı dolmamış adayda 'None' yerine '1 yıllık geçmişi yok' yazar"),
        (_fr.get("tahvil1") == ["tahvil_cik_YOT"] and "GUX" in _fr.get("tahvil_not1", "")
         and set(_fr.get("tahvil3", [])) == {"tahvil_cik_YOT", "tahvil_gir_GUX"},
                                                                    "Fırsat radarı: tahvil ÇIK/AL sinyalleri; TL stresi varken giriş (AL) bastırılır ve not düşer (1 Ara)"),
        (all((_fr.get("yfv") or {}).get(k, [[], ""])[0] == ["tahvil_cik_YOT"] and (_fr["yfv"][k][1]).startswith("NOT") for k in ("guvenilmez", "sure_yok", "geride", "veri_yok"))
         and set((_fr.get("yfv") or {}).get("iyi", [[]])[0]) == {"tahvil_cik_YOT", "tahvil_gir_GUX"} and "%7.6" in _fr["yfv"]["geride"][1],
                                                                    "Tahvil girişi: süre tahmini güvenilmezse, fon 3 ayda gerçekten gerideyse ya da veri yoksa sinyal yok (not düşer); çıkış sinyali etkilenmez"),
        ("borsa_panik_dibi" in _fr.get("borsa1", []) and "rotasyon_TIE" not in _fr.get("borsa1", []) and "mevduat_teklif" in _fr.get("mevduat1", []),
                                                                    "Fırsat radarı: panik dibinde borsa, kalıcı farkta mevduat sinyali; kullanıcının kapattığı geçiş susturulur"),
        (_fr.get("yurtdisi1") == ["SUSTURULDU"] and "firsat_yurtdisi_hisse" not in _fr.get("uyari1", []),
                                                                    "Fırsat radarı: susturulan sinyal raporda görünür ama bildirim üretmez"),
        ("firsat_altin_tl_sigorta" in _fr.get("uyari1", []) and not _fr.get("uyari2") and "firsat_altin_tl_sigorta" in _fr.get("not2", []),
                                                                    "Fırsat radarı: yeni sinyal bir kez bildirilir, sürdükçe sadece not düşer (bildirim yağmuru yok)"),
        ("firsat_altin_tl_sigorta_kalkti" in _fr.get("kalkti3", []) and _fr.get("altin3") == "BEKLE",
                                                                    "Fırsat radarı: koşul ortadan kalkınca sinyal kapanır ve not düşer"),
        (isinstance((d["tetikler"].get("firsat_radari") or {}).get("ozet"), dict)
         and set((d["tetikler"].get("firsat_radari") or {}).get("ozet", {})) >= {"altin", "doviz", "mevduat", "borsa", "tahvil", "yurtdisi"},
                                                                    "Fırsat radarı: her çalışmada tüm varlık sınıfları için durum üretilir"),
        # --- 5 Kas (hata #29): canlı gram altın, ABD seans içi ---
        ([x[:2] for x in _abd] == [["True", "False"], ["False", "False"], ["False", "False"], ["True", "False"], ["False", "False"]],
                                                                    "ABD seansı: NY seansı açıkken son bar kısmi (yaz/kış saati, açılış öncesi, tatil); BIST dışı eski davranış korunur"),
        (all(len(x) == 3 and x[2] == "True" for x in _abd),         "ABD seansı: zoneinfo yoksa yedek yaz saati kuralı aynı NY saatini verir"),
        ((_gram.get("a") or {}).get("durum") == "OK" and abs(((_gram.get("a") or {}).get("canli") or 0) - 6630.0) < 1
         and abs(((_gram.get("a") or {}).get("kalibrasyon_orani") or 0) - 1.01) < 0.001
         and abs(((_gram.get("a") or {}).get("zirveden_pct") or 0) - (-12.17)) < 0.05,
                                                                    "Canlı gram: ons × kur × kalibrasyon (6.630), zirve eski tepeden (−%12,2)"),
        (_gram.get("b") in ("ŞÜPHELİ", "KALİBRASYON ŞÜPHELİ") and _gram.get("c") == "SERİ EKSİK" and _gram.get("not") is True,
                                                                    "Canlı gram: saçma değer ya da eksik seride kullanılmaz, sağlıkta not"),
        ((d.get("gram_altin_canli") or {}).get("durum") == "OK" and abs(((d.get("gram_altin_canli") or {}).get("kalibrasyon_orani") or 0) - 1) < 0.02
         and str(T.get("gram_altin_kaynak", "")).startswith("canlı")
         and ((T.get("firsat_radari") or {}).get("varliklar", {}).get("altin", {}).get("bekle") or {}).get("gram_kaynak") == T.get("gram_altin_kaynak"),
                                                                    "Canlı gram: tam çalışmada birincil kaynak; fırsat radarı kaynağı gösterir"),
        ((d_ons["tetikler"].get("gram_altin_zirveden_pct") or -99) - (d_ons["tetikler"].get("gram_altin_zirveden_pct_borsapy") or 0) > 1.5,
                                                                    "Canlı gram: ons bugün yükselince altın tetiği dünkü borsapy değerini değil bugünkünü kullanır"),
        (str(d_ons_bozuk["tetikler"].get("gram_altin_kaynak", "")).startswith("borsapy")
         and d_ons_bozuk["tetikler"].get("gram_altin_zirveden_pct") == d_ons_bozuk["tetikler"].get("gram_altin_zirveden_pct_borsapy")
         and "gram_altin_canli" not in d_ons_bozuk["saglik"].get("issue_tetikleyen", []),
                                                                    "Canlı gram: bozuk ons verisinde borsapy'ye döner, bildirim açmaz"),
        (d["kuresel"]["nasdaq"].get("son_bar_kismi_mi") is False
         and "seans_ici" in ((T.get("kuresel_akis") or {}).get("turkiye_vs_gelismekte") or {}),
                                                                    "ABD seansı: sabah çalışmasında ABD barı tamam; Türkiye-gelişmekte karşılaştırması seans bilgisini taşır"),
        (str((_geride.get("h") or {}).get("fon_TIE_geride", "")).startswith("NOT")
         and "fon_TIE_bayat" not in (_geride.get("h") or {})
         and str((_geride.get("h") or {}).get("fon_BGP_bayat", "")).startswith("UYARI")
         and "fon_YLB_geride" not in (_geride.get("h") or {}) and (_geride.get("tie") or {}).get("akranlardan_geride") == "2026-11-09",
                                                                    "Fon tarihi: diğer fonlardan 1 gün geride kalan fon NOT verir (bildirim yok); 2+ gün eski bayat UYARI sürer"),
        # --- 1 Ara: risk primi (CDS yerine), tahvil modeli düzeltmesi ---
        ((d.get("risk_primi") or {}).get("prim_bp") == 300.0 and (d.get("risk_primi") or {}).get("alarm") is False
         and (d.get("risk_primi") or {}).get("isin") == ["US900123CC33", "US900123BB22", "US900123DD44"]
         and (d.get("risk_primi") or {}).get("gozlem", 0) >= 20
         and T["firsat_radari"]["ortak"]["tl_stres"]["kosullar"].get("risk_primi_artisi") is False,
                                                                    "Risk primi: ~5 yıl dolar eurobond (en yakın 3 tahvil) − ABD 5 yıllık = 300 bp; geçmiş ilk çalışmada kuruluyor"),
        ((d_rpa.get("risk_primi") or {}).get("alarm") is True and 95 <= ((d_rpa.get("risk_primi") or {}).get("degisim_20g_bp") or 0) <= 105
         and d_rpa["tetikler"]["firsat_radari"]["ortak"]["tl_stres"]["kosullar"].get("risk_primi_artisi") is True
         and "risk_primi_artis" not in d_rpa["saglik"].get("issue_tetikleyen", []),
                                                                    "Risk primi: 20 iş gününde +100 bp artış TL stresi koşulu olur (bildirimi fırsat radarı verir)"),
        ((d_rph.get("risk_primi") or {}).get("durum") == "HATA"
         and str(d_rph["saglik"]["hatali_moduller"].get("risk_primi_kaynak", "")).startswith("NOT")
         and not any(k.startswith("risk_primi") for k in d_rph["saglik"].get("issue_tetikleyen", [])),
                                                                    "Risk primi: Ziraat'e erişilemezse not düşer, bildirim açmaz (açık issue diğer sorunları gizlemesin)"),
        (_rpb.get("say") == 1 and "erişilemedi" in (_rpb.get("m") or ["", ""])[0] and "beklemede" in (_rpb.get("m") or ["", ""])[1],
                                                                    "Risk primi: Ziraat hata verince sonraki çalışmalar 3 saat ağa çıkmaz (çalışma süresi uzamasın)"),
        (_tad == ["TLX"],                                           "Tahvil adayları: döviz/yabancı fonlar ve özel sektör payı %10'u aşanlar modele girmez (TDG/YFV vakası)"),
        # --- 9 Kas: Brent çapraz kontrolü (borsapy bir gün geride) ---
        ("brent_kaynak_celiskisi" not in d_brent_gunici["saglik"]["hatali_moduller"]
         and (d_brent_gunici["tetikler"].get("brent_capraz") or {}).get("yahoo_tarih") == (d_brent_gunici["tetikler"].get("brent_capraz") or {}).get("borsapy_tarih", "")[:10]
         and abs((d_brent_gunici["tetikler"].get("brent_capraz") or {}).get("fark_pct", 99)) < 3,
                                                                    "Brent: petrolün gün içi %5 düşüşü, borsapy dünkü kapanışta diye sahte çelişki bildirimi açmaz (aynı gün kıyası)"),
        ("brent_kaynak_celiskisi" not in d_brent_gec["saglik"]["hatali_moduller"]
         and ((d_brent_gec["tetikler"].get("brent_capraz") or {}).get("fark_pct") or 0) < -3
         and (d_brent_gec["tetikler"].get("brent_capraz") or {}).get("aralik_disi_pct") == 0.0,
                                                                    "Brent: borsapy değeri gün içi aralıktaysa kapanıştan %4 farklı olsa da çelişki sayılmaz (23 Kas vakası)"),
        (str(d_brent_celiski["saglik"]["hatali_moduller"].get("brent_kaynak_celiskisi", "")).startswith("NOT")
         and "brent_kaynak_celiskisi" not in d_brent_celiski["saglik"].get("issue_tetikleyen", []),
                                                                    "Brent: gerçek aralık dışı fark raporda NOT olarak görünür, bildirim açmaz (Brent karar kuralına girmiyor)"),
        # --- 30 Eki: küresel para akışı, USDT primi, piyasa takvimi, kalibrasyon ---
        (((d["tetikler"].get("kuresel_akis")) or {}).get("turkiye_vs_gelismekte", {}).get("durum") == "NORMAL"
         and ((d_tur["tetikler"].get("kuresel_akis")) or {}).get("turkiye_vs_gelismekte", {}).get("durum") == "TÜRKİYE'YE ÖZGÜ BASKI",
                                                                    "Küresel: Türkiye ETF'i gelişmekte olan ülkelerden ayrışınca 'Türkiye'ye özgü baskı' der"),
        (((d["tetikler"].get("kuresel_akis")) or {}).get("kuresel_kredi", {}).get("durum") == "NORMAL"
         and ((d_tur["tetikler"].get("kuresel_akis")) or {}).get("kuresel_kredi", {}).get("durum") == "STRES",
                                                                    "Küresel: yüksek riskli tahviller 1 ayda sert düşünce kredi stresi işaretlenir"),
        (isinstance(((d["tetikler"].get("kuresel_akis")) or {}).get("bitcoin", {}).get("son_cumadan_beri_pct"), (int, float)),
                                                                    "Küresel: Bitcoin'in son cumadan beri değişimi (hafta sonu risk iştahı) hesaplanır"),
        (isinstance(((d["tetikler"].get("bist_dolar")) or {}).get("son"), (int, float)) and ((d["tetikler"].get("bist_dolar")) or {}).get("52h_dip") is not None
         and ((d["tetikler"].get("bist_dolar")) or {}).get("durum"),
                                                                    "BIST dolar bazında: değer, 52 haftalık aralık ve konum hesaplanır"),
        (((d["tetikler"].get("usdt_prim")) or {}).get("kaynak") == "BtcTurk" and ((d["tetikler"].get("usdt_prim")) or {}).get("durum") == "NORMAL"
         and abs((((d["tetikler"].get("usdt_prim")) or {}).get("prim_pct") or 0) - 0.8) < 0.05,
                                                                    "USDT primi: BtcTurk fiyatı resmi kurla karşılaştırılır (normal prim)"),
        (((d_usdt_yedek["tetikler"].get("usdt_prim")) or {}).get("kaynak") == "Paribu"
         and not any(k.startswith("usdt_") for k in d_usdt_yedek["saglik"].get("issue_tetikleyen", [])),
                                                                    "USDT primi: BtcTurk erişilemezse Paribu yedeği çalışır, bildirim üretmez"),
        (((d_usdt_alarm["tetikler"].get("usdt_prim")) or {}).get("durum") == "ALARM" and "usdt_prim_alarm" in d_usdt_alarm["saglik"].get("issue_tetikleyen", []),
                                                                    "USDT primi: olağanın belirgin üstüne çıkınca (%4 vs %0,8) bildirim gelir"),
        (str(((d_usdt_yeni["tetikler"].get("usdt_prim")) or {}).get("durum", "")).startswith("YÜKSEK")
         and "usdt_prim_alarm" not in d_usdt_yeni["saglik"].get("issue_tetikleyen", []),
                                                                    "USDT primi: geçmiş birikmeden (olağan bilinmeden) yanlış alarm verilmez"),
        (_takvim.get("yarin", "").startswith("YARIM") and _takvim.get("tufe") == "2026-11-03" and _takvim.get("ppk") == "2026-12-10"
         and _takvim.get("onceki") == "2026-10-28" and _takvim.get("sonraki") == "2026-10-30" and _takvim.get("tatil29") is False
         and _takvim.get("yarim28") is True and _takvim.get("tufe_ocak") == "2027-01-04" and "13:30" in _takvim.get("not", ""),
                                                                    "Piyasa takvimi: tatil/yarım gün, iş günü sayımı, TÜFE ve PPK tarihleri doğru; yarın yarım günse uyarır"),
        (d_tatil_aksam.get("arsiv") == "saat değil",
                                                                    "Piyasa takvimi: resmi tatil akşamı günlük arşive (bayat veriyle) satır yazılmaz"),
        ("tatiller" in str(d_tatil_ayar["saglik"]["hatali_moduller"].get("ayarlar")),
                                                                    "Piyasa takvimi: hatalı yazılmış tatil kaydı reddedilir ve uyarılır"),
        (isinstance((((d["tetikler"].get("kalibrasyon")) or {}).get("bist_oynaklik") or {}).get("gerceklesen_60g"), (int, float)),
                                                                    "Kalibrasyon: BIST'in gerçekleşen oynaklığı simülasyon varsayımıyla karşılaştırılır"),
        ((lambda y: isinstance(y.get("duzeltme_yillik_puan"), (int, float)) and y.get("uygulandi") is True)
         (((d_kalib["tetikler"].get("kalibrasyon") or {}).get("tahvil_tasima") or {}).get("YOT") or {})
         and "kalibrasyon" in str((((d_kalib.get("tahvil_analiz") or {}).get("fonlar") or {}).get("YOT") or {}).get("senaryo", {}).get("varsayimlar", {}).get("tasima")),
                                                                    "Kalibrasyon: YOT'un gerçekleşen getirisinden taşıma farkı çıkarılır ve senaryoya uygulanır"),
        # --- 20 Eki özel sektör tahvili payı (hata #25) ---
        ((((d_osba_yuksek.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("YLB", {}).get("durum") == "YÜKSEK PAY"
         and "ozel_tahvil_YLB" in d_osba_yuksek["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil: para piyasası fonunda şirket tahvili payı %10'u geçince bildirim gelir"),
        ((((d_osba_artis.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {}).get("durum") == "HIZLI ARTIŞ"
         and "ozel_tahvil_ZBJ" in d_osba_artis["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil: pay eşiğin altında olsa da 30 günde ≥5 puan artarsa bildirim gelir"),
        ((((d_osba_eski.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {}).get("durum") == "OK"
         and "ozel_tahvil_ZBJ" not in d_osba_eski["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil: 30 günden eski kayıt artış hesabına girmez (yanlış alarm yok)"),
        ("ozel_tahvil_BGP_yakin" in d_osba_yakin["saglik"]["tum_moduller"]
         and "ozel_tahvil_BGP_yakin" not in d_osba_yakin["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil: eşiğe yaklaşınca bildirimsiz not düşer"),
        ("IJV" not in ((((d_osba_izleme.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar")) or {})
         and not any(k.startswith("ozel_tahvil_IJV") for k in d_osba_izleme["saglik"].get("issue_tetikleyen", [])),
                                                                    "Özel tahvil: elimizde olmayan ('izleme') fon alarm üretmez"),
        ((((d_osba_artis.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {}).get("gozlem_gun") == 1
         and (((d_osba_artis.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {}).get("30g_en_dusuk_pct") == 1.0,
                                                                    "Özel tahvil: günlük pay geçmişi tutulur ve gözlem sayısı raporlanır"),
        # --- 13 Ara "gördüm" işareti (BGP kararı A) ---
        (((((d_onay.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("durum") == "ONAYLANDI"
         and "ozel_tahvil_ZBJ" not in d_onay["saglik"].get("issue_tetikleyen", [])
         and str(d_onay["saglik"]["tum_moduller"].get("ozel_tahvil_ZBJ", "")).startswith("NOT:")
         and ((((d_onay.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("onay", {}).get("yeniden_uyari_pct") == 8.5,
                                                                    "Özel tahvil onayı: 'gördüm' işaretli fon, işaretli seviye + 2 puanın altında bildirim üretmez (not düşer)"),
        (((((d_onay_asim.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("durum") == "HIZLI ARTIŞ"
         and "ozel_tahvil_ZBJ" in d_onay_asim["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil onayı: pay işaretli seviyenin 2 puan üstüne çıkarsa yeniden bildirim gelir"),
        (((((d_onay_eski.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("durum") == "HIZLI ARTIŞ"
         and ((((d_onay_eski.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("onay", {}).get("gecerli") is False
         and "ozel_tahvil_ZBJ" in d_onay_eski["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil onayı: 35 günden eski işaret geçersiz, normal kural döner"),
        (((((d_onay_yuksek.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("YLB", {})).get("durum") == "YÜKSEK PAY"
         and "ozel_tahvil_YLB" in d_onay_yuksek["saglik"].get("issue_tetikleyen", []),
                                                                    "Özel tahvil onayı: %10 pay eşiği işaretle susturulamaz"),
        (str(d_onay_bozuk["saglik"]["tum_moduller"].get("ayarlar", "")).startswith("UYARI")
         and "ozel_tahvil_onay" in str(d_onay_bozuk["saglik"]["tum_moduller"].get("ayarlar", ""))
         and ((((d_onay_bozuk.get("tetikler") or {}).get("ozel_tahvil") or {}).get("fonlar") or {}).get("ZBJ", {})).get("durum") == "HIZLI ARTIŞ",
                                                                    "Özel tahvil onayı: bozuk işaret ayarı yok sayılır, uyarı verir, normal kural çalışır"),
        # --- 22 Ara kural sınavı ---
        (((d_sinav.get("kural_sinavi") or {}).get("varliklar") or {}).get("borsa", {}).get("hukum") == "KALDI"
         and d_sinav["kural_sinavi"]["varliklar"]["borsa"]["elde"] is True
         and d_sinav["kural_sinavi"]["varliklar"]["altin"]["hukum"] == "GEÇTİ"
         and _sinav_dosya.get("borsa", {}).get("hukum") == "KALDI"
         and str(d_sinav["saglik"]["tum_moduller"].get("kural_sinavi_borsa", "")).startswith("NOT:")
         and "sinav_borsa_KALDI" in (d_sinav.get("bildirim") or {}).get("teyit_bekleyen", [])
         and not (d_sinav.get("bildirim") or {}).get("yeni"),
                                                                    "Kural sınavı: radarda çalışır, eldeki varlık kalırsa not düşer, ilk çalışmada telefon çalmaz (teyit bekler)"),
        ("borsa_plani" in str(d_sinav["saglik"]["tum_moduller"].get("kural_sinavi_gecikti", "")),
                                                                    "Kural yaşı: uzun süredir sınanmamış kural raporda not olarak görünür"),
        (d.get("kural_sinavi") is None and str(d["saglik"]["tum_moduller"].get("kural_sinavi_veri", "")).startswith("NOT:"),
                                                                    "Kural sınavı: veri arşivi yoksa not düşer, radar çalışmaya devam eder"),
        # --- 15 Ara alım-satım bildirimi / sessiz arıza ---
        ([x["anahtar"] for x in (d_bildirim.get("bildirim") or {}).get("yeni", [])] == ["deneme"]
         and "altin_alt" in d_bildirim["bildirim"]["teyit_bekleyen"]
         and "altin_alt" in {x["anahtar"] for x in (d_bildirim2.get("bildirim") or {}).get("yeni", [])}
         and all(x.get("kimlik") for x in d_bildirim2["bildirim"]["yeni"])
         and (d_bildirim.get("bildirim") or {}).get("calisma") == "7" and "altin_alt" in _bd2 and "deneme" not in _bd2,
                                                                    "Bildirim: açık kapı ikinci çalışmada teyit edilince çalar, deneme hemen gider, çalışma kimliği yazılır (deneme durum dosyasına girmez)"),
        ("altin_alt" not in {x["anahtar"] for x in (d_bildirim3.get("bildirim") or {}).get("yeni", [])}
         and "altin_alt" in (d_bildirim3.get("bildirim") or {}).get("acik", []),
                                                                    "Bildirim: açık kalan kapı sonraki çalışmada yeniden bildirilmez"),
        ("ozel_tahvil_ZBJ" in (d_osba_artis.get("bildirim") or {}).get("acik", [])
         and "ozel_tahvil_ZBJ" not in d_osba_artis["saglik"].get("ariza_tetikleyen", [])
         and "borsa_plani_azalt1" in (d_plan.get("bildirim") or {}).get("acik", [])
         and "borsa_plani_azalt1" not in d_plan["saglik"].get("ariza_tetikleyen", [])
         and "evds_brut_doviz_rezerv" in d_evds_koru["saglik"].get("ariza_tetikleyen", []),
                                                                    "Bildirim: alım-satım olayları telefona, veri arızaları sessiz arıza kaydına ayrılır"),
        (d_evds_koru.get("agir_calisma") is True and d_evds_geri.get("agir_calisma") is False and d_evds_geri.get("evds_tekrar") == 1
         and "onceki_veri" not in ((d_evds_geri.get("evds_resmi") or {}).get("brut_doviz_rezerv") or {"onceki_veri": 1})
         and d_evds_sinir.get("evds_tekrar") == 5 and "(önbellek)" in str(d_evds_sinir.get("evds_resmi_zamani")),
                                                                    "EVDS: okunamayan seri bir sonraki saatte yeniden denenir ve düzelir; en çok 5 deneme"),
        (str(d_enf_yedek["saglik"]["tum_moduller"].get("enflasyon")).startswith("NOT: yedek kaynak")
         and "enflasyon" not in d_enf_yedek["saglik"]["ariza_tetikleyen"]
         and str((d_enf_yedek.get("tetikler") or {}).get("tufe_kaynak")).startswith("TÜİK")
         and str(d_enf_ikisi["saglik"]["tum_moduller"].get("enflasyon")).startswith("HATA")
         and "enflasyon" in d_enf_ikisi["saglik"]["ariza_tetikleyen"],
                                                                    "Enflasyon: yalnız yedek düşerse arıza sayılmaz; asıl kaynak da düşerse arıza olur"),
        # --- 14 Ara EVDS kopukluğu (yanlış "TL stresi YOK") ---
        (((d_evds_koru.get("evds_resmi") or {}).get("brut_doviz_rezerv") or {}).get("onceki_veri") is True
         and "hata" not in ((d_evds_koru.get("evds_resmi") or {}).get("brut_doviz_rezerv") or {})
         and d_evds_koru["tetikler"].get("brut_rezerv_4hafta_pct") is not None
         and d_evds_koru["tetikler"].get("brut_rezerv_4hafta_pct") == T.get("brut_rezerv_4hafta_pct")
         and d_evds_koru["tetikler"].get("mevduat_tl_1ay_brut") == T.get("mevduat_tl_1ay_brut"),
                                                                    "EVDS kopukluğu: alınamayan seri önceki iyi verinin üstüne yazılmaz (rezerv ve mevduat korunur)"),
        (str(d_evds_koru["saglik"]["tum_moduller"].get("evds_onceki_veri", "")).startswith("NOT:")
         and str(d_evds_koru["saglik"]["tum_moduller"].get("evds_brut_doviz_rezerv", "")).startswith("HATA")
         and "kısmen önceki veri" in str(d_evds_koru.get("evds_resmi_zamani")),
                                                                    "EVDS kopukluğu: arıza yine bildirilir, korunan seriler not ve zaman damgasında görünür"),
        (str(d_evds_koru["saglik"]["tum_moduller"].get("evds_devre_kesici", "")).startswith("NOT:")
         and sum("devre kesici" in str(v) for k, v in d_evds_koru["saglik"]["tum_moduller"].items() if k.startswith("evds_")) >= 5,
                                                                    "EVDS devre kesici: art arda 2 bağlantı hatasından sonra diğer EVDS çağrıları beklemeden atlanır (süre bütçesi korunur)"),
        ("evds_devre_kesici" not in d["saglik"]["tum_moduller"],   "EVDS devre kesici: EVDS erişilebilirken devreye girmez"),
        (_tls(d_tl_tasi).get("durum") == "VAR" and _tls(d_tl_tasi).get("tasinan") == ["rezerv_dususu"]
         and "rezerv_dususu" in _tls(d_tl_tasi).get("eksik_girdi", [])
         and _tl_tasi_dosya.get("durum") == "STRES"
         and str(d_tl_tasi["saglik"]["tum_moduller"].get("tl_stres_eksik_girdi", "")).startswith("NOT:"),
                                                                    "TL stresi: girdisi eksik koşul 'yok' sayılmaz, son bilinen 'var' değeri taşınır (stres sürer)"),
        (_tls(d_tl_eski).get("tasinan") == [] and _tl_eski_dosya.get("durum") == "BEKLE"
         and "kur_sicramasi" in (_tl_eski_dosya.get("son_kosullar") or {})
         and (_tl_eski_dosya.get("son_kosullar") or {}).get("rezerv_dususu", {}).get("tarih") == _gun20,
                                                                    "TL stresi: 14 günden eski değer taşınmaz; okunan koşullar durum dosyasına günlük yazılır"),
        # --- 19 Eki göreli zarar sınırı (YOT kural revizyonu) ---
        (((d_poz_goreli.get("pozisyon_takip") or {}).get("YOT") or {}).get("durum") == "GÖRELİ ZARAR SINIRI"
         and "pozisyon_YOT" in d_poz_goreli["saglik"].get("issue_tetikleyen", []),
                                                                    "Pozisyon: kıyas fonun 1 puan gerisine düşünce (mutlak sınır aşılmasa da) bildirim gelir"),
        (((d_poz_goreli_yakin.get("pozisyon_takip") or {}).get("YOT") or {}).get("durum") == "İZLEMEDE"
         and "pozisyon_YOT_goreli_yakin" in d_poz_goreli_yakin["saglik"]["tum_moduller"]
         and "pozisyon_YOT_goreli_yakin" not in d_poz_goreli_yakin["saglik"].get("issue_tetikleyen", []),
                                                                    "Pozisyon: göreli sınıra yaklaşınca bildirimsiz erken not düşer"),
        ("pozisyon_kurallari" in str(d_poz_goreli_bozuk["saglik"]["hatali_moduller"].get("ayarlar"))
         and ((d_poz.get("pozisyon_takip") or {}).get("YOT") or {}).get("goreli_sinira_mesafe_puan") is None,
                                                                    "Pozisyon: göreli sınır pozitif yazılırsa reddedilir; yazılmazsa eski davranış sürer"),
        # --- 7 Eki tahvil rolü ve pozisyon kuralları ---
        ((d_poz.get("pozisyon_takip") or {}).get("YOT", {}).get("durum") == "İZLEMEDE"
         and isinstance((d_poz.get("pozisyon_takip") or {}).get("YOT", {}).get("fark_puan"), (int, float)),
                                                                    "Pozisyon: YOT alıştan bu yana getiri ve kıyas fona fark izlenir"),
        ("YOT" in d_poz["tetikler"].get("reel_getiri_tahvil", {}) and "YOT" not in d_poz["tetikler"].get("reel_getiri", {}),
                                                                    "Tahvil rolü: para piyasası alarmlarına karışmaz, bilgi olarak izlenir"),
        ((d_poz_zarar.get("pozisyon_takip") or {}).get("YOT", {}).get("durum") == "ZARAR SINIRI"
         and "pozisyon_YOT" in d_poz_zarar["saglik"].get("issue_tetikleyen", []),
                                                                    "Pozisyon: zarar sınırı aşılınca bildirim gelir"),
        ((d_poz_bekl.get("pozisyon_takip") or {}).get("YOT", {}).get("durum") == "BEKLİYOR",
                                                                    "Pozisyon: alım henüz fiyatlanmadıysa 'bekliyor' der, hata vermez"),
        ("pozisyon_kurallari" in str(d_poz_gecersiz["saglik"]["hatali_moduller"].get("ayarlar")),
                                                                    "Pozisyon: eksik yazılmış kural reddedilir ve uyarılır"),
        # --- 6 Eki Fonoloji hız sınırı ---
        ((d_429.get("fonoloji_cagri") or {}).get("limit_429", 0) >= 3 and bool(d_429.get("fonlar", {}).get("YLB")),
                                                                    "Hız sınırı: 429'da bekleyip yeniden dener, veri eksiksiz gelir"),
        (not any(v.get("fonoloji_denendi") for v in _k429.values()), "Hız sınırı: engellenen fonlar 'Fonoloji vermiyor' diye işaretlenmez"),
        ("kunye_hiz_siniri" in d_429k["saglik"]["tum_moduller"],    "Hız sınırı: künye turu durdurulup sebebi raporlanır"),
        ("kunye_hiz_siniri" not in d_429k["saglik"].get("issue_tetikleyen", []), "Hız sınırı: kendi kendini onaran durum bildirim üretmez"),
        ("kamu_payi" in (kunye_sonra.get("OS0") or {}),             "Onarım: yanlışlıkla 'Fonoloji vermiyor' işaretlenen künye yeniden denenir"),
        # --- 6 Eki ayar dosyası (parametrik yapı) ---
        (str(d.get("ayarlar", {}).get("kaynak", "")).startswith("varsayılan"), "Ayarlar: dosya yoksa varsayılanlarla çalışır"),
        ("BGP" in T["reel_getiri"] and "DLY" not in T["reel_getiri"], "Ayarlar: BGP portföyde (cephane), DLY sadece izlemede"),
        (set(d_ayar_ozel["tetikler"].get("reel_getiri", {})) == {"YLB", "XYZ"}, "Ayarlar: fon listesi koddan değil dosyadan gelir"),
        (d_ayar_ozel["tetikler"].get("politika_faizi") == 35.0 and d_ayar_ozel["saglik"]["tum_moduller"].get("ayarlar") == "OK",
                                                                    "Ayarlar: politika faizi dosyadan güncellenir"),
        ("UYARI" in str(d_ayar_bozuk["saglik"]["hatali_moduller"].get("ayarlar")) and "BGP" in d_ayar_bozuk["tetikler"].get("reel_getiri", {}),
                                                                    "Ayarlar: bozuk dosyada çökmez, uyarır, varsayılana döner"),
        ("fonlar" in str(d_ayar_gecersiz["saglik"]["hatali_moduller"].get("ayarlar")) and "stopaj" in str(d_ayar_gecersiz["saglik"]["hatali_moduller"].get("ayarlar"))
         and "BGP" in d_ayar_gecersiz["tetikler"].get("reel_getiri", {}),
                                                                    "Ayarlar: geçersiz alanlar tek tek reddedilir, varsayılan kullanılır"),
        # --- 6 Eki sertleştirme ---
        ("yedek_borsapy_fon_YLB" in d_yedek["saglik"]["hatali_moduller"] and "fon_YLB" not in d_yedek["saglik"]["hatali_moduller"],
                                                                    "Yedek: birincil çalışınca TEFAS hatası 'yedek' olarak sınıflanır"),
        (not any(k.startswith("yedek_") for k in d_yedek["saglik"].get("issue_tetikleyen", [])),
                                                                    "Yedek: yedek kaynak hatası telefona bildirim (Issue) üretmez"),
        (bool(d_yedek.get("fonlar", {}).get("YLB")),                "Yedek: TEFAS çalışmasa da fon fiyatı Fonoloji'den gelir"),
        ("kamu_payi" in (kunye_sonra.get("PB1") or {}),             "Künye: TEFAS'tan gelmiş portföysüz künye Fonoloji'den yeniden denenir"),
        ("sektor_akis_para_piyasasi" in d_yedek["saglik"]["hatali_moduller"], "Sektör referansı hesaplanamazsa sebebiyle uyarı verir (hata yutulmaz)"),
        # --- 5 Eki tahvil paketi ---
        ({"KB0", "KB1", "KB2", "PB1"} <= {x["kod"] for x in ta.get("adaylar", [])}, "Tahvil: devlet tahvili ağırlıklı fonlar aday listesinde"),
        (not any(x["kod"].startswith("OS") for x in ta.get("adaylar", [])), "Tahvil: şirket borcu ağırlıklı fonlar aday değil"),
        (all((x.get("kamu_payi") or 0) >= 50 for x in ta.get("adaylar", [])), "Tahvil: her adayın portföyünün en az yarısı devlet kâğıdı"),
        (isinstance(ta.get("portfoyu_bilinmeyen_borclanma_fonu"), int), "Tahvil: portföyü bilinmeyen fon sayısı raporlanır"),
        (tufe_k == ["True", "False", "False", "False"],             "Enflasyon günü: sadece gerektiğinde (10:00 sonrası, ayın ilk günleri, veri eskiyse) tekrar çekilir"),
        # --- 3 Eki hypercare kod incelemesi ---
        ("gizli12345xyz" not in _gz and "***" in _gz,                "Güvenlik: hata mesajlarında gizli anahtar maskelenir"),
        (bool(d_cokme.get("fonlar")) and "ana_akis" in d_cokme["saglik"]["hatali_moduller"],
                                                                    "Dayanıklılık: çökmede önceki veriler korunur, sağlık SORUN VAR olur"),
        ("yahoo_nasdaq_bayat" in d["saglik"]["hatali_moduller"],    "Bayat veri: birkaç gün geride kalan Yahoo verisi uyarı verir"),
        ((T.get("brent_capraz") or {}).get("fark_pct") is not None and "brent_kaynak_celiskisi" not in d["saglik"]["hatali_moduller"],
                                                                    "Petrol: iki kaynak karşılaştırılır, yakınsa yanlış alarm yok"),
        ((d.get("fonoloji_cagri") or {}).get("cagri", 0) > 0,       "Kota: Fonoloji çağrı sayısı raporlanır"),
        ("kamu_payi" in (kunye_sonra.get("YLB") or {}),             "Künye: portföyü eksik künye süresini beklemeden yenilenir"),
        ("ZBJ" in fon and "ZBJ" in T.get("reel_getiri", {}),        "Portföydeki her fon takipte (30 Eyl: ZBJ eksik kalmıştı)"),
        ((pp.get("bizim") or {}).get("ZBJ", {}).get("gruptaki_sira_1y") is not None, "ZBJ rakip taramasında bizim fon olarak sıralanıyor"),
        # --- Rakip fon taraması (28 Eyl) ---
        ("TP2" in pp.get("elenen_tasfiye", []),                     "Rakip: tasfiye kurucusunun fonu elenir (Tera dersi)"),
        ("SUS" in pp.get("supheli_yuksek", []),                     "Rakip: grubundan şüpheli yüksek getirili fon işaretlenir"),
        ("SUS" not in adaylar("para_piyasasi", "YLB"),              "Rakip: şüpheli fon aday gösterilmez"),
        ("SRB" not in str(pp),                                      "Rakip: nitelikli (serbest) fon gruba girmez"),
        ("ZPX" in adaylar("para_piyasasi", "YLB"),                  "Rakip: 1a+3a+1y'de geçen gerçek aday bulunur"),
        ("KCK" not in T.get("rakip_gecis_adaylari", {}).get("YLB", []), "Rakip: küçük fon özet aday listesine girmez"),
        ("GBX" in adaylar("bist30_endeks", "TIE"),                  "Rakip: BIST 30'da TIE'den iyi takip eden fon bulunur"),
        ("AKU" in adaylar("bist30_endeks", "TIE"),                  "Rakip: AKU, TIE'ye karşı aday çıkar (28 Eyl gözlemi)"),
        ("IDH" not in str(rt.get("bist100_endeks", {})),            "Rakip: 'BIST 100 dışı' fon endeks grubuna girmez (hata #1)"),
        ("ZSP" not in str(pp),                                      "Rakip: TEFAS'ta kapalı 'sepet hesap' fonu gruba girmez (29 Eyl ZA2)"),
        ("Y1O" in pp.get("supheli_yuksek", []),                     "Rakip: yıllık getirisi grubundan aşırı yüksek fon şüpheli sayılır"),
        ("Y1O" not in adaylar("para_piyasasi", "YLB"),              "Rakip: yıllık aykırı fon aday gösterilmez"),
        # --- Rakip taraması v2: tam sıralama + künye + sınırsız aday (29 Eyl) ---
        (len(pp.get("siralama", [])) == pp.get("temiz_havuz") and pp.get("temiz_havuz", 0) > 0 and all(pp["siralama"][i]["1y"] >= pp["siralama"][i+1]["1y"]
            for i in range(len(pp["siralama"]) - 1) if pp["siralama"][i+1]["1y"] is not None),
                                                                    "Rakip v2: grubun tamamı 1 yıllık getiriye göre sıralı yazılır"),
        (len(adaylar("para_piyasasi", "YLB")) > 3,                  "Rakip v2: 3'ten fazla aday listelenebilir"),
        ("TKP" in pp.get("tefas_kapali", []),                       "Rakip v2: künyede TEFAS'ta kapalı görünen fon işaretlenir"),
        ({"ZPX", "BY1"} <= set(T.get("rakip_gecis_adaylari", {}).get("YLB", [])), "Rakip v2: büyük adaylar özet listede"),
        (not {"KCK", "TKP"} & set(T.get("rakip_gecis_adaylari", {}).get("YLB", [])), "Rakip v2: küçük ve kapalı fon büyük adaylara girmez"),
        ("TGM" in adaylar("para_piyasasi", "YLB") and all("TGM" not in x for x in T.get("rakip_gecis_adaylari", {"": ["TGM"]}).values()),
                                                                    "Rakip v2: \"TEFAS'ta İşlem Görmüyor\" yazan fon listede görünür ama büyük adaylara (öneriye) girmez (22 Ara KHP)"),
        ("YLB" in fon and "YLB" in T.get("reel_getiri", {}) and bool(pp["bizim"]["YLB"].get("buyuk_adaylar")),
                                                                    "Elimizdeki fon TEFAS'ta işlem görmese de (YLB) takibi ve karşılaştırması sürer"),
        (all(r.get("buyukluk") for r in pp.get("siralama", []) if r.get("bizim")), "Rakip v2: bizim fonların künyesi dolu"),
        # --- Fon evreni (29 Eyl): bütün fonlar tek tabloda + kategori özetleri ---
        # --- Geçiş karar çerçevesi (30 Eyl): kalıcılık + başabaş + risk ---
        (T.get("rakip_olgun_adaylar") == {},                        "Karar: ilk gün görülen aday 'olgun' sayılmaz (kalıcılık şartı)"),
        ("ZPX" in olgun_ylb,                                        "Karar: 4+ hafta, 20+ iş günü aday kalan fon olgunlaşır"),
        ("BY1" not in olgun_ylb,                                    "Karar: yeni çıkan aday, eskisi olgunlaşsa da beklemede kalır"),
        (all(isinstance(a.get("basabas_gun"), (int, float)) for a in pp["bizim"]["YLB"]["buyuk_adaylar"]),
                                                                    "Karar: para piyasası adayları için başabaş süresi hesaplanır"),
        (all(a.get("piyasa_disi_gun", 0) >= 2 for a in (rt.get("bist30_endeks") or {}).get("bizim", {}).get("TIE", {}).get("gecis_adaylari", [])),
                                                                    "Karar: hisse fonu geçişinde piyasa dışı gün (T+2) raporlanır"),
        # --- Varlık sınıfı panosu (1 Eki): paranın gidebileceği her yer ---
        ({"Para piyasası", "Kamu borçlanma (devlet tahvili)", "Özel sektör borçlanma", "Borçlanma (karma)",
          "Kısa vadeli borçlanma", "Enflasyona endeksli", "Eurobond / döviz",
          "Altın / kıymetli maden", "Kira sertifikası / katılım", "BIST endeks hisse"} <= set(vs.get("siniflar", {})),
                                                                    "Pano: bütün varlık sınıfları ayrı ayrı ölçülür"),
        ({"Gram altın (fiziki)", "Dolar (USD/TRY)", "TL mevduat (1 ay, brüt)"} <= set(vs.get("fon_disi", {})),
                                                                    "Pano: mevduat, dolar ve gram altın da karşılaştırılır"),
        ("Kısa vadeli borçlanma" in T.get("varlik_sinifi_ppf_ustu", {}), "Pano: para piyasasını 1a ve 3a'da geçen sınıf yakalanır"),
        ("Borçlanma (karma)" not in T.get("varlik_sinifi_ppf_ustu", {}), "Pano: geride kalan sınıf yanlış uyarı üretmez"),
        # --- 2 Eki paketi: erişim, gerçek portföyle sınıflama, sınıf akışı, tahvil zamanlaması ---
        ("OZF" not in str(pp.get("siralama")),                      "Paket: 'ÖZEL FON' rakip havuzuna girmez (erişilemez)"),
        (ev_bayrak.get("OZF", {}).get("ozel_fon") == "True",        "Paket: 'ÖZEL FON' evren tablosunda işaretli"),
        (ev_bayrak.get("KNJ", {}).get("sinif") == "Hisse (aktif)",  "Paket: adı 'katılım' olan ama %90 hisse tutan fon hisse sayılır (KNJ)"),
        (ev_bayrak.get("PB1", {}).get("sinif") == "Kamu borçlanma (devlet tahvili)", "Paket: adı sade, portföyü devlet tahvili olan fon kamu sayılır"),
        (ev_bayrak.get("OS0", {}).get("sinif") == "Özel sektör borçlanma", "Paket: özel sektör borçlanma ayrı sınıf"),
        (ev_bayrak.get("KB0", {}).get("kamu_payi") not in ("", None), "Paket: fon portföy dağılımı evren tablosunda"),
        (akis_kamu is not None and abs(akis_kamu - (-25.0)) < 0.5, "Paket: sınıf bazında 30 günlük para akışı hesaplanır"),
        (abs((T.get("tahvil_zamanlama") or {}).get("iki_yil_eksi_politika", 0) - 2.7) < 0.01, "Paket: 2Y verim − politika faizi (piyasanın indirim fiyatlaması)"),
        (abs((T.get("tahvil_zamanlama") or {}).get("egri_egimi_10y_2y", 0) - (-4.6)) < 0.01, "Paket: verim eğrisi eğimi"),
        ((T.get("tahvil_zamanlama") or {}).get("beklenen_indirim_puan") == 7.0, "Paket: anket faiz beklentisinden beklenen indirim"),
        (T.get("varlik_sinifi_olgun") == [],                         "Pano: ilk gün görülen üstünlük 'olgun' sayılmaz (kalıcılık)"),
        ("Kısa vadeli borçlanma" in sinif_olgun,                    "Pano: 2 hafta kesintisiz üstün kalan sınıf olgunlaşır"),
        ("Enflasyona endeksli" not in sinif_olgun,                  "Pano: bugün üstün olmayan sınıf, geçmişi olsa da olgun sayılmaz"),
        ("IDH" not in str((vs.get("siniflar") or {}).get("BIST endeks hisse", {})), "Pano: 'BIST 100 dışı' fon endeks sınıfına girmez"),
        (ev_satir == rt.get("evren"),                               "Evren: bütün fonlar tabloya yazılır (satır sayısı = evren)"),
        (os.path.exists(os.path.join(EVREN["klasor"], "output", "fon_kunye.json")), "Evren: künye önbelleği dosyası oluşur"),
        ((rt.get("kunye_durumu") or {}).get("kapsam", 0) > 0,       "Evren: künye kapsamı raporlanır"),
        ({"Para Piyasası Fonu", "Borçlanma Araçları Fonu"} <= set((rt.get("evren_ozeti") or {}).get("kategoriler", {})),
                                                                    "Evren: her kategori için özet çıkar"),
        (ev_bayrak.get("TP2", {}).get("tasfiye_kurucu") == "True",  "Evren: tasfiye kurucusu tabloda işaretli"),
        (ev_bayrak.get("YLB", {}).get("tasfiye_kurucu") == "False", "Evren: temiz fon YANLIŞLIKLA işaretlenmez (29 Eyl hata)"),
        ((rt.get("evren_ozeti") or {}).get("temiz_fon", 0) > 0,     "Evren: temiz fon sayısı sıfır değil"),
        (ev_bayrak.get("SRB", {}).get("nitelikli_serbest") == "True", "Evren: nitelikli yatırımcı fonu tabloda işaretli"),
        (ev_bayrak.get("KCK", {}).get("kucuk") == "True",           "Evren: küçük fon tabloda işaretli"),
        # --- Fon veri tutarlılığı (28 Eyl) ---
        ("fon_TIE_bayat" in d["saglik"]["hatali_moduller"],         "Tutarlılık: bayat fon fiyatı uyarı verir"),
        ("fon_AKU_takip_sapmasi" in d["saglik"]["hatali_moduller"], "Tutarlılık: endeks fonu endeksten koparsa uyarı verir"),
        ("fon_IJV_bayat" not in d["saglik"]["hatali_moduller"],     "Tutarlılık: güncel fiyat yanlış alarm üretmez"),
        # --- Tarih hizalama (28 Eyl yanlış alarmı) ---
        (hz[0] is not None and abs(hz[0] - 0.16) < 0.01,            "Hizalama: 28 Eyl tarihli fon fiyatı 25 Eyl endeks getirisiyle (%0,16) karşılaştırılır"),
        (hz[1] is not None and abs(hz[1] - (-2.05)) < 0.02,         "Hizalama: 29 Eyl tarihli fon fiyatı 28 Eyl düşüşüyle (%-2,05) karşılaştırılır"),
        # --- Fonoloji birincil kaynak + çapraz kontrol (28 Eyl) ---
        (d.get("fonlar_kaynak", {}).get("YLB") == "fonoloji",       "Fonoloji: anahtar varsa fonlar için birincil kaynak"),
        ("fon_IJV_kaynak_celiskisi" in d["saglik"]["hatali_moduller"], "Fonoloji: iki kaynak farklıysa çapraz uyarı düşer"),
        ("fon_YLB_kaynak_celiskisi" not in d["saglik"]["hatali_moduller"], "Fonoloji: kaynaklar uyumluysa uyarı yok"),
        # --- Göreli kitlesel çıkış (1 Eki): sektör geneli değil, fona özgü çıkış alarm verir ---
        (not T.get("fon_kitlesel_cikis_alarm", {}).get("YLB"),     "Göreli akış: sektörle aynı oranda küçülen fon alarm vermez"),
        ("fona özgü" in str(T.get("fon_kitlesel_cikis_alarm", {}).get("BGP", {}).get("tur", "")),
                                                                    "Göreli akış: sektörden belirgin fazla para kaybeden fon alarm verir"),
        ((T.get("fon_akis_sektor") or {}).get("para_piyasasi", {}).get("referans_fon_sayisi", 0) > 0,
                                                                    "Göreli akış: sektör referansı en büyük rakiplerden hesaplanır"),
        (d["fonlar"]["YLB"].get("bilgi", {}).get("sell_valor") == 0, "Fonoloji: valör künyeden okunur"),
        # --- 6 Ara: veri kaynakları kademe 1–2 ---
        (_vk.get("sayi") == [38.0, 36.0, -29066.0, -1234.5, None, 0.0, 136657.0, None], "Kaynak: Türkçe sayı biçimleri doğru okunur"),
        (_vk.get("tablo") == [4, "2026-10-23", 36.0, "2010-05-20"], "TCMB faiz tablosu: en yeni tarihli satır seçilir (borsapy'nin %7 hatası)"),
        ((_vk.get("degisim") or [0] * 6)[:4] == [36.0, "2026-10-23", "2026-12-10", "OTOMATİK (TCMB)"] and _vk["degisim"][4] == ["NOT"],
                                                                    "Politika faizi: TCMB'deki yeni karar elle değerin yerine geçer, sonraki PPK takvimden"),
        ((_vk.get("bekle") or [0] * 6)[4] == ["NOT"] and "henüz" in _vk["bekle"][5],
                                                                    "Politika faizi: PPK'dan sonraki ilk iş günü tablo beklenir (uyarı yok)"),
        ((_vk.get("sabit") or [0] * 6)[2] == "2027-01-21" and "sabit tutma" in _vk["sabit"][3] and _vk["sabit"][4] == ["NOT"],
                                                                    "Politika faizi: 2 iş günü sonra yeni satır yoksa sabit tutma kabul edilir, sonraki PPK ilerler"),
        ((_vk.get("sessiz") or [0] * 6)[4] == [],                  "Politika faizi: sabit tutma notu 5 iş günü sonra susar"),
        ((_vk.get("yok") or [0] * 6)[4] == ["UYARI"],              "Politika faizi: TCMB okunamazsa PPK sonrası eski uyarı sürer"),
        ((_vk.get("elle_yeni") or [0] * 6)[:2] == [35.0, "2026-12-10"] and _vk["elle_yeni"][4] == [],
                                                                    "Politika faizi: elle girilen değer daha yeniyse o kullanılır"),
        ((_vk.get("yarin") or [0] * 6)[0] == 34.5 and "itibaren" in _vk["yarin"][5],
                                                                    "Politika faizi: PPK günü yeni oran hemen kullanılır (yarından geçerli notu)"),
        ((_vk.get("rt") or {}).get("swap_acik_mn_usd") == 29066.0 and _vk["rt"].get("dogrulandi") is True
         and _vk["rt"].get("rezerv_toplam_mn_usd") == 136657.0,    "Rezerv tablosu: swap toplamı vade dilimleriyle doğrulanarak okunur"),
        ((_vk.get("rt_bozuk") or {}).get("dogrulandi") is False and _vk.get("rt_yok") == {} and _vk.get("gosterge_dogrulanmamis") is False,
                                                                    "Rezerv tablosu: toplamı tutmayan okuma işaretlenir ve göstergeye girmez; satır yoksa boş"),
        (_vk.get("rt_gercek") == {"referans_tarihi": "2026-11-27", "rezerv_toplam_mn_usd": 136657.0, "altin_mn_usd": 11789.0,
                                  "swap_acik_mn_usd": 29066.0, "vade_mn_usd": {"1_aya_kadar": 12753.0, "1_3_ay": 0.0, "3_12_ay": 16313.0},
                                  "dogrulandi": True},
                                                                    "Rezerv tablosu (GERÇEK 27.11 metni): swap 29.066, rezerv 136.657 — 7 Ara'daki 42.727 hatası yok"),
        (_vk.get("gosterge") == [-2.2, -3.2, 26.9, True, ["2026-10-30", "2026-11-27"], True],
                                                                    "Swap hariç net rezerv: net − swap, 4 haftalık değişim, DTH işareti; tetik değil"),
        (_vk.get("gosterge_bos") == ["not"],                       "Swap hariç net rezerv: veri yoksa çökmeden boş gösterge"),
        (_vk.get("gosterge_gizli") == [True, False, {}],           "Swap hariç net rezerv: kapalıyken gösterilmez, eski (sürümsüz) yanlış kayıt silinir"),
        ((_vk.get("rt") or {}).get("referans_tarihi") == "2026-11-27", "Rezerv tablosu: tablonun kendi tarihi (referans) okunur"),
        ((_vk.get("kur") or [0] * 5)[:4] == [2.04, -3.6, 1.0, "Yahoo"] and _vk["kur"][4] == ["kur_capraz", "kur_capraz_20g"],
                                                                    "Kur çapraz: seviye ve 20 günlük fark NOT düşer, TL stresi Yahoo'yu kullanır"),
        ((_vk.get("kur_yedek") or [0] * 3)[:2] == [4.6, "doviz.com (yedek)"] and _vk["kur_yedek"][2] == ["kur_yedek"],
                                                                    "Kur çapraz: Yahoo yoksa TL stresi kur ayağı doviz.com'dan"),
        (_vk.get("kur_uyumlu") == [],                              "Kur çapraz: kaynaklar uyumluysa not yok"),
        (_vk.get("evds_birlestir") == [1.0, True, "alınamadı", 2.0, True, ["a"], [], "2026-12-04"],
                                                                    "EVDS birleştirme: alınamayan seri önceki iyi veriyle dolar, yeni veri ve iki kez kopukluk doğru işlenir"),
        (_vk.get("hafta_ici") == [13.42, 25.13, 133.42],             "Kaynak karnesi: 'bir gündür başarı yok' süresi hafta sonunu saymaz"),
        (_vk.get("baglanti") == [True, True, True, False, False],   "EVDS devre kesici: yalnız bağlantı/zaman aşımı hataları sayılır, veri hataları sayılmaz"),
        (_vk.get("sinav") == ["KALDI", "GEÇTİ", "KALDI", "KALDI", True],
                                                                    "Kural sınavı: para piyasasını geçemeyen KALDI, belirgin geçen GEÇTİ (stopaj hesaba katılır)"),
        (_vk.get("sinav_faiz_uzak") == "VERİ AZ",                   "Kural sınavı: bugünkü faiz düzeyine benzeyen dönem yoksa hüküm verilmez"),
        (_vk.get("sinav_bant") == ["SINIRDA", "GEÇTİ"],             "Kural sınavı: sonuç bant seçimine bağlıysa SINIRDA"),
        (_vk.get("sinav_durum") == [None, "GEÇTİ", "GEÇTİ", "KALDI", "2026-12-15", False],
                                                                    "Kural sınavı: hüküm 5 gün sürerse kesinleşir, ilk kayıt sessiz, geri dönerse aday silinir"),
        (_vk.get("sinav_kapi") == ["sinav_borsa_KALDI", "sinav_dolar_GECTI", "sinav_eski_KALDI"],
                                                                    "Kural sınavı bildirimi: elde olan kalırsa, elde olmayan geçerse; değişiklik günü kaçırılsa da kapı açık kalır"),
        (_vk.get("kural_yasi") == ["b (51 gün)", "c (2 gün, faiz 2.5 puan değişti)"],
                                                                    "Kural yaşı: 35 günden eski ya da faiz 2+ puan değişmiş kural yeniden sınanmalı"),
        (_vk.get("aofm_yedek") == [False, 39.0, True, False, False],
                                                                    "AOFM alınamazsa önceki değer (≤7 gün) kullanılır; daha eskisi kullanılmaz"),
        (_vk.get("as_mi") == [True, True, True, True, False, False],
                                                                    "Bildirim: alım-satım olayları arızadan ayrılır (pozisyon hesap hatası arıza kalır)"),
        (_vk.get("kapilar") == ["altin_alt", "borsa_plani_azalt1", "firsat_doviz_gecis", "hatirlatma_dun",
                                "ozel_tahvil_BGP", "rotasyon_YLB_PRD", "yurtdisi_nasdaq"],
                                                                    "Bildirim kapıları: plan/özel tahvil UYARI, döviz geçişi, gram eşiği, Nasdaq −%20, 4 hafta ≥1 mlr aday, tarihli hatırlatma; 'değerlendir' ve altın basamağı gitmez"),
        (_vk.get("kapilar2") == ["firsat_doviz_gecis", "rotasyon_YLB_PRD"],
                                                                    "Bildirim kapıları: eşik dışı Nasdaq/gram, geçmiş hatırlatma ve faiz vekilli yurt dışı AL/ARTIR gitmez"),
        (_vk.get("bildirim_sec") == [["a", "b"], [], [], [], ["b"], "2026-12-15 10:17", "2026-12-16"],
                                                                    "Bildirim: her kapı bir kez; kapanıp 3 gün sonra açılırsa yeniden, daha erken açılırsa sessiz"),
        (d_tcmb_yeni["tcmb"]["politika_faizi"]["oran"] == 34.5 and d_tcmb_yeni["tetikler"].get("politika_faizi") == 34.5
         and d_tcmb_yeni["ayarlar"]["politika_faizi"]["oran"] == 37.0
         and "politika_faizi_guncelle" not in d_tcmb_yeni["saglik"]["tum_moduller"],
                                                                    "Uçtan uca: TCMB'deki yeni faiz bütün hesaplara geçer, elle değer raporda ayrı görünür"),
        (str(d_tcmb_bozuk["saglik"]["tum_moduller"].get("politika_tcmb", "")).startswith("NOT")
         and "politika_tcmb" not in d_tcmb_bozuk["saglik"]["issue_tetikleyen"]
         and "politika_faizi_guncelle" in d_tcmb_bozuk["saglik"]["issue_tetikleyen"],
                                                                    "Uçtan uca: TCMB sayfası bozuksa bildirim açılmaz; PPK geçtiyse eski uyarı sürer"),
        ((((d["tetikler"].get("tl_stres_gosterge") or {}).get("dth") or {}).get("4hafta_degisim_mlr_usd") == 6.0)
         and "gostergeler" in (((d["tetikler"].get("firsat_radari") or {}).get("ortak") or {}).get("tl_stres") or {}),
                                                                    "Uçtan uca: DTH göstergesi hesaplanır ve TL stresi bölümünde görünür"),
        (not any(k.startswith(("evds_dth", "evds_usd", "rezerv_rt", "politika_tcmb", "fx_usd_gecmis", "yahoo_bist_capraz",
                               "kur_capraz", "bist_capraz", "swap_haric")) for k in d["saglik"]["issue_tetikleyen"]),
                                                                    "Uçtan uca: yeni kaynakların hiçbiri bildirim (Issue) açmaz"),
        (d_rt is None or (((d_rt.get("rezerv_rt") or {}).get("swap_acik_mn_usd") == 29066.0)
                          and (d_rt.get("rezerv_rt") or {}).get("tablo_tarihi") == "2026-11-27"
                          and (((d_rt["tetikler"].get("tl_stres_gosterge") or {}).get("swap_haric_net_rezerv") or {}).get("swap_haric_mlr_usd") == -1.0)
                          and _rt_tani_metin and _rt_gecmis_var),
                                                                    "Uçtan uca: rezerv PDF'i okunur, swap hariç net rezerv hesaplanır, geçmişe ve tanıya yazılır"),
        (all(c in _ars_bas for c in ("dth_mlr_usd", "swap_haric_net_mlr_usd", "kur_capraz_fark_pct", "politika_kaynak")),
                                                                    "Arşiv: yeni göstergeler günlük arşive yazılır"),
        # --- 25 Ara: dünya turu ---
        (set(d_dn["normal"]["dunya_turu"]["olcumler"]) == {"yen", "avro", "bakir", "dogalgaz"}
         and all(v.get("son") and v["son_okuma"] == _AN[:10] and v["olagan_disi"] is False for v in d_dn["normal"]["dunya_turu"]["olcumler"].values()),
                                                                    "Dünya turu: dört sessiz ölçüm okunur, sıradan günde 'olağan dışı' denmez"),
        (all(v["olagan_disi"] is True and v["hafta_pct"] < -35 for v in d_dn["sicrama"]["dunya_turu"]["olcumler"].values()),
                                                                    "Dünya turu: %40'lık hareket 'olağan dışı' işaretlenir"),
        (_dn_ayni["sicrama"],                                       "Dünya turu SESSİZ: dördü birden %40 düşse bile alarm, sinyal ve kurallar harfi harfine aynı kalır"),
        (_dn_ayni["hata"] and _dn_ayni["bayat"]
         and all(d_dn[ad]["dunya_turu"]["olcumler"]["yen"] == {**d_dn[ad]["dunya_turu"]["olcumler"]["yen"], "hata": "okunamadı"}
                 and "son" not in d_dn[ad]["dunya_turu"]["olcumler"]["yen"] for ad in ("hata", "bayat"))
         and str(d_dn["hata"]["saglik"]["tum_moduller"].get("dunya_yen", "")).startswith("NOT")
         and any(f"son veri {g} gün önce" in d_dn["bayat"]["saglik"]["tum_moduller"].get("dunya_yen", "") for g in (10, 11, 12)),   # 10 gün öncesi hafta sonuna düşerse son veri cumadandır
                                                                    "Dünya turu: ölçüm okunamazsa ya da 10 gün eskiyse eski fiyat gösterilmez, radarın geri kalanı etkilenmez"),
        (d_dn_hafif["dunya_turu"]["olcumler"] == d_dn["normal"]["dunya_turu"]["olcumler"]
         and not any(k.startswith("dunya_") for k in d_dn_hafif["saglik"]["hatali_moduller"]),
                                                                    "Dünya turu: saatlik çalışmada yeniden okunmaz, sabahki değer kendi tarihiyle taşınır"),
        (isinstance(d_dn["normal"]["dunya_turu"]["yaklasan"], list) and "dunya_takvim_ret" not in d_dn["normal"]["saglik"]["tum_moduller"],
                                                                    "Dünya turu: gerçek ayar dosyasındaki bütün olaylar kaynak ve etki denetiminden geçer"),
        # --- 31 Ara: hız sınırı bekleme payı ---
        (hiz_siniri_yuku()[0] == 250,                              "Hız sınırı: günlük yük (dakikada 40 izinle 250 çağrı) eksiksiz tamamlanır, sona kalan modül düşmez"),
    ]
    gecen = 0
    for i, (kosul, aciklama) in enumerate(testler, 1):
        durum = "✓ GEÇTİ" if kosul else "✗ KALDI"
        gecen += bool(kosul)
        print(f"{durum} | {i:>2} — {aciklama}")
    print(f"\n{gecen}/{len(testler)} test geçti")
    sys.exit(0 if gecen == len(testler) else 1)

if __name__ == "__main__":
    main()
