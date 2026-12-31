"""22 Ara: SENARYO TESTİ — kullanıcının isteği: "tüm edge case ve standart durumları kapsasın".
Her satır bir olay: gerçek koda verilir, telefonun çalıp çalmayacağı beklentiyle karşılaştırılır.
Çalıştırma: python tests/test_senaryo.py   (ağ gerekmez, ~20 sn)"""
import copy, json, os, random, shutil, subprocess, sys, tempfile
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.update(RADAR_TEST_NOW="2026-12-22 10:17", RADAR_TEST_HIZLI="1", EVDS_API_KEY="", FONOLOJI_KEY="")
CALISMA = tempfile.mkdtemp(); os.makedirs(os.path.join(CALISMA, "output"))
json.dump({"fonlar": {"YLB": "cephane", "ZBJ": "cephane", "BGP": "cephane", "AKU": "izleme"}}, open(os.path.join(CALISMA, "ayarlar.json"), "w"))
os.chdir(CALISMA); sys.path[:0] = [os.path.join(KOK, "tests", "mock"), KOK]
import bist_radar as br
from datetime import datetime, timedelta

SONUC = []
def kontrol(ok, ad):
    SONUC.append(bool(ok)); print(("  ✓ " if ok else "  ✗ HATA: ") + ad)

KAPI = {"gram_altin_alt": 5650, "nasdaq_zirveden_alt": -20.0}
def saat(t):
    br.NOW = datetime.strptime(t, "%Y-%m-%d %H:%M").replace(tzinfo=br.NOW.tzinfo)

def arsiv(n=70, gram=5960.0, usd=51.3, aofm=39.0, politika=36.0, son="2026-12-22"):
    d, out = datetime.strptime(son, "%Y-%m-%d").date(), []
    for _ in range(n):
        d = br.onceki_is_gunu(d)
        out.append({"tarih": f"{d:%Y-%m-%d}", "gram_altin_canli": str(gram), "gram_altin": str(gram), "usd": str(usd), "aofm": str(aofm), "politika_faizi": str(politika)})
    return out[::-1]

def temel():
    fon = lambda g30: {"fiyat": 2.0, "fiyat_tarihi": "2026-12-22", "gunluk_getiri_pct": 0.1, "getiri_30g_pct": g30, "getiri_90g_pct": 9.0,
                       "bilgi": {"trading_status": "AKTİF"}}
    return {"fonlar": {"YLB": fon(3.05), "ZBJ": fon(3.08), "BGP": fon(3.16), "AKU": fon(-6.0)},
            "fon_capraz": {c: {"fark_pct": 0.0} for c in ("YLB", "ZBJ", "BGP")},
            "gram_altin_canli": {"canli": 5945.0, "fark_pct": -0.6}, "kuresel": {"usdtry_yahoo": {"son_fiyat": 51.45}},
            "doviz_altin": {"USD": {"last": 51.44}}, "tcmb": {"aofm": {"oran": 39.0}},
            "politika_faizi_oto": {"secilen": {"oran": 36.0, "kaynak": "OTOMATİK (TCMB)"}},
            "rakip_tarama": {"para_piyasasi": {"medyan_1m": 2.84, "siralama": [{"kod": "YLB", "1a": 2.76}, {"kod": "ZBJ", "1a": 2.78}, {"kod": "BGP", "1a": 2.87}]}},
            "kural_sinavi": {"varliklar": {"altin": {"ad": "Gram altın", "elde": True, "kesin_hukum": "SINIRDA"}, "borsa": {"ad": "Borsa", "elde": False, "kesin_hukum": "KALDI"}}},
            "tetikler": {"nasdaq_zirveden_pct": -9.4, "gram_altin": 5945.0, "brut_rezerv_4hafta_pct": -7.7, "firsat_radari": {"varliklar": {}},
                         "reel_getiri": {"YLB": {"durum": "OK"}}, "ozel_tahvil": {"fonlar": {c: {"durum": "OK"} for c in ("YLB", "ZBJ", "BGP")}}}}

def yaz(R, *yol, deger):
    d = R
    for k in yol[:-1]:
        d = d[k]
    if deger is SIL:
        d.pop(yol[-1], None)
    else:
        d[yol[-1]] = deger
SIL = object()

def acik(degis=(), saglik=None, kapi=None, koruma=None, ars=None, gram90=5700.0, an="2026-12-22 10:17"):
    saat(an); R = temel()
    for *yol, v in degis:
        yaz(R, *yol, deger=v)
    eski, br.gecmis_gram = br.gecmis_gram, (lambda g, rows: gram90)
    try:
        return br.bildirim_kapilari(R, saglik or {}, {**KAPI, **(kapi or {})}, koruma, arsiv(son=an[:10]) if ars is None else ars)
    finally:
        br.gecmis_gram = eski

def olay(ad, beklenen, **k):
    a = set(acik(**k)); kontrol(a == set(beklenen), f"{ad} → {'çalar: ' + ', '.join(sorted(beklenen)) if beklenen else 'sessiz'}" + ("" if a == set(beklenen) else f"  [çıkan: {sorted(a)}]"))

print("1) Olağan ve küçük hareketler: telefon çalmamalı")
olay("Sıradan gün", [])
olay("Altın 1 günde %4 düştü", [], degis=[("gram_altin_canli", "canli", 5722.0)])
olay("Altın 5 günde %7 düştü, sonra durdu", [], ars=arsiv(66, gram=6390.0) + arsiv(4, gram=5960.0))
olay("Altın %15 yükseldi", [], degis=[("gram_altin_canli", "canli", 6850.0)])
olay("Dolar 1 günde %1,5 arttı", [], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", 52.07)])
olay("Dolar %5 düştü", [], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", 48.7)])
olay("Para piyasası fonu o gün yalnız %0,01 kazandı", [], degis=[("fonlar", "YLB", "gunluk_getiri_pct", 0.01)])
olay("Fon benzerlerinin 0,1 puan gerisinde", [], degis=[("fonlar", "ZBJ", "getiri_30g_pct", 2.97)])
olay("Altın 3 ayda fonun 14 puan gerisinde", [], gram90=6350.0)
olay("Elde olmayan borsa fonu çöktü", [], degis=[("fonlar", "AKU", "gunluk_getiri_pct", -9.0), ("fonlar", "AKU", "getiri_90g_pct", -40.0)])
olay("Nasdaq zirveden %19,9 aşağıda", [], degis=[("tetikler", "nasdaq_zirveden_pct", -19.9)])

print("2) Gerçek olaylar: telefon çalmalı")
olay("Altın 1 günde %5,5 düştü", ["altin_ani_k1", "altin_alt"], degis=[("gram_altin_canli", "canli", 5632.0)])
olay("Altın 1 günde %11 düştü (30 Oca 2026 gibi)", ["altin_ani_k1", "altin_ani_k2", "altin_alt", "altin_alt_k2"], degis=[("gram_altin_canli", "canli", 5304.0)])
olay("Altın 5 günde %8,5 eridi, hiçbir gün büyük düşüş yok", ["altin_ani_k1"], ars=arsiv(66, gram=6500.0) + arsiv(4, gram=5960.0))
olay("Altın 3 ayda fonun 15+ puan gerisinde", ["yavas_altin_k1"], gram90=6500.0)
olay("Altın 3 ayda fonun 27 puan gerisinde", ["yavas_altin_k1", "yavas_altin_k2"], gram90=7430.0)
olay("Altın tamamlama seviyesine indi", ["altin_alt"], degis=[("gram_altin_canli", "canli", 5649.0)], ars=arsiv(gram=5800.0))
olay("Dolar 1 günde %2,5 sıçradı", ["kur_soku_k1"], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", 52.6)])
olay("Dolar 1 günde %12 sıçradı (Kas 2021 gibi)", ["kur_soku_k1", "kur_soku_k2"], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", 57.5)])
olay("Dolar her gün az az, 5 günde %3,2", ["kur_soku_k1"], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", 51.5)], ars=arsiv(66, usd=49.9) + arsiv(4, usd=51.3))
olay("Para piyasası fonu %0,14 kaybetti (27 Mar 2025 gibi)", ["fon_kayip_YLB_k1"], degis=[("fonlar", "YLB", "gunluk_getiri_pct", -0.14)])
olay("Üç fon birlikte düştü: tek bildirim", ["fon_kayip_hepsi_k1"], degis=[("fonlar", c, "gunluk_getiri_pct", -0.14) for c in ("YLB", "ZBJ", "BGP")])
olay("Para piyasası fonu %16 çöktü (yedek kaynak son fiyatı atsa bile)", ["fon_kayip_BGP_k1", "fon_kayip_BGP_k2"], degis=[("fonlar", "BGP", "supheli_son", {"degisim_pct": -16.0, "tarih": "2026-12-22"})])
olay("Bir fon ayda 0,6 puan geride kaldı", ["fon_geri_ZBJ"], degis=[("fonlar", "ZBJ", "getiri_30g_pct", 2.45)])
olay("Bir fonun fiyatı 4 gündür yok, diğerleri güncel", ["fon_donuk_BGP"], degis=[("fonlar", "BGP", "fiyat_tarihi", "2026-12-16")])
olay("Fonun alım-satım durumu değişti", ["fon_durum_ZBJ"], degis=[("fonlar", "ZBJ", "bilgi", {"trading_status": "PASİF"})], koruma={"fon_durum": {"ZBJ": {"durum": "AKTİF"}}})
olay("Para piyasası enflasyona yenildi", ["reel_getiri"], degis=[("tetikler", "reel_getiri", {"YLB": {"durum": "ACIL"}})])
olay("Merkez Bankası takvim dışı fonlama faizini 3 puan artırdı", ["faiz_ara_hamle"], degis=[("tcmb", "aofm", {"oran": 42.0})], an="2027-01-08 10:17")
olay("Merkez Bankası ara kararla politika faizini değiştirdi", ["faiz_ara_karar"], ars=arsiv(politika=33.0, son="2027-01-08"), an="2027-01-08 10:17")
olay("TCMB sayfası okunamadı, eski elle girilmiş faiz duruyor", [], degis=[("politika_faizi_oto", {"secilen": {"oran": 38.0, "kaynak": "elle"}})], an="2027-01-08 10:17")
olay("Satılan borsa eski raporda 'elde' görünüyor", [], degis=[("kural_sinavi", "varliklar", "borsa", {"elde": True, "kesin_hukum": "KALDI"})])
olay("Toplantı sonrası olağan 2,5 puan indirim", [], degis=[("tcmb", "aofm", {"oran": 36.5})], ars=arsiv(politika=38.5, son="2027-01-25"), an="2027-01-25 10:17")
olay("Nasdaq zirveden %21 düştü", ["yurtdisi_nasdaq"], degis=[("tetikler", "nasdaq_zirveden_pct", -21.0)])
olay("Fonun şirket borcu eşiği aşıldı", ["ozel_tahvil_ZBJ"], saglik={"ozel_tahvil_ZBJ": "UYARI: ZBJ %10.4"})
olay("Elde olan varlık sınavdan kaldı", ["sinav_altin_KALDI"], degis=[("kural_sinavi", "varliklar", "altin", "kesin_hukum", "KALDI")])
olay("Borsa yeniden sınavı geçti", ["sinav_borsa_GECTI"], degis=[("kural_sinavi", "varliklar", "borsa", "kesin_hukum", "GEÇTİ")])
json.dump({f"g{i:02d}": {"ZBJ": {"b": 5e10, "y": 38000}, "YLB": {"b": 1e11 if i < 40 else 6e10, "y": 376000}} for i in range(41)}, open(br.FON_HIST, "w"))
olay("Fondan %40 para çıktı", ["fon_erime_YLB"])
os.remove(br.FON_HIST)

print("3) Takvim")
H = {"hatirlatmalar": [{"tarih": "2027-01-02", "metin": "vade"}]}
olay("Cumartesiye denk gelen hatırlatma (2 Oca): 30 Ara'da", [], kapi=H, an="2026-12-30 10:17")
olay("Aynı hatırlatma 31 Ara'da (önceki iş günü; 1 Oca tatil)", ["hatirlatma_2027-01-02"], kapi=H, an="2026-12-31 08:17")
olay("Radar o gün çalışmadıysa 4 Oca'da", ["hatirlatma_2027-01-02"], kapi=H, an="2027-01-04 08:17")
olay("Bir hafta sonra", [], kapi=H, an="2027-01-11 08:17")

print("4) Bozuk, eksik ya da saçma veri: yanlış alarm yok, çökme yok")
for ad, v in (("yok", SIL), ("boş", None), ("sıfır", 0), ("eksi", -5945.0), ("yazı", "abc"), ("sonsuz", float("inf")), ("NaN", float("nan")), ("100 kat küçük", 59.45), ("100 kat büyük", 594500.0)):
    olay(f"Altın fiyatı {ad}", [], degis=[("gram_altin_canli", "canli", v)])
    olay(f"Dolar kuru {ad}", [], degis=[("kuresel", "usdtry_yahoo", "son_fiyat", v / 115 if isinstance(v, float) else v)])
for v in (None, 0, float("nan"), "x", -300.0, 40.0):
    olay(f"Nasdaq okuması {v}", [], degis=[("tetikler", "nasdaq_zirveden_pct", v)])
olay("Canlı altın yok, yedek kaynak seviyenin altında", ["altin_alt"], degis=[("gram_altin_canli", None), ("tetikler", "gram_altin", 5640.0)], ars=arsiv(gram=5800.0))
olay("Bir fonun verisi hiç gelmedi", [], degis=[("fonlar", "ZBJ", None)])
olay("Bütün fonlar eski (kaynak arızası): 'fon donuk' denmez", [], degis=[("fonlar", c, "fiyat_tarihi", "2026-12-16") for c in ("YLB", "ZBJ", "BGP", "AKU")])
olay("Arşiv boş", [], ars=[])
olay("Bütün rapor boş", [], degis=[(k, None) for k in temel()])
br.HEALTH.clear()
a = acik(degis=[("tetikler", "nasdaq_zirveden_pct", -25.0), ("kural_sinavi", "varliklar", {"altin": "bozuk"})])
kontrol(set(a) == {"yurtdisi_nasdaq"} and str(br.HEALTH.get("kapi_sinav", "")).startswith("HATA"), "Bir uyarının kodu hata verirse diğerleri çalışmaya devam eder, hata kayda geçer")

print("5) Uyarı uzun süre 'kör' kalırsa")
K = {"kor": {"altın fiyatı": "2026-12-17"}}
olay("Altın verisi 3 iş günüdür yok", ["kor_veri"], degis=[("gram_altin_canli", None), ("tetikler", "gram_altin", None)], koruma=copy.deepcopy(K))
olay("Altın verisi hafta sonu nedeniyle 'eski' (cuma → pazartesi)", [], degis=[("gram_altin_canli", None), ("tetikler", "gram_altin", None)], koruma={"kor": {"altın fiyatı": "2026-12-18"}}, an="2026-12-21 10:17")
k = copy.deepcopy(K); acik(koruma=k); kontrol(k["kor"] == {}, "Veri geri gelince sayaç sıfırlanır")
olay("Ayar dosyası bozuk", ["kor_ayar"], saglik={"ayarlar": "UYARI: ayarlar.json okunamadı"})

print("6) Rastgele bozulma: 4.000 deneme, hiçbirinde çökme yok")
rnd, cop = random.Random(22), [None, 0, -5000, "", "x", float("nan"), float("inf"), [], {}, True, 1e99]
def yollar(d, on=()):
    for k, v in d.items():
        yield on + (k,)
        if isinstance(v, dict):
            yield from yollar(v, on + (k,))
Y, coken = list(yollar(temel())), 0
eski, br.gecmis_gram = br.gecmis_gram, (lambda g, rows: 5700.0); A = arsiv(); saat("2026-12-22 10:17")
for _ in range(4000):
    R = temel()
    for y in rnd.sample(Y, 3):
        try:
            yaz(R, *y, deger=rnd.choice(cop))
        except Exception:
            pass
    try:
        x = br.bildirim_kapilari(R, {}, KAPI, {}, A)
        coken += any(k.startswith(("altin", "kur_", "fon_kayip")) for k in x)
    except Exception as ex:
        coken += 1; print("   ", type(ex).__name__, ex)
br.gecmis_gram = eski
kontrol(coken == 0, f"Çökme ya da sahte fiyat alarmı: {coken}")

print("7) Bildirim akışı: bir kez, teyitli, kaybolmadan")
def akis(adimlar, giden=None):
    """adimlar: [(zaman, açık kapılar)] → her adımda çalanlar"""
    d, b, out = {}, {}, []
    for t, a in adimlar:
        a = {k: ("b", "m") for k in a}
        ta, b2 = br.teyit_sec(a, b, d, t); y, d = br.bildirim_sec(ta, d, t, askida=b2); b = b2; out.append(y)
    return out
kontrol(akis([("2026-12-22 10:17", ["altin_alt"]), ("2026-12-22 11:17", []), ("2026-12-22 12:17", [])]) == [[], [], []], "Tek seferlik bozuk okuma telefonu çaldırmaz")
kontrol(akis([("2026-12-22 10:17", ["altin_alt"]), ("2026-12-22 11:17", ["altin_alt"]), ("2026-12-22 12:17", ["altin_alt"])]) == [[], ["altin_alt"], []], "Gerçek düşüş ikinci çalışmada (en geç 1 saat) bir kez çalar")
kontrol(akis([("2026-12-18 17:17", ["x"]), ("2026-12-18 18:52", ["x"]), ("2026-12-21 08:17", ["x"]), ("2026-12-22 08:17", ["x"])]) == [[], ["x"], [], []], "Hafta sonu boyunca açık kalan uyarı pazartesi yeniden çalmaz")
kontrol(akis([("2027-03-05 17:17", ["x"]), ("2027-03-05 18:52", ["x"]), ("2027-03-15 08:17", ["x"])]) == [[], ["x"], []], "Bayram arasından sonra da yeniden çalmaz")
kontrol(akis([("2026-12-14 10:17", ["x"]), ("2026-12-14 11:17", ["x"]), ("2026-12-15 10:17", []), ("2026-12-16 10:17", ["x"]), ("2026-12-16 11:17", ["x"])])[-1] == [], "Sınırda gidip gelen fiyat (1 gün kapanıp açılma) yeniden çalmaz")
kontrol(akis([("2026-12-14 10:17", ["x"]), ("2026-12-14 11:17", ["x"]), ("2026-12-15 10:17", []), ("2026-12-21 10:17", ["x"]), ("2026-12-21 11:17", ["x"])])[-1] == ["x"], "Kapanıp günler sonra yeniden açılırsa çalar")
kontrol(akis([("2026-12-24 08:17", ["hatirlatma_1"])]) == [["hatirlatma_1"]], "Hatırlatma beklemeden çalar")
kontrol(akis([("2026-12-22 10:17", ["y_k1", "y_k2"]), ("2026-12-22 11:17", ["y_k1", "y_k2"]), ("2026-12-23 10:17", ["y_k1", "y_k2", "y_k3"]), ("2026-12-23 11:17", ["y_k1", "y_k2", "y_k3"])]) == [[], ["y_k2"], [], ["y_k3"]], "Düşüş derinleşirse yeniden çalar; aynı anda iki kademe tek bildirim olur")
_, d = br.bildirim_sec({"altin_alt": 1}, {}, "2026-12-14 10:17"); _, d = br.bildirim_sec({}, d, "2026-12-15 10:17", kor=("altin_",)); y, _ = br.bildirim_sec({"altin_alt": 1}, d, "2026-12-21 10:17")
kontrol(y == [], "Verisi okunamayan uyarı 'kapandı' sayılmaz")
D = {"a": {"bildirildi": "2026-12-22 10:17", "kimlik": "a@2026-12-22 10:17", "baslik": "b", "metin": "m", "deneme": 1}}
kontrol(br.gonderim_denetle(copy.deepcopy(D), [], "2026-12-22 11:17") == ["a"], "GitHub'a düşmeyen bildirim bir sonraki çalışmada yeniden gönderilir")
kontrol(br.gonderim_denetle(copy.deepcopy(D), [{"body": "… a@2026-12-22 10:17 …"}], "2026-12-22 11:17") == [], "Ulaşan bildirim yeniden gönderilmez")
kontrol(br.gonderim_denetle(copy.deepcopy(D), None, "2026-12-22 11:17") == [], "GitHub listesi okunamadıysa körlemesine tekrar gönderilmez")
D["a"]["deneme"] = 3; kontrol(br.gonderim_denetle(D, [], "2026-12-22 13:17") == [], "En çok 3 deneme (sonsuz bildirim yok)")

print("8) Uçtan uca: dosyalarla, art arda çalışma")
def tam(t, R, giden=None):
    saat(t); br.HEALTH.clear(); br.AYAR = {"bildirim_kapilari": KAPI}
    if giden is None:
        os.path.exists(br.GIDEN_FILE) and os.remove(br.GIDEN_FILE)
    else:
        open(br.GIDEN_FILE, "w").write(giden)
    return br.alim_satim_bildirim(R)
R = temel(); yaz(R, "gram_altin_canli", "canli", deger=5640.0)
for f in (br.BILDIRIM_FILE, br.KORUMA_FILE):
    os.path.exists(f) and os.remove(f)
o1, o2 = tam("2026-12-22 10:17", R), tam("2026-12-22 11:17", R)
o3 = tam("2026-12-22 12:17", R, '{"kayitlar": []}'); o4 = tam("2026-12-22 13:17", R, '{"kayitlar": [{"body": "altin_alt@2026-12-22 11:17"}]}'); o5 = tam("2026-12-22 14:17", R, '{"kayitlar": []}')
s = lambda o: [x["anahtar"] for x in o["yeni"]]
kontrol([s(o) for o in (o1, o2, o3, o4, o5)] == [[], ["altin_alt"], ["altin_alt"], [], []], "Bekle → çal → gönderim düştü, yeniden çal → ulaştı → sus")
open(br.BILDIRIM_FILE, "w").write("{bozuk"); open(br.KORUMA_FILE, "w").write("[]"); o = [tam("2026-12-22 15:17", R), tam("2026-12-22 16:17", R)]
kontrol([s(x) for x in o] == [[], ["altin_alt"]], "Durum dosyası bozulursa çökmez; açık uyarı en kötü ihtimalle bir kez daha çalar")
open(br.GIDEN_FILE, "w").write(""); saat("2026-12-22 17:17"); kontrol(s(br.alim_satim_bildirim(R)) == [], "Bozuk GitHub listesi tekrar bildirim üretmez")
import re
met = json.dumps([acik(degis=x) for x in ([("fonlar", "YLB", "gunluk_getiri_pct", -2)], [("gram_altin_canli", "canli", 5000.0)])], ensure_ascii=False)
kontrol(not re.search(r"\d+ ?(gr|gram|adet)\b", met), "Bildirim metinlerinde adet/gram miktarı yok (kayıtlar herkese açık)")

[os.path.exists(f) and os.remove(f) for f in (br.BILDIRIM_FILE, br.KORUMA_FILE, br.GIDEN_FILE)]
eski, br.gecmis_gram = br.gecmis_gram, (lambda g, rows: GR[0]); cal = []
for t, g in (("2026-12-14 10:17", 6500.0), ("2026-12-14 11:17", 6500.0), ("2026-12-15 10:17", 6280.0), ("2026-12-16 10:17", 5700.0), ("2026-12-21 10:17", 6500.0), ("2026-12-21 11:17", 6500.0)):
    GR = [g]; cal += s(tam(t, temel()))
br.gecmis_gram = eski
kontrol([k for k in cal if k.startswith("yavas")] == ["yavas_altin_k1"], "Yavaş düşüş sınırında gidip gelirken yeniden çalmaz")

print("9) Nöbetçi: radarın kendisi durursa")
import nobetci
N = lambda simdi, son, cokme=None, bild=True: nobetci.karar({"son_basarili": son, **({"cokme": cokme} if cokme else {}), "bildirim": {} if bild else None}, datetime.strptime(simdi, "%Y-%m-%d %H:%M"))[0]
kontrol(N("2026-12-22 11:41", "2026-12-22 11:18:00") == "TAMAM", "Radar çalışıyor → bir şey yapmaz")
kontrol(N("2026-12-22 09:41", "2026-12-21 18:55:00") == "TAMAM", "Sabahın ilk çalışması biraz gecikti → bekler")
kontrol(N("2026-12-22 11:41", "2026-12-21 18:55:00") == "TETIKLE", "Sabahtan beri çalışma yok → radarı kendisi başlatır")
kontrol(N("2026-12-22 13:41", "2026-12-21 18:55:00") == "UYAR", "Hâlâ yok → telefona haber verir")
kontrol(N("2026-12-22 15:41", "2026-12-22 08:20:00", "ValueError") == "UYAR", "Radar her saat çöküyorsa (dosya yazılsa bile) → haber verir")
kontrol(N("2026-12-22 23:10", "2026-12-22 18:55:00") == "TAMAM" and N("2026-12-26 13:41", "2026-12-25 18:55:00") == "TAMAM", "Gece ve hafta sonu çalmaz")
kontrol(N("2026-12-22 11:41", None) == "TETIKLE" and nobetci.karar(None, datetime(2026, 12, 22, 13, 41))[0] == "UYAR", "Rapor dosyası yok ya da bozuk → çalıştırır / haber verir")
kontrol(N("2026-12-22 11:41", "2026-12-22 11:18:00", bild=False) == "UYAR", "Radar çalışıyor ama uyarı bölümü çökmüş → haber verir")

_c = re.search(r'- cron: "([\d,]+) (\d+)-(\d+) \* \* 1-5"', open(os.path.join(KOK, ".github", "workflows", "nobetci.yml"), encoding="utf-8").read())
kontrol(_c and len(_c.group(1).split(",")) >= 3 and int(_c.group(2)) <= 6 and int(_c.group(3)) >= 15, "Nöbetçi mesai boyunca saatte en az 3 kez denenir (GitHub atlarsa diğerleri yakalar)")

print("9b) Arıza: telefona gider, bir kez, düzelince kapanır")
import ariza
def rap(agir=False, cokme=None, **h):
    tum = {"evds_aofm": "OK", "enflasyon": "OK", **h}
    bad = {k: v for k, v in tum.items() if v != "OK"}
    return {"agir_calisma": agir, **({"cokme": cokme} if cokme else {}), "saglik": {"tum_moduller": tum, "hatali_moduller": bad, "ariza_tetikleyen": sorted(k for k, v in bad.items() if not v.startswith("NOT"))}}
def ariza_akis(raporlar, kayitlar=None, gonderilsin=True):
    d, K, out = {}, list(kayitlar or []), []
    for i, r in enumerate(raporlar):
        d = json.loads(json.dumps(ariza.hesapla(r, d, f"2026-12-23 {8 + i:02d}:17", "failure" if r is None else "success")))
        x = ariza.uzlastir(d, K)
        for a in x["ac"] if gonderilsin or i > 2 else []:
            K.append({"number": 100 + len(K), "state": "OPEN", "body": a["govde"]})
        for k in K:
            k["state"] = "CLOSED" if k["number"] in x["kapat"] else k["state"]
        out.append((len(x["ac"]), len(x["kapat"])))
    return out, K
E = {"evds_aofm": "HATA: APIError: bağlantı", "enflasyon": "HATA: APIError: bağlantı"}
kontrol(ariza_akis([rap(**E), rap()])[0] == [(0, 0), (0, 0)], "Tek çalışmada düzelen kesinti telefonu çaldırmaz")
o, K = ariza_akis([rap(**E), rap(**E), rap(**E), rap(), rap()])
kontrol(o == [(0, 0), (1, 0), (0, 0), (0, 1), (0, 0)] and "Merkez Bankası verileri" in K[0]["body"], "Süren arıza ikinci çalışmada bir kez çalar, düzelince kaydı kapanır")
kontrol(ariza_akis([rap(**E), rap(**E), rap(yahoo_x="HATA: a", **E), rap(yahoo_x="HATA: a", **E)])[0] == [(0, 0), (1, 0), (0, 0), (1, 0)], "Açık bir arıza varken çıkan ikinci, farklı arıza da bildirilir (18 Ara'da kaybolmuştu)")
kontrol(ariza_akis([rap(True, tahvil_analiz="HATA: x"), rap(), rap(), rap(True, tahvil_analiz="OK")])[0] == [(0, 0), (1, 0), (0, 0), (0, 1)], "Günde iki kez okunan veri: arada denenmediği saatlerde 'düzeldi' sanılmaz")
kontrol(ariza_akis([rap(yahoo_x="HATA: a"), rap(), rap()])[0] == [(0, 0)] * 3, "Her saat okunan veri bir kez bozulup sonra listeden çıkarsa arıza sürüyor sanılmaz")
kontrol(ariza_akis([rap(cokme="ValueError", ana_akis="ValueError")] * 2 + [rap()])[0] == [(0, 0), (1, 0), (0, 1)], "Radar çökerse çalar, dönünce kapanır")
kontrol(ariza_akis([None, None, rap()])[0] == [(1, 0), (0, 0), (0, 1)], "Betik hiç başlamazsa beklemeden, günde bir kez çalar")
kontrol(ariza_akis([rap(**E)] * 5, gonderilsin=False)[0] == [(0, 0), (1, 0), (1, 0), (1, 0), (0, 0)], "Arıza bildirimi GitHub'a düşmezse yeniden denenir")
kontrol(ariza.uzlastir(ariza.hesapla(rap(**E), {"Merkez Bankası verileri": {"ilk": "x", "sayi": 3}}, "y"), None) == {"ac": [], "kapat": []}, "GitHub listesi okunamazsa ne açar ne kapatır")
kontrol(ariza_akis([rap()], [{"number": 13, "state": "OPEN", "body": "eski düzen"}])[0] == [(0, 1)] and ariza_akis([rap(**E)], [{"number": 13, "state": "OPEN", "body": "eski düzen"}])[0] == [(0, 0)], "Eski düzenden açık kalan kayıt, arıza yoksa kapanır")
kontrol(ariza_akis([rap(tahvil="NOT: yedek çalıştı")] * 3)[0] == [(0, 0)] * 3, "Yedek kaynağı devrede olan veri arıza sayılmaz")
K = ariza_akis([rap(**E)] * 2)[1]; K[0]["state"] = "CLOSED"; d = {"Merkez Bankası verileri": {"ilk": "2026-12-23 08:17", "sayi": 9, "moduller": E}}
kontrol(ariza.uzlastir(d, K) == {"ac": [], "kapat": []}, "Sen kaydı elle kapatırsan her saat yeniden açılmaz")
for bozuk in (None, [], "x", {"a": 1}, {"Merkez Bankası verileri": None}):
    ariza.hesapla(rap(**E), bozuk, "2026-12-23 08:17"); ariza.uzlastir(bozuk if isinstance(bozuk, dict) else {}, [])
kontrol(True, "Bozuk arıza durum dosyası çökertmez")

import ast, collections
sayim = collections.Counter(n.name for n in ast.parse(open(os.path.join(KOK, "bist_radar.py"), encoding="utf-8").read()).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)))
kontrol(not [k for k, n in sayim.items() if n > 1], "Kodda aynı adlı iki işlev yok (biri diğerini sessizce bozar)")

print("11) Dünya turu: geniş bakar, kaynaksız bilgi almaz, telefonu çaldıramaz")
KAYNAK = open(os.path.join(KOK, "bist_radar.py"), encoding="utf-8").read(); AGAC = ast.parse(KAYNAK)
dokunan = {n.name for n in AGAC.body if isinstance(n, ast.FunctionDef) and re.search(r"dunya|olay_takvimi|DUNYA_OLCUM", ast.get_source_segment(KAYNAK, n))}
kontrol(dokunan == {"dunya_olcum", "dunya_turu", "main"}, f"Hiçbir alarm, sinyal ya da kural işlevi dünya turunu okumaz {sorted(dokunan)}")
kontrol(not set(br.DUNYA_OLCUM) & set(br.KURESEL) and not {v[0] for v in br.DUNYA_OLCUM.values()} & set(br.KURESEL.values()), "Sessiz ölçümler kuralların okuduğu dünya verisiyle karışmaz")
O = {"olay": "Deneme", "etki": ["altın"], "dogrulandi": "2026-12-25", "kaynak": ["https://www.federalreserve.gov/x"], "tarihler": ["2027-01-27"]}
ret = lambda **k: br.olay_ret({a: b for a, b in {**O, **k}.items() if b is not SIL})
kontrol(ret() is None and ret(kaynak=["https://www.a.com/x", "https://b.com.tr/y"]) is None, "Resmî kaynaklı ya da iki ayrı yayınlı olay alınır")
for ad, k in (("kaynağı yok", {"kaynak": SIL}), ("kaynak listesi boş", {"kaynak": []}), ("tek haber sitesi", {"kaynak": ["https://www.a.com/x"]}),
              ("aynı sitenin iki haberi", {"kaynak": ["https://www.a.com/x", "https://a.com/y"]}), ("resmî siteye benzeyen sahte adres", {"kaynak": ["https://federalreserve.gov.ornek.com/x"]}),
              ("adres değil, düz yazı", {"kaynak": ["duydum"]}), ("kaynak yazı olarak verilmiş", {"kaynak": "https://www.federalreserve.gov/x"}),
              ("paramıza etkisi yazılmamış", {"etki": []}), ("paramız dışında bir şeye etkisi yazılmış", {"etki": ["kripto"]}), ("etki yazı olarak verilmiş", {"etki": "altın"}),
              ("hafta sonuna düşen tarih", {"tarihler": ["2027-01-30"]}), ("olmayan tarih", {"tarihler": ["2027-02-30"]}), ("tarih yok", {"tarihler": []}),
              ("doğrulama günü yok", {"dogrulandi": SIL}), ("adı boş", {"olay": " "})):
    kontrol(ret(**k), f"Alınmaz: {ad} → {ret(**k)}")
kontrol(all(br.olay_ret(x) for x in (None, "x", 5, [], {})), "Bozuk kayıt çökertmez, alınmaz")
def tur(an, takvim):
    saat(an); br.HEALTH.clear(); br.AYAR = {"olay_takvimi": takvim}; return br.dunya_turu({}), dict(br.HEALTH)
o, h = tur("2027-01-13 10:17", [O, {**O, "olay": "Kaynaksız", "kaynak": []}])
kontrol([x["olay"] for x in o["yaklasan"]] == ["Deneme"] and h["dunya_takvim_ret"].startswith("NOT") and "Kaynaksız" in h["dunya_takvim_ret"], "Bir kötü kayıt diğerlerini götürmez, adı ve nedeni rapora yazılır")
kontrol(tur("2027-01-12 10:17", [O])[0]["yaklasan"] == [] and tur("2027-01-27 10:17", [O])[0]["yaklasan"][0]["kalan_gun"] == 0 and tur("2027-01-28 10:17", [O])[0]["sonraki"] is None, "Olay 14 gün kala görünür, gününde durur, geçince kalkar")
kontrol("dunya_takvim_eski" in tur("2027-01-20 10:17", [{**O, "dogrulandi": "2026-11-01"}])[1] and "dunya_takvim_eski" not in tur("2027-01-20 10:17", [O])[1], "Tarihi çoktan doğrulanmış olay yaklaşınca 'kaynağına yeniden bak' notu çıkar")
for bozuk in (None, [], {}, "x", 5):
    o, h = tur("2027-01-20 10:17", bozuk); kontrol(o["yaklasan"] == [] and all(v.startswith("NOT") for v in h.values()), f"Takvim {bozuk!r} ise: çökme yok, alarm yok")
GT = json.load(open(os.path.join(KOK, "ayarlar.json"), encoding="utf-8"))["olay_takvimi"]; G_ = {x["olay"]: x["tarihler"] for x in GT}
kontrol(not [x["olay"] for x in GT if br.olay_ret(x)] and all(x["tarihler"] == sorted(set(x["tarihler"])) for x in GT), f"Gerçek takvimdeki {len(GT)} olay dizisinin hepsi kurala uyuyor, tarih tekrarı yok")
kontrol(not {"2027-10-27", "2027-12-08"} & set(G_["ABD Merkez Bankası (Fed) faiz kararı"]), "Fed'in kaldırdığı aralık toplantısı ve kararsız ekim toplantısı takvimde yok")
kontrol(len([d for d in br.PPK_TAKVIMI if d.startswith("2027")]) == 8 and all(datetime.strptime(d, "%Y-%m-%d").weekday() == 3 for d in br.PPK_TAKVIMI), "Merkez Bankası'nın 2027'deki sekiz faiz toplantısının hepsi listede (hepsi perşembe)")

print("12) Sessiz ölçüm okunamazsa: önce not, 3 iş günü sürerse arıza")
class YokYF:
    @staticmethod
    def download(*a, **k):
        raise RuntimeError("simge yok")
def olc(an, onceki, kaynak=YokYF):
    saat(an); br.HEALTH.clear(); br.yf = kaynak; return br.dunya_olcum(onceki), {k: v for k, v in br.HEALTH.items() if k.startswith("dunya_")}
gercek_yf = br.yf
o1, h1 = olc("2026-12-21 09:17", None); o2, h2 = olc("2026-12-23 09:17", o1); o3, h3 = olc("2026-12-24 09:17", o2)
kontrol(all(v.startswith("NOT") for v in {**h1, **h2}.values()) and all(v.startswith("HATA") for v in h3.values()) and len(h3) == 4, "İlk iki iş günü yalnız not, üçüncüde arıza (hiç okunamamış ölçüm de sayılır)")
kontrol(all(v == {**v, "hata": "okunamadı", "son_okuma": "2026-12-21"} and "son" not in v for v in o3.values()), "Okunamayan ölçümün eski fiyatı 'güncel' diye gösterilmez")
h4 = olc("2026-12-21 09:17", {k: {"son_okuma": "2026-12-18"} for k in br.DUNYA_OLCUM})[1]
kontrol(all(v.startswith("NOT") for v in h4.values()), "Hafta sonu geçen süreye sayılmaz (cuma → pazartesi)")
kontrol(ariza_akis([rap(True, **h3), rap(), rap(), rap(True, dunya_yen="OK")])[0] == [(0, 0), (1, 0), (0, 0), (0, 1)] and ariza.grup("dunya_yen") == "Dünya piyasaları", "Süren arıza bir kez, tek kayıtla haber verilir; düzelince kapanır")
br.yf = gercek_yf; br.AYAR = {}
for bozuk in (None, [], "x", {"yen": None}, {"yen": {"son_okuma": None}}, {"yen": {"son_okuma": "bozuk"}}):
    try:
        olc("2026-12-21 09:17", bozuk); olc("2026-12-21 09:17", bozuk, gercek_yf); ok = True
    except Exception as ex:
        ok = False; print("   ", type(ex).__name__, ex)
    kontrol(ok, f"Önceki kayıt {bozuk!r} ise çökmez")

print("10) Gerçek rapor ve gerçek ayar dosyası")
try:
    G = json.load(open(os.path.join(KOK, "output", "radar.json"), encoding="utf-8")); GA = json.load(open(os.path.join(KOK, "ayarlar.json"), encoding="utf-8"))
    os.chdir(KOK); saat(G["uretim_zamani_tr"][:16]); br.HEALTH.clear()
    # 31 Ara: fon rolleri de gerçek ayardan (önceden test başındaki örnek liste kullanılıyordu; ZBJ satılınca yanlış alarm verdi)
    br.CEPHANE, br.BORSA, br.TAHVIL = ([k for k, v in GA["fonlar"].items() if v == r] for r in ("cephane", "borsa", "tahvil"))
    C = br.kapi_baglami(G, G["saglik"]["tum_moduller"], GA["bildirim_kapilari"], {}); x = br.kapilari_calistir(C)
    kontrol(not C["hatali"] and not C["kor"], f"Bütün uyarılar canlı veriyle çalışıyor; okunamayan veri yok {sorted(C['kor'])} {C['hatali']}")
    print("     şu an açık:", sorted(x), "| 3 aylık fark:", {k: v[2] for k, v in C["yavas"].items()})
finally:
    os.chdir(KOK); shutil.rmtree(CALISMA, ignore_errors=True)
print(f"\n{sum(SONUC)}/{len(SONUC)} senaryo geçti"); sys.exit(0 if all(SONUC) else 1)
