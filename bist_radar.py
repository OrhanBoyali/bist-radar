#!/usr/bin/env python3
"""
BIST RADAR v3 — borsapy (birincil) + Yahoo (yedek)
Piyasa verisi üretir → output/radar.json. KİŞİSEL VERİ (pay adedi, tutar) İÇERMEZ.
Her modül ayrı denenir; kırılan modül "saglik" bölümüne yazılır,
iş akışı bunu GitHub Issue olarak açar (e-posta bildirimi).
"""
import csv, json, math, os, re, signal, socket, time
from datetime import datetime, timezone, timedelta, date
socket.setdefaulttimeout(60)   # 3 Eki: cevap vermeyen kaynak betiği sonsuza kadar bekletmesin
import numpy as np
import pandas as pd

TR_TZ = timezone(timedelta(hours=3))
NOW = datetime.now(TR_TZ)
if os.environ.get("RADAR_TEST_NOW"):     # SADECE testler için: günün farklı saatlerini canlandırmak
    NOW = datetime.strptime(os.environ["RADAR_TEST_NOW"], "%Y-%m-%d %H:%M").replace(tzinfo=TR_TZ)
OUT = "output/radar.json"
YAB_HIST = "output/yabanci_gecmis.json"
TICKERS_FILE = "tickers.txt"

# ---- SİSTEM AYARLARI (ana kayıttan; değişince güncelle) -------------------
LEVELS = {"korunan_taban": 13000, "tez_cizgisi_haftalik": 12600}
# 6 Eki: portföy fonları ve ayarlar artık ayarlar.json'dan okunur; aşağıdakiler sadece VARSAYILAN (dosya yoksa/bozuksa)
VARSAYILAN_FONLAR = {"YLB": "cephane", "IJV": "cephane", "ZBJ": "cephane", "BGP": "cephane",
                     "TIE": "borsa", "AKU": "borsa", "DLY": "izleme"}
FUNDS = list(VARSAYILAN_FONLAR)
CEPHANE = [k for k, v in VARSAYILAN_FONLAR.items() if v == "cephane"]   # reel getiri kuralı SADECE bunlara
BORSA = [k for k, v in VARSAYILAN_FONLAR.items() if v == "borsa"]
STOPAJ_PP = 0.175          # para piyasası fonu stopajı (kârdan). Değişirse güncelle.
REEL_ALARM, REEL_ACIL = 0.5, 0.0   # NET reel getiri eşikleri (aylık %)
TUFE_AYLIK_MANUEL = 1.84   # otomatik alınamazsa kullanılır (Ağustos 2026)
# Politika faizi yılda 8 kez değişir → PPK sonrası BURAYI güncelle
POLITIKA_FAIZI = {"oran": 37.0, "karar_tarihi": "2026-09-10", "sonraki_ppk": "2026-10-22"}
NASDAQ_ESIK, ALTIN_ESIK = -15.0, -5.0
SEKTOR = ["XBANK", "XUSIN", "XHOLD", "XUTEK", "XUMAL"]
YAHOO_INDEX = {"XU100": "XU100.IS", "XU030": "XU030.IS", "XBANK": "XBANK.IS", "XUSIN": "XUSIN.IS"}
KURESEL = {"brent_yahoo": "BZ=F",   # 3 Eki: sadece borsapy BRENT ile çapraz kontrol için
           "sp500": "^GSPC", "nasdaq": "^IXIC", "vix": "^VIX",
           "dolar_endeksi": "DX-Y.NYB", "abd_10y": "^TNX", "ons_altin": "GC=F",
           # 30 Eki (kullanıcı onayı): küresel para akışı göstergeleri
           "tur_etf": "TUR",          # iShares MSCI Türkiye (dolar) — yabancının Türkiye'ye bakışı
           "eem_etf": "EEM",          # gelişmekte olan ülkeler (dolar) — Türkiye'ye özgü mü, genel mi?
           "emb_etf": "EMB",          # gelişmekte olan ülke dolar tahvilleri — küresel kredi stresi
           "hyg_etf": "HYG",          # ABD yüksek getirili şirket tahvilleri — risk iştahı
           "bitcoin": "BTC-USD",      # 7/24 risk iştahı (hafta sonu dahil)
           "usdtry_yahoo": "TRY=X",   # BIST'in dolar bazında değeri + USDT primi için yedek kur
           "abd_5y": "^FVX"}          # 1 Ara: Türkiye dolar borç risk primi (CDS yerine) için ABD 5 yıllık faizi
# 5 Kas (hata #29): New York borsasında işlem görenler — NY seansı açıkken (TR ~16:30/17:30–23:00/00:00) son bar KISMİ
ABD_SEANS = {"sp500", "nasdaq", "vix", "tur_etf", "eem_etf", "emb_etf", "hyg_etf"}
ONS_GRAM = 31.1034768          # 1 troy ons = 31,1035 gram
# Brent Yahoo'dan ALINMAZ: vade geçişinde sahte düşüş gösterdi (21 Eyl). borsapy BRENT kullanılır.
FX_LIST = ["USD", "EUR", "gram-altin", "ceyrek-altin", "yarim-altin", "tam-altin", "BRENT"]  # ons-altin çıkarıldı: borsapy anlamsız değer veriyordu

# ---- SAĞLIK TAKİBİ --------------------------------------------------------
HEALTH = {}
def _gizle(metin):
    """Hata mesajlarında gizli anahtar değerlerini maskeler (depo ve Issue'lar herkese açık)."""
    metin = str(metin)
    for ad in ("FONOLOJI_KEY", "EVDS_API_KEY", "FRED_API_KEY", "GH_TOKEN", "GITHUB_TOKEN"):
        v = os.environ.get(ad) or ""
        if len(v) >= 6:
            metin = metin.replace(v, "***")
    return metin

# ---- SÜRE YÖNETİMİ (12 Eki) ------------------------------------------------
# 12 Eki sabah ağır çalışması 40 dk iş sınırına takılıp iptal edildi; nerede yavaşladığı günlükte görünmüyordu.
# (1) Her modülün süresi ölçülür ve günlüğe yazılır; (2) yumuşak bütçe dolunca ağır modüller başlatılmaz
# (önceki veri korunur); (3) sert sınırda çalışma kesilir, önceki veri + süre raporu yazılır, iş yine de biter.
BASLANGIC = time.time()
SURE_BUTCE_DK = float(os.environ.get("RADAR_BUTCE_DK") or 25)
SURE_SERT_DK = float(os.environ.get("RADAR_SERT_DK") or 34)
SURELER, CALISAN = {}, [None]
_SERI = {}          # 30 Eki: ham günlük seriler (BIST dolar bazı vb. için) — sadece bu çalışma
AGIR_MODULLER = ("rakip_tarama", "tahvil_analiz", "verim_evds", "gram_altin_gecmis", "rezerv_rt", "dunya_olcum")

class SureAsimi(BaseException):
    """Sert süre sınırı. BaseException: safe() bunu yutmaz, ana akışa kadar çıkar."""

def gecen_dk():
    return (time.time() - BASLANGIC) / 60

def butce_doldu():
    return gecen_dk() >= SURE_BUTCE_DK

def en_yavaslar(n=10):
    return dict(sorted(SURELER.items(), key=lambda x: -x[1])[:n])

# ---- KAYNAK KARNESİ (12 Eki, kullanıcı ilkesi) --------------------------------
# "Bir kaynaktan düzenli veri alamıyorsak ya yeni kaynak bulalım ya erişimi düzeltelim."
# Her çalışmada her veri kaynağının kaç çağrısının başarılı olduğu kaydedilir; son 20 denemede başarı düşükse,
# art arda başarısızsa ya da 24 saattir hiç başarı yoksa UYARI (bildirim). Başarısız saatler de raporlanır.
KARNE_FILE = "output/kaynak_karnesi.json"
KAYNAK_ESLEME = (("fonoloji", ("fonoloji_",)), ("tefas", ("fon_", "rakip_tarama")), ("evds", ("evds_", "verim_evds")),
                 ("yahoo", ("yahoo_",)), ("borsapy_endeks", ("borsapy_endeks_", "genislik_")),
                 ("yabanci_payi", ("yabanci_orani", "yabanci_orani_toplu")), ("doviz_altin", ("fx_", "gram_altin_gecmis")),
                 ("tahvil_faizi", ("tahvil", "tahvil_doviz_kendi")),
                 ("tradingview", ("tahvil_tradingview", "verim_gecmisi_tv")), ("takvim", ("takvim_",)),
                 ("kripto", ("usdt_btcturk", "usdt_paribu")))
KAYNAK_HARIC = ("fon_akis", "fon_tutarlilik")          # hesaplama modülleri, veri kaynağı değil
KARNE_SAYAC = {}
KARNE_ESIK_PCT, KARNE_ARDISIK, KARNE_MIN_DENEME = 70, 4, 8
YEDEK_KAYNAK = {"tahvil_faizi": "tradingview", "tefas": "fonoloji"}   # 15 Eki: yedeği çalışan kaynak uyarı değil not üretir

def _kaynak_bul(name):
    if name in KAYNAK_HARIC:
        return None
    for kaynak, onekler in KAYNAK_ESLEME:
        for o in onekler:
            if (o.endswith("_") and name.startswith(o)) or name == o:
                return kaynak
    return None

def _karne_say(name):
    kaynak = _kaynak_bul(name)
    durum = str(HEALTH.get(name, ""))
    if not kaynak or "bu turda atlandı" in durum:       # devre kesiciyle hiç denenmeyen çağrı sayılmaz
        return
    d = KARNE_SAYAC.setdefault(kaynak, [0, 0])
    d[0] += 1
    d[1] += 0 if durum.startswith("HATA") else 1

def hafta_ici_saniye(bas, son):
    """14 Ara: iki an arasındaki süre, aradaki Cumartesi/Pazar günleri düşülerek (saniye). Saf hesap."""
    toplam = (son - bas).total_seconds()
    g = bas.date() + timedelta(days=1)
    while g <= son.date():
        if g.weekday() >= 5:
            toplam -= 86400
        g += timedelta(days=1)
    return max(0.0, toplam)

def kaynak_karnesi():
    """Bu çalışmanın sayımlarını dosyaya ekler, her kaynak için son 20 denemenin özetini döndürür."""
    gecmis = []
    if os.path.exists(KARNE_FILE):
        try:
            gecmis = json.load(open(KARNE_FILE, encoding="utf-8")).get("calismalar") or []
        except Exception as e:
            HEALTH["karne_okuma"] = f"UYARI: kaynak karnesi okunamadı, yeniden başlatıldı ({type(e).__name__})"
            gecmis = []
    if KARNE_SAYAC:
        gecmis.append({"t": NOW.strftime("%Y-%m-%d %H:%M"), "k": {k: list(v) for k, v in KARNE_SAYAC.items()}})
    gecmis = gecmis[-200:]
    os.makedirs("output", exist_ok=True)
    json.dump({"calismalar": gecmis}, open(KARNE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    ozet = {}
    for kaynak, _ in KAYNAK_ESLEME:
        den = [(c["t"], c["k"][kaynak]) for c in gecmis if kaynak in c.get("k", {}) and c["k"][kaynak][0] > 0]
        if not den:
            continue
        son = den[-20:]
        basari = [(t, b / d >= 0.5) for t, (d, b) in son]
        pct_ = round(100 * sum(ok for _, ok in basari) / len(basari))
        ardisik = 0
        for _, ok in reversed(basari):
            if ok:
                break
            ardisik += 1
        saatler = {}
        for t, ok in basari:
            if not ok:
                saatler[t[11:13]] = saatler.get(t[11:13], 0) + 1
        son_basari = next((t for t, ok in reversed(basari) if ok), None)
        gun_basarisiz = False
        # 14 Ara: "bir gündür başarı yok" hafta sonunu saymaz (Pzt sabahı tek başarısızlık Cuma 18:52'den beri
        # 61 saat gibi görünüp UYARI açıyordu)
        if son_basari is None or hafta_ici_saniye(datetime.strptime(son_basari, "%Y-%m-%d %H:%M"), NOW.replace(tzinfo=None)) > 86400:
            gun_basarisiz = len(den) >= 3
        if len(son) < KARNE_MIN_DENEME and not gun_basarisiz and ardisik < KARNE_ARDISIK:
            durum = "VERİ BİRİKİYOR"
        elif pct_ < KARNE_ESIK_PCT or ardisik >= KARNE_ARDISIK or gun_basarisiz:
            durum = "ZAYIF"
            _y = YEDEK_KAYNAK.get(kaynak)
            _yedek_ok = bool(_y and KARNE_SAYAC.get(_y) and KARNE_SAYAC[_y][1] > 0)
            HEALTH[f"kaynak_{kaynak}"] = (("NOT" if _yedek_ok else "UYARI") + f": {kaynak} kaynağı düzenli veri vermiyor — son {len(son)} denemenin %{100 - pct_}'i "
                                         f"başarısız, art arda {ardisik}, son başarı {son_basari or 'yok'}; başarısız saatler "
                                         f"{dict(sorted(saatler.items()))} → erişimi düzelt ya da yeni kaynak bul"
                                         + (f" (yedek {_y} bu turda çalıştı, veri kesintisiz)" if _yedek_ok else ""))
        else:
            durum = "İYİ"
        ozet[kaynak] = {"durum": durum, "son_deneme_sayisi": len(son), "basari_pct": pct_, "ardisik_basarisiz": ardisik,
                        "son_basari": son_basari, "basarisiz_saatler": dict(sorted(saatler.items())),
                        "bu_calisma": KARNE_SAYAC.get(kaynak)}
    return ozet

def safe(name, fn):
    if name in AGIR_MODULLER and butce_doldu():
        HEALTH[name] = f"NOT: süre bütçesi ({SURE_BUTCE_DK:.0f} dk) doldu — bu turda atlandı, önceki veri korunur"
        print(f"[{gecen_dk():5.1f} dk] {name}: ATLANDI (süre bütçesi)", flush=True)
        return None
    once = HEALTH.get(name)
    t0 = time.time(); CALISAN[0] = name
    try:
        return _safe_ic(name, fn, once)
    finally:
        dt = time.time() - t0
        SURELER[name] = round(SURELER.get(name, 0) + dt, 1); CALISAN[0] = None
        _karne_say(name)
        if dt >= 3 or HEALTH.get(name) != "OK":
            print(f"[{gecen_dk():5.1f} dk] {name}: {str(HEALTH.get(name))[:90]} ({dt:.1f} sn)", flush=True)

def _safe_ic(name, fn, once):
    try:
        r = fn()
        simdi = HEALTH.get(name)
        # 9 Eki: fonksiyon kendi adına NOT/UYARI yazdıysa "OK" ile ezilmez
        if not (simdi != once and str(simdi).startswith(("NOT:", "UYARI:"))):
            HEALTH[name] = "OK"
        return r
    except Exception as e:
        HEALTH[name] = _gizle(f"HATA: {type(e).__name__}: {str(e)[:200]}")
        return None

# ---- AYAR DOSYASI (6 Eki) --------------------------------------------------
AYAR_DOSYASI = os.environ.get("RADAR_AYARLAR", "ayarlar.json")

# 22 Ara: koruma kapılarının eşikleri (ayarlar.json → bildirim_kapilari.koruma ile değiştirilebilir). Geçmişle seçildi:
# para piyasası fonları 5 yılda yalnız 1 gün −%0,05'i aştı; Eyl 2023+ altın ani 6, yavaş 2, kur 2 kez.
KORUMA_ESIK = {"fon_gun_kayip": -0.05, "fon_ay_geri": -0.4, "fon_donuk_is_gunu": 3, "fon_erime": -30.0, "fon_yatirimci": -15.0,
               "yavas_puan": -15.0, "yavas_adim": 10.0, "altin_gun": -5.0, "altin_5g": -8.0, "kur_gun": 2.0, "kur_5g": 3.0,
               "faiz_5g": 2.0, "kor_is_gunu": 3}

def ayarlari_yukle():
    """ayarlar.json'u okur ve doğrular. Geçersiz alan varsayılana döner, betik asla bu yüzden çökmez."""
    if not os.path.exists(AYAR_DOSYASI):
        return {}, "varsayılan (ayarlar.json yok)"
    try:
        a = json.load(open(AYAR_DOSYASI, encoding="utf-8"))
        if not isinstance(a, dict):
            raise ValueError("kök JSON nesne değil")
    except Exception as e:
        HEALTH["ayarlar"] = f"UYARI: ayarlar.json okunamadı ({type(e).__name__}: {str(e)[:80]}) — varsayılanlar kullanıldı"
        return {}, "varsayılan (dosya okunamadı)"
    sorun = []
    def num(x, lo, hi):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi
    kontroller = {
        "fonlar": lambda v: isinstance(v, dict) and v and all(isinstance(k, str) and k.isalnum() and r in ("cephane", "borsa", "tahvil", "izleme") for k, r in v.items()),
        "seviyeler": lambda v: isinstance(v, dict) and all(num(v.get(k), 1000, 100000) for k in ("korunan_taban", "tez_cizgisi_haftalik")),
        "politika_faizi": lambda v: isinstance(v, dict) and num(v.get("oran"), 0, 100) and isinstance(v.get("sonraki_ppk"), str)
                                    and isinstance(v.get("karar_tarihi"), str),
        "stopaj_ppf": lambda v: num(v, 0, 1),
        "reel_alarm": lambda v: num(v, -5, 5), "reel_acil": lambda v: num(v, -5, 5),
        "tufe_aylik_manuel": lambda v: num(v, -5, 20),
        "min_fon_buyuklugu": lambda v: num(v, 0, 1e12),
        "tasfiye_kurucular": lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v),
        # 17 Eki: borsa planı (kullanıcı kararı B) ve panik dibi alarmı eşikleri
        "borsa_plani": lambda v: isinstance(v, dict) and isinstance(v.get("kurallar"), list) and all(
            isinstance(k, dict) and isinstance(k.get("ad"), str) and k.get("tip") in ("gunluk_kapanis_ustu", "haftalik_kapanis_alti")
            and num(k.get("seviye"), 1000, 100000) and isinstance(k.get("islem"), str)
            and isinstance(k.get("gerceklesti", False), bool) for k in v["kurallar"])
            and (v.get("zaman_duragi") is None or (isinstance(v["zaman_duragi"], dict) and isinstance(v["zaman_duragi"].get("tarih"), str)
                                                   and len(v["zaman_duragi"]["tarih"]) == 10))
            # 5 Ara: refleks (isteğe bağlı) — aktif bool, başlangıç tarihi, makul adım/oran/yüzde
            and (v.get("refleks") is None or (isinstance(v["refleks"], dict) and isinstance(v["refleks"].get("aktif"), bool)
                 and isinstance(v["refleks"].get("baslangic"), str) and len(v["refleks"]["baslangic"]) == 10
                 and num(v["refleks"].get("hedef_adim_gun", 42), 7, 365) and num(v["refleks"].get("hedef_adim_oran", 0.34), 0.05, 0.9)
                 and num(v["refleks"].get("hedef_taban_pct", 3), 0, 20) and num(v["refleks"].get("iz_koruma_pct", 7), 1, 30)
                 and isinstance(v["refleks"].get("iz_koruma", {}), dict)
                 and isinstance((v["refleks"].get("iz_koruma") or {}).get("gerceklesti", False), bool))),
        "panik_dibi": lambda v: isinstance(v, dict) and num(v.get("dusus_pct"), -20, 0) and num(v.get("hacim_kat"), 1, 10)
                                and num(v.get("donus_pct"), 0, 20) and num(v.get("taban_min", 0), 0, 1000),
        "ozel_tahvil_esik": lambda v: isinstance(v, dict) and all(num(v.get(n, 1), 0.1, 100) for n in ("pay_pct", "artis_puan", "onay_artis_puan")),   # 20 Eki
        # 13 Ara: kullanıcının "gördüm, bekliyoruz" dediği hızlı artış uyarıları — {"BGP": {"seviye": 7.61, "tarih": "2026-12-13"}}
        "ozel_tahvil_onay": lambda v: isinstance(v, dict) and all(
            isinstance(k, str) and isinstance(x, dict) and num(x.get("seviye"), 0, 100)
            and isinstance(x.get("tarih"), str) and len(x["tarih"]) == 10 for k, x in v.items()),
        # 15 Ara: telefona gidecek "alım-satım anı" kapıları (kullanıcı kararı A) — tutar/adet içermez
        "bildirim_kapilari": lambda v: isinstance(v, dict)
            and all(num(v[k], lo, hi) for k, lo, hi in (("gram_altin_alt", 100, 100000), ("nasdaq_zirveden_alt", -90, 0),
                                                        ("rotasyon_min_buyukluk", 0, 1e13), ("rotasyon_hafta", 1, 26),
                                                        ("tekrar_gun", 1, 60)) if k in v)
            and isinstance(v.get("altin_elde", True), bool)
            and isinstance(v.get("koruma", {}), dict) and all(k in KORUMA_ESIK and num(x, -100, 100) for k, x in v.get("koruma", {}).items())
            and all(isinstance(x, dict) and isinstance(x.get("tarih"), str) and len(x["tarih"]) == 10
                    and isinstance(x.get("metin"), str) for x in (v.get("hatirlatmalar") or [])),
        # 22 Ara: kuralların son sınandığı tarih ve o günkü fonlama faizi — {"borsa_plani": {"tarih": "2026-12-22", "aofm": 39.0}}
        "kural_sinavlari": lambda v: isinstance(v, dict) and all(
            isinstance(x, dict) and isinstance(x.get("tarih"), str) and len(x["tarih"]) == 10
            and num(x.get("aofm"), 0, 200) for x in v.values()),
        # 30 Eki: piyasa takvimi (tatil / yarım gün, PPK tarihleri) ve USDT primi eşikleri
        "tatiller": lambda v: isinstance(v, list) and all(isinstance(x, dict) and isinstance(x.get("tarih"), str)
                                                          and len(x["tarih"]) == 10 and x.get("tur") in ("tam", "yarim") for x in v),
        "ppk_takvimi": lambda v: isinstance(v, list) and all(isinstance(x, str) and len(x) == 10 for x in v),
        # 31 Eki: fırsat radarı eşikleri ve kullanıcının kapattığı sinyaller
        "firsat_esikleri": lambda v: isinstance(v, dict) and all(num(x, -1000, 1000) for x in v.values()),
        "mevduat_gercek_teklif": lambda v: isinstance(v, dict) and num(v.get("oran"), 1, 100) and isinstance(v.get("tarih"), str)
                                           and len(v["tarih"]) == 10,   # 3 Kas: kullanıcının bankalarından alınan en iyi teklif
        "firsat_sustur": lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v),
        "usdt_prim_esik": lambda v: isinstance(v, dict) and all(num(v.get(n, 1), 0.1, 50) for n in ("uyari_pct", "artis_puan")),
        "verim_evds_kodu": lambda v: isinstance(v, str) and v.startswith("TP.") and len(v) < 60,   # 9 Eki: EVDS seri kodu elle
        # 7 Eki: pozisyon kuralları — {"YOT": {"giris_tarihi": "YYYY-AA-GG", "kiyas": "YLB", "kar_sarti_puan": 2,
        #        "kar_tarihi": "...", "zaman_duragi_tarihi": "...", "zarar_siniri_pct": -4}}
        # 19 Eki: isteğe bağlı "goreli_zarar_puan": -1 → kıyas fonun bu kadar puan gerisine düşerse çıkış (≤ 0 olmalı)
        "pozisyon_kurallari": lambda v: isinstance(v, dict) and all(
            isinstance(k, str) and isinstance(x, dict) and isinstance(x.get("giris_tarihi"), str) and len(x["giris_tarihi"]) == 10
            and isinstance(x.get("kiyas"), str) and all(num(x.get(n), -100, 100) for n in ("kar_sarti_puan", "zarar_siniri_pct"))
            and all(isinstance(x.get(n), str) and len(x[n]) == 10 for n in ("kar_tarihi", "zaman_duragi_tarihi"))
            and (x.get("baslangic_politika_faizi") is None or num(x.get("baslangic_politika_faizi"), 0, 100))
            and (x.get("giris_fiyati") is None or num(x.get("giris_fiyati"), 1e-9, 1e9))      # 7 Eki: bankadan teyitli
            and (x.get("goreli_zarar_puan") is None or num(x.get("goreli_zarar_puan"), -100, 0))   # 19 Eki
            for k, x in v.items()),
    }
    for alan, ok in kontroller.items():
        if alan in a and not ok(a[alan]):
            sorun.append(alan)
            a.pop(alan)
    HEALTH["ayarlar"] = ("OK" if not sorun else
                         f"UYARI: ayarlar.json geçersiz alan(lar): {', '.join(sorun)} — bu alanlar için varsayılan kullanıldı")
    return a, "ayarlar.json"

AYAR, AYAR_KAYNAK = ayarlari_yukle()
_FONLAR = AYAR.get("fonlar") or VARSAYILAN_FONLAR
FUNDS = list(_FONLAR)
CEPHANE = [k for k, v in _FONLAR.items() if v == "cephane"]
BORSA = [k for k, v in _FONLAR.items() if v == "borsa"]
TAHVIL = [k for k, v in _FONLAR.items() if v == "tahvil"]          # 7 Eki: tahvil fonları (YOT)
POZISYON_KURALLARI = AYAR.get("pozisyon_kurallari") or {}
LEVELS = {**LEVELS, **(AYAR.get("seviyeler") or {})}
POLITIKA_FAIZI = dict(AYAR.get("politika_faizi") or POLITIKA_FAIZI)
POLITIKA_MANUEL = dict(POLITIKA_FAIZI)   # 6 Ara: elle girilen değer; POLITIKA_FAIZI çalışmada TCMB tablosuyla güncellenir
STOPAJ_PP = AYAR.get("stopaj_ppf", STOPAJ_PP)
REEL_ALARM = AYAR.get("reel_alarm", REEL_ALARM)
REEL_ACIL = AYAR.get("reel_acil", REEL_ACIL)
TUFE_AYLIK_MANUEL = AYAR.get("tufe_aylik_manuel", TUFE_AYLIK_MANUEL)

# ---- PİYASA TAKVİMİ (30 Eki) ----------------------------------------------
# Borsa İstanbul pay piyasası tatilleri. 2026: BIST tatil tablosu; 2027 dini bayramlar: Diyanet takvimi.
# ayarlar.json → "tatiller": [{"tarih": "YYYY-AA-GG", "tur": "tam"|"yarim"}] ile eklenir/düzeltilir.
TATIL_VARSAYILAN = {
    "2026-01-01": "tam", "2026-03-19": "yarim", "2026-03-20": "tam", "2026-04-23": "tam", "2026-05-01": "tam",
    "2026-05-19": "tam", "2026-05-26": "yarim", "2026-05-27": "tam", "2026-05-28": "tam", "2026-05-29": "tam",
    "2026-07-15": "tam", "2026-10-28": "yarim", "2026-10-29": "tam",
    "2027-01-01": "tam", "2027-03-08": "yarim", "2027-03-09": "tam", "2027-03-10": "tam", "2027-03-11": "tam",
    "2027-04-23": "tam", "2027-05-17": "tam", "2027-05-18": "tam", "2027-05-19": "tam", "2027-07-15": "tam",
    "2027-08-30": "tam", "2027-10-28": "yarim", "2027-10-29": "tam"}
TATILLER = {**TATIL_VARSAYILAN, **{x["tarih"]: x["tur"] for x in (AYAR.get("tatiller") or [])}}
# 25 Ara: 2027'nin ikinci yarısı eklendi (tcmb.gov.tr/…/duyurular/takvim; ikinci kaynakla karşılaştırıldı) — liste haziranda bitiyordu
PPK_TAKVIMI = sorted(AYAR.get("ppk_takvimi") or ["2026-12-10", "2027-01-21", "2027-03-18", "2027-04-22", "2027-06-10",
                                                 "2027-07-22", "2027-09-16", "2027-10-21", "2027-12-16"])

def is_gunu(d):
    """Hafta içi ve tam gün tatil değil (yarım gün iş günü sayılır)."""
    return d.weekday() < 5 and TATILLER.get(d.strftime("%Y-%m-%d")) != "tam"

def onceki_is_gunu(d):
    d = d - timedelta(days=1)
    while not is_gunu(d):
        d -= timedelta(days=1)
    return d

def sonraki_is_gunu(d):
    d = d + timedelta(days=1)
    while not is_gunu(d):
        d += timedelta(days=1)
    return d

# 2 Ara: borsapy'nin bağımlılığı tradingview-screener PyPI'dan kaldırıldı (kurulum her çalışmada düştü).
# borsapy artık --no-deps kuruluyor; bu paket yoksa yerine "boş" bir modül konur ki borsapy açılabilsin.
# O paketi kullanan tek şey bp.scan'di; genişlik taraması aşağıda (breadth_scan) TradingView'a doğrudan soruyor.
try:
    import tradingview_screener  # noqa: F401
    TV_PAKET = True
except Exception:
    import sys as _sys, types as _types
    _tv = _types.ModuleType("tradingview_screener")
    class _TVYok:
        def __init__(self, *a, **k):
            raise ImportError("tradingview-screener kurulu değil (PyPI'dan kaldırıldı)")
    _tv.Query = _tv.col = _TVYok
    _sys.modules["tradingview_screener"] = _tv
    TV_PAKET = False
try:
    import borsapy as bp
    HEALTH["borsapy_import"] = "OK"
except Exception as e:
    bp = None
    HEALTH["borsapy_import"] = f"HATA: {e}"
try:
    import yfinance as yf
    HEALTH["yfinance_import"] = "OK"
except Exception as e:
    yf = None
    HEALTH["yfinance_import"] = f"HATA: {e}"

# ---- YARDIMCILAR ----------------------------------------------------------
def J(x):
    """Her şeyi JSON'a uygun hale getirir."""
    if x is None or isinstance(x, str):
        return x
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        x = float(x)
        return None if (math.isnan(x) or math.isinf(x)) else round(x, 4)
    if isinstance(x, (pd.Timestamp, datetime)):
        return x.isoformat()
    if isinstance(x, dict):
        return {str(k): J(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [J(v) for v in x]
    if isinstance(x, pd.Series):
        return J(x.to_dict())
    if isinstance(x, pd.DataFrame):
        return J(x.reset_index().to_dict(orient="records"))
    try:
        return str(x)
    except Exception:
        return None

def pct(a, b):
    try:
        return round((float(a) / float(b) - 1) * 100, 2)
    except Exception:
        return None

def to_dt_index(df):
    if not isinstance(df.index, pd.DatetimeIndex):
        for c in df.columns:
            if str(c).lower() in ("date", "tarih", "datetime", "timestamp", "time"):
                df = df.set_index(c)
                break
        df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df.sort_index()

def norm_ohlc(df):
    if df is None or len(df) == 0:
        raise ValueError("boş veri")
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns={c: str(c).capitalize() for c in df.columns
                            if str(c).lower() in ("open", "high", "low", "close", "volume")})
    if "Close" not in df.columns:
        raise ValueError(f"Close sütunu yok: {list(df.columns)[:8]}")
    return to_dt_index(df).dropna(subset=["Close"])

def rsi(close, p=14):
    if len(close) < p + 1:
        return None
    d = close.diff()
    g = d.clip(lower=0).ewm(alpha=1/p, min_periods=p, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1/p, min_periods=p, adjust=False).mean()
    return J((100 - 100 / (1 + g / l)).iloc[-1])

def atr(df, p=14):
    if not {"High", "Low"} <= set(df.columns) or len(df) < p + 1:
        return None
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"]-df["Low"], (df["High"]-pc).abs(), (df["Low"]-pc).abs()], axis=1).max(axis=1)
    return J(tr.ewm(alpha=1/p, adjust=False).mean().iloc[-1])

def _ny_simdi():
    """5 Kas: New York saati (yaz saati dahil). zoneinfo yoksa yaklaşık kural: Mart 2. pazar – Kasım 1. pazar UTC−4."""
    try:
        from zoneinfo import ZoneInfo
        return NOW.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        u = NOW.astimezone(timezone.utc)
        mart2 = 8 + (6 - date(u.year, 3, 8).weekday()) % 7          # Mart'ın 2. pazarı
        kas1 = 1 + (6 - date(u.year, 11, 1).weekday()) % 7          # Kasım'ın 1. pazarı
        yaz = date(u.year, 3, mart2) <= u.date() < date(u.year, 11, kas1)
        return u.astimezone(timezone(timedelta(hours=-4 if yaz else -5)))

def split_partial(df, bist=True, abd=False):
    if abd:     # 5 Kas (hata #29): ABD verisi seans içindeyse son bar kısmi (eskiden hep "tamamlanmış" sayılıyordu)
        ny = _ny_simdi()
        acik = ny.weekday() < 5 and (9, 30) <= (ny.hour, ny.minute) < (16, 0)
        partial = acik and df.index[-1].date() == ny.date()
        return (df.iloc[:-1] if partial else df), partial
    if not bist:
        return df, False
    open_now = NOW.weekday() < 5 and 10 <= NOW.hour and (NOW.hour < 18 or (NOW.hour == 18 and NOW.minute < 15))
    partial = df.index[-1].date() == NOW.date() and open_now
    return (df.iloc[:-1] if partial else df), partial

def summarize(df, src, with_ma=True, bist=True, abd=False):
    comp, partial = split_partial(df, bist, abd)
    c, cc = df["Close"], comp["Close"]
    out = {"kaynak": src, "son_bar_tarihi": df.index[-1].strftime("%Y-%m-%d"),
           "son_bar_kismi_mi": partial, "son_fiyat": J(c.iloc[-1]),
           "gunluk_degisim_pct": pct(c.iloc[-1], c.iloc[-2]) if len(c) > 1 else None,
           "rsi14_tamamlanmis": rsi(cc), "rsi14_anlik": rsi(c) if partial else None,
           "atr14": atr(comp),
           "52h_zirve_kapanis": J(c.tail(252).max()), "zirveden_pct": pct(c.iloc[-1], c.tail(252).max()),
           "haftalik_degisim_pct": pct(c.iloc[-1], c.iloc[-6]) if len(c) > 6 else None,
           "aylik_degisim_pct": pct(c.iloc[-1], c.iloc[-22]) if len(c) > 22 else None}
    if "Low" in df.columns:
        out["gun_ici_dusuk"], out["gun_ici_yuksek"] = J(df["Low"].iloc[-1]), J(df["High"].iloc[-1])
    if with_ma:
        out["hareketli_ortalamalar"] = {f"{k}{n}": J(v) for n in (5, 10, 20, 50, 100, 200) if len(cc) >= n
                                        for k, v in (("sma", cc.rolling(n).mean().iloc[-1]),
                                                     ("ema", cc.ewm(span=n, adjust=False).mean().iloc[-1]))}
        wk = cc.resample("W-FRI").last().dropna()
        if len(wk) >= 2:
            out["haftalik_kapanis"] = {"son_tamamlanan_hafta": J(wk.iloc[-2]), "bu_hafta_son": J(wk.iloc[-1])}
            # 24 Eki: son BİTMİŞ haftanın kapanışı. Eski seçim (son bar cuma mı?) pazartesi seans içinde
            # İKİ hafta önceki kapanışı veriyordu (tamamlanmış barlar cuma'da bitince wk[-2] bir önceki hafta).
            # Hafta bitti = cuması bugünden önce YA DA haftanın son işlem günü cuma (tamamlanmış bar).
            hft = [(per.end_time.date(), ser.index[-1].date(), float(ser.iloc[-1]))
                   for per, ser in cc.groupby(cc.index.to_period("W-FRI")) if len(ser)]
            bitmis = [i for i, (cuma, son_g, _) in enumerate(hft) if cuma < NOW.date() or son_g == cuma]
            if bitmis:
                i = bitmis[-1]
                out["haftalik_kapanis"]["son_biten_hafta"] = {
                    "hafta_sonu": hft[i][0].strftime("%Y-%m-%d"), "son_islem_gunu": hft[i][1].strftime("%Y-%m-%d"),
                    "k": J(hft[i][2]), "onceki_k": J(hft[i - 1][2]) if i >= 1 else None}
        if "Volume" in df.columns and df["Volume"].tail(20).sum() > 0:
            v20 = df["Volume"].tail(21).iloc[:-1].mean()
            out["hacim_orani_20g"] = J(df["Volume"].iloc[-1] / v20) if v20 else None
        out["son_5_kapanis"] = [{"t": d.strftime("%Y-%m-%d"), "k": J(v)} for d, v in c.tail(5).items()]
        # 30 Eki (kalibrasyon): gerçekleşen yıllık oynaklık (tamamlanmış günler, log getiri)
        _lr = np.log(cc / cc.shift(1)).dropna()
        out["oynaklik_yillik_pct"] = {f"{n}g": J(round(float(_lr.tail(n).std() * np.sqrt(252) * 100), 1))
                                      for n in (20, 60) if len(_lr) >= n}
        if "Volume" in df.columns:          # 17 Eki: panik dibi alarmı için son günlerin değişimi ve hacim oranı
            vol = df["Volume"]; v20 = vol.shift(1).rolling(20).mean(); deg = c.pct_change() * 100
            out["son_5_bar"] = [{"t": d.strftime("%Y-%m-%d"), "k": J(c[d]), "degisim_pct": J(round(deg[d], 2)) if pd.notna(deg[d]) else None,
                                 "hacim_orani": J(round(vol[d] / v20[d], 2)) if pd.notna(v20[d]) and v20[d] else None,
                                 "kismi": bool(partial and d == df.index[-1])} for d in c.tail(5).index]
            # 24 Eki: koruma kuralının "panik haftası" kontrolü için son 10 gün (aynı biçim)
            out["son_10_bar"] = [{"t": d.strftime("%Y-%m-%d"), "k": J(c[d]), "degisim_pct": J(round(deg[d], 2)) if pd.notna(deg[d]) else None,
                                  "hacim_orani": J(round(vol[d] / v20[d], 2)) if pd.notna(v20[d]) and v20[d] else None,
                                  "kismi": bool(partial and d == df.index[-1])} for d in c.tail(10).index]
    return out

def index_block(sym, with_ma=True):
    df = None
    if bp:
        df = safe(f"borsapy_endeks_{sym}", lambda: norm_ohlc(bp.Index(sym).history(period="1y")))
        if df is not None:
            _SERI[sym] = df
            return summarize(df, "borsapy", with_ma)
    ysym = YAHOO_INDEX.get(sym)
    if yf and ysym:
        df = safe(f"yahoo_yedek_{sym}", lambda: norm_ohlc(
            yf.download(ysym, period="400d", interval="1d", auto_adjust=False, progress=False)))
        if df is not None:
            _SERI[sym] = df
            return summarize(df, "yahoo (yedek)", with_ma)
    return {"hata": "veri alınamadı"}

# ---- MODÜLLER -------------------------------------------------------------
# ---- TEFAS DEVRE KESİCİ (12 Eki) --------------------------------------------
# 12 Eki: TEFAS yanıt vermedi; yedek fon çağrıları fon başına ~90 sn bekleyip 9 dk harcadı (birincil Fonoloji çalışıyordu).
# İkinci ağ hatasından sonra bu turdaki diğer TEFAS çağrıları hiç denenmez.
TEFAS_DURUM = {"hata": 0, "kapali": False, "neden": None, "tek_deneme": False}
_AG_HATASI = ("timed out", "timeout", "disconnected", "connecterror", "connection", "remote end closed", "reset by peer")

def tefas_cagri(fn):
    if TEFAS_DURUM["kapali"]:
        raise ValueError(f"TEFAS yanıt vermiyor — bu turda atlandı ({TEFAS_DURUM['neden']})")
    try:
        return fn()
    except Exception as e:
        m = f"{type(e).__name__}: {e}".lower()
        if any(k in m for k in _AG_HATASI):
            TEFAS_DURUM["hata"] += 1
            if TEFAS_DURUM["hata"] >= 2 and not TEFAS_DURUM["kapali"]:
                TEFAS_DURUM["kapali"], TEFAS_DURUM["neden"] = True, f"{type(e).__name__}: {str(e)[:60]}"
                HEALTH["tefas_devre"] = (f"NOT: TEFAS yanıt vermiyor ({TEFAS_DURUM['neden']}) — bu turdaki yedek TEFAS "
                                         f"çağrıları atlandı; birincil kaynak Fonoloji")
        raise

def fund_block(code):
    f = bp.Fund(code)
    h = None
    son_hata = None
    for per in ("3mo", "1mo"):
        try:
            h = tefas_cagri(lambda: f.history(period=per))
            if h is not None and len(h):
                break
        except Exception as e:
            son_hata = f"{type(e).__name__}: {str(e)[:60]}"
            continue
    if h is None or len(h) == 0:
        raise ValueError("fon geçmişi boş" + (f" ({son_hata})" if son_hata else ""))
    h = to_dt_index(h.copy())
    pc = next((c for c in h.columns if str(c).lower() in ("price", "fiyat", "close")), None)
    if pc is None:
        nums = [c for c in h.columns if pd.api.types.is_numeric_dtype(h[c])]
        pc = nums[0]
    s = pd.to_numeric(h[pc], errors="coerce").dropna()
    supheli = None
    s = s[s > 0]                         # TEFAS bazen günün fiyatını 0 yayınlıyor (24 Eyl DLY) → at
    if len(s) >= 2 and abs(s.iloc[-1] / s.iloc[-2] - 1) > 0.15:
        supheli = {"tarih": s.index[-1].strftime("%Y-%m-%d"), "degisim_pct": pct(s.iloc[-1], s.iloc[-2])}
        s = s.iloc[:-1]                  # tek günde %15+ sıçrama = veri hatası, son noktayı at
        HEALTH[f"fon_{code}_veri"] = f"UYARI: {code} son fiyatı şüpheli (%15+ günlük değişim), bir önceki gün kullanıldı"
    if s.empty:
        raise ValueError("geçerli fiyat yok")
    last_d = s.index[-1]
    past = s[s.index <= last_d - pd.Timedelta(days=30)]
    trend = {}
    for col, key in (("FundSize", "buyukluk"), ("Investors", "yatirimci")):
        try:
            if col not in h.columns:
                continue
            x = pd.to_numeric(h[col], errors="coerce").dropna()
            x = x[x > 0]
            if x.empty:
                trend[f"{key}_not"] = "veri boş"
                continue
            xp = x[x.index <= x.index[-1] - pd.Timedelta(days=30)]
            trend[f"{key}_son"] = J(x.iloc[-1])
            trend[f"{key}_30g_degisim_pct"] = pct(x.iloc[-1], xp.iloc[-1]) if len(xp) else None
        except Exception as ex:
            trend[f"{key}_hata"] = str(ex)[:80]
    out_trend = trend
    out = {"fiyat": J(s.iloc[-1]), "fiyat_tarihi": last_d.strftime("%Y-%m-%d"), "akis": out_trend,
           "gunluk_getiri_pct": pct(s.iloc[-1], s.iloc[-2]) if len(s) > 1 else None,
           "getiri_30g_pct": pct(s.iloc[-1], past.iloc[-1]) if len(past) else None,
           "getiri_90g_pct": _getiri_gun(s, 90)}
    if supheli:
        out["supheli_son"] = supheli     # 22 Ara: gerçek çöküş de olabilir → koruma kapısı bakar
    info = safe(f"fon_bilgi_{code}", lambda: tefas_cagri(lambda: f.info)) or {}
    keep = ("name", "fund_name", "title", "category", "category_rank", "daily_return",
            "buy_valor", "sell_valor", "risk", "risk_value", "fund_size", "investor_count")
    out["bilgi"] = J({k: v for k, v in info.items() if k in keep}) if isinstance(info, dict) else None
    out["yonetim_ucreti"] = J(safe(f"fon_ucret_{code}", lambda: tefas_cagri(lambda: f.management_fee)))
    return out

def breadth_and_foreign():
    comps = bp.Index("XU030").component_symbols
    if not comps:
        raise ValueError("BIST 30 bileşenleri boş")
    up = down = ld = lu = 0
    detail, foreign, fails = {}, {}, 0
    yab_hata = 0
    for s in comps:
        try:
            t = bp.Ticker(s)
            h = norm_ohlc(t.history(period="1ay"))
            chg = pct(h["Close"].iloc[-1], h["Close"].iloc[-2])
            detail[s] = chg
            up += chg > 0; down += chg < 0; ld += chg <= -9.5; lu += chg >= 9.5
            try:
                fr = t.fast_info["foreign_ratio"]
                if fr is not None:
                    foreign[s] = float(fr)
            except Exception:
                yab_hata += 1                       # 6 Eki: sayılır
        except Exception:
            fails += 1
    if fails > len(comps) / 2:
        raise ValueError(f"{fails}/{len(comps)} hisse alınamadı")
    n = len(detail)
    return {"kaynak": "borsapy", "hisse_sayisi": n, "yukselen": int(up), "dusen": int(down),
            "tabana_kilitli": int(ld), "tavana_kilitli": int(lu),
            "yukselen_orani_pct": round(up / n * 100, 1) if n else None,
            "alinamayan": fails, "detay": detail}, foreign

TV_TARAMA_URL = "https://scanner.tradingview.com/turkey/scan"

def _tv_gunluk_degisim(index_code):
    """2 Ara: TradingView'ın herkese açık tarama adresinden Borsa İstanbul hisselerinin bugünkü % değişimi,
    endeksin üyeleriyle süzülmüş olarak (pandas Series, indeks = hisse kodu)."""
    import requests
    uyeler = set(bp.Index(index_code).component_symbols)
    if not uyeler:
        raise ValueError(f"{index_code} üye listesi boş")
    govde = {"markets": ["turkey"], "symbols": {"query": {"types": []}, "tickers": []},
             "options": {"lang": "en"}, "columns": ["name", "change"],
             "filter": [{"left": "type", "operation": "in_range", "right": ["stock", "fund", "dr"]}],
             "sort": {"sortBy": "name", "sortOrder": "asc"}, "range": [0, 3000]}
    r = requests.post(TV_TARAMA_URL, json=govde, timeout=20,
                      headers={"User-Agent": _UA, "Origin": "https://www.tradingview.com",
                               "Referer": "https://www.tradingview.com/"})
    r.raise_for_status()
    out = {}
    for satir in (r.json() or {}).get("data") or []:
        s, d = str(satir.get("s", "")), satir.get("d") or []
        kod = s.split(":")[-1]
        if not s.startswith("BIST:") or kod not in uyeler or len(d) < 2:
            continue
        v = d[1]
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 50:
            out[kod] = float(v)
    return pd.Series(out, dtype=float)

def breadth_scan(index_code="XUTUM", min_rows=100):
    """Tek sorguda genişlik. XUTUM = ordu (tüm piyasa), XU030 = generaller.
    2 Ara: bp.scan'in dayandığı paket kaldırıldı → TradingView tarama adresine doğrudan soruluyor
    (borsapy'nin yaptığının aynısı: Türkiye piyasası, günlük değişim, endeks üyeleriyle süzme).
    Paket bir gün geri gelirse eski yol yedek olarak duruyor."""
    kaynak = f"TradingView tarama ({index_code})"
    try:
        ch = _tv_gunluk_degisim(index_code)
    except Exception as e:
        if not TV_PAKET:
            raise
        df = bp.scan(index_code, "change_percent > -100", limit=800)
        col = next((c for c in df.columns if "change" in str(c).lower()), None)
        if col is None:
            raise ValueError(f"doğrudan tarama: {str(e)[:120]}; borsapy scan: sütun yok") from None
        ch, kaynak = pd.to_numeric(df[col], errors="coerce").dropna(), f"borsapy scan ({index_code})"
    if len(ch) < min_rows:
        raise ValueError(f"tarama eksik: {len(ch)} hisse (en az {min_rows} bekleniyordu)")
    return {"kaynak": kaynak, "hisse_sayisi": int(len(ch)),
            "yukselen": int((ch > 0).sum()), "dusen": int((ch < 0).sum()),
            "tabana_kilitli": int((ch <= -9.5).sum()), "tavana_kilitli": int((ch >= 9.5).sum()),
            "yukselen_orani_pct": round(float((ch > 0).mean() * 100), 1),
            "medyan_degisim_pct": round(float(ch.median()), 2)}


def foreign_ratios_toplu():
    """15 Eki: İş Yatırım hisse tarama ekranından TEK istekle bütün hisselerin yabancı oranı.
    Eski yöntem (30 hisseyi tek tek sormak) yavaşladı: 8 dk sürdü, son günlerde 150 sn'de 3-18/30 hisse."""
    comps = set(bp.Index("XU030").component_symbols)
    sc = bp.Screener()
    sc.add_filter("foreign_ratio", min=0, max=100)
    df = sc.run()
    col = "criteria_40" if "criteria_40" in df.columns else None     # İş Yatırım kriter 40 = Cari Yabancı Oranı (%)
    if col is None:
        raise ValueError(f"tarama sonucunda yabancı oranı sütunu yok ({list(df.columns)[:6]})")
    out = {}
    for sym, v in zip(df["symbol"], df[col]):
        if sym in comps and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100:
            out[sym] = float(v)
    if len(out) < len(comps) / 2:
        raise ValueError(f"toplu tarama: BIST 30'un {len(out)}/{len(comps)} hissesi geldi")
    return out

def foreign_ratios():
    import time
    comps = bp.Index("XU030").component_symbols
    out, fails = {}, 0
    t0, sinir = time.time(), float(os.environ.get("RADAR_YABANCI_SURE_SN") or 150)   # 12 Eki: 8 dk sürmüştü
    for sym in comps:
        if time.time() - t0 > sinir:
            HEALTH["yabanci_orani_kismi"] = (f"NOT: yabancı oranı kaynağı yavaş — {sinir:.0f} sn sınırında "
                                             f"{len(out)}/{len(comps)} hisse alındı")
            break
        try:
            fr = bp.Ticker(sym).fast_info["foreign_ratio"]
            if fr is not None:
                out[sym] = float(fr)
        except Exception:
            fails += 1
        time.sleep(0.4)   # kaynağı yormamak için
    if len(out) < len(comps) / 2:
        raise ValueError(f"yabancı oranı: {len(out)}/{len(comps)} hisse alınabildi ({fails} hata)")
    return out


def breadth_yahoo():
    with open(TICKERS_FILE, encoding="utf-8") as f:
        ts = [t.strip() for t in f if t.strip() and not t.startswith("#")]
    df = yf.download(ts, period="10d", interval="1d", auto_adjust=False, progress=False, group_by="ticker")
    up = down = ld = 0; det = {}
    alinamayan = 0
    for t in ts:
        try:
            c = df[t]["Close"].dropna(); ch = pct(c.iloc[-1], c.iloc[-2])
            det[t] = ch; up += ch > 0; down += ch < 0; ld += ch <= -9.5
        except Exception:
            alinamayan += 1
    n = len(det)
    return {"kaynak": "yahoo (yedek)", "hisse_sayisi": n, "yukselen": int(up), "dusen": int(down),
            "tabana_kilitli": int(ld), "yukselen_orani_pct": round(up / n * 100, 1) if n else None}

def foreign_trend(today):
    hist = {}
    if os.path.exists(YAB_HIST):
        try:
            hist = json.load(open(YAB_HIST, encoding="utf-8"))
        except Exception:
            hist = {}
    key = NOW.strftime("%Y-%m-%d")
    hist[key] = today
    hist = dict(sorted(hist.items())[-40:])
    os.makedirs("output", exist_ok=True)
    json.dump(hist, open(YAB_HIST, "w", encoding="utf-8"), ensure_ascii=False)
    dates = sorted(hist)
    def avg(d):
        v = list(hist[d].values()); return sum(v) / len(v) if v else None
    res = {"bugun_ort_yabanci_orani": J(avg(key)), "gecmis_gun_sayisi": len(dates)}
    old = [d for d in dates if d <= (NOW - timedelta(days=7)).strftime("%Y-%m-%d")]
    if old:
        common = set(hist[key]) & set(hist[old[-1]])
        # 12 Eki: kısmi veri gelebilir → değişim sadece iki günde de olan hisselerle (ortak küme) hesaplanır
        a = sum(hist[key][x] for x in common) / len(common) if common else None
        b = sum(hist[old[-1]][x] for x in common) / len(common) if common else None
        res["1hafta_degisim_puan"] = J(a - b) if a is not None and b is not None else None
        res["karsilastirilan_hisse"] = len(common)
        ch = {s: round(hist[key][s] - hist[old[-1]][s], 2) for s in common}
        res["en_cok_artan"] = dict(sorted(ch.items(), key=lambda x: -x[1])[:5])
        res["en_cok_azalan"] = dict(sorted(ch.items(), key=lambda x: x[1])[:5])
    else:
        res["not"] = "1 haftalık geçmiş birikiyor"
    return res

# ---- 6 Ara: veri kaynakları kademe 1–2 (kullanıcı onayı) ---------------------------------------------------------
# (a) Politika faizi TCMB'nin "1 Hafta Repo" tablosundan otomatik. borsapy.TCMB() tablonun İLK satırını alıyordu;
#     tablo eskiden yeniye sıralı → 2010'un %7'si (bu yüzden kullanılmıyordu). Burada en YENİ tarihli satır alınır.
#     Tablo yalnız DEĞİŞİKLİKLERİ yazar: "sabit tutma" kararında yeni satır yok → PPK'dan 2 iş günü sonra satır yoksa
#     faiz sabit kabul edilir (NOT). Sayfa okunamazsa elle girilen değer (ayarlar.json) kullanılır, eski UYARI sürer.
TCMB_REPO_URL = ("https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Temel+Faaliyetler/"
                 "Para+Politikasi/Merkez+Bankasi+Faiz+Oranlari/1+Hafta+Repo")
POLITIKA_BEKLE_IS_GUNU, POLITIKA_NOT_IS_GUNU = 2, 5

def safe_not(name, fn, ek=""):
    """safe() gibi; ama başarısızlık bildirim (Issue) açmaz → NOT. Destekleyici/ikinci kaynaklar için."""
    r = safe(name, fn)
    if r is None and str(HEALTH.get(name, "")).startswith("HATA"):
        HEALTH[name] = "NOT: " + HEALTH[name][6:] + (f" — {ek}" if ek else "")
    return r

def _tr_sayi(t):
    """'38,00' → 38.0 · '-29.066' → -29066.0 · '(1.234,5)' → -1234.5 · '-' → None."""
    t = str(t).strip().replace("\xa0", "").replace("%", "").replace(" ", "")
    if not t or t in ("-", "−", "–", "—"):
        return None
    neg = t[0] in "-−–" or (t.startswith("(") and t.endswith(")"))
    t = t.strip("()-−–+")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v

def _tr_tarih(t):
    t = str(t).strip()
    for f in ("%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None

def tcmb_repo_tablosu(html):
    """TCMB '1 Hafta Repo' sayfası: Tarih | Borç Alma | Borç Verme. Dönüş: [(tarih, oran)] eskiden yeniye."""
    from bs4 import BeautifulSoup
    satir = []
    for tr in BeautifulSoup(html, "html.parser").find_all("tr"):
        td = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
        if len(td) < 2:
            continue
        d = _tr_tarih(td[0])
        if not d:
            continue
        v = next((x for x in reversed([_tr_sayi(c) for c in td[1:]]) if x is not None), None)   # borç verme sütunu
        if v is not None and 1 <= v <= 100:
            satir.append((d, v))
    return sorted(satir)

def politika_tcmb():
    import requests
    r = requests.get(TCMB_REPO_URL, timeout=(10, 25), headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    satir = tcmb_repo_tablosu(r.text)
    if len(satir) < 3:
        raise ValueError(f"TCMB repo tablosu okunamadı ({len(satir)} satır, sayfa {len(r.text)} karakter)")
    d, v = satir[-1]
    if not 5 <= v <= 80:
        raise ValueError(f"makul olmayan politika faizi {v} ({d})")
    return {"oran": v, "yururluk": d.strftime("%Y-%m-%d"), "satir": len(satir), "kaynak": "TCMB 1 hafta repo tablosu",
            "onceki": {"oran": satir[-2][1], "yururluk": satir[-2][0].strftime("%Y-%m-%d")}}

def politika_karar(manuel, oto, ppk_takvimi, bugun, bekle=POLITIKA_BEKLE_IS_GUNU, not_gun=POLITIKA_NOT_IS_GUNU):
    """Saf hesap (dosya/ağ yok). manuel: {oran, karar_tarihi, sonraki_ppk}; oto: politika_tcmb() ya da None.
    Dönüş: (seçilen kayıt, [(seviye, mesaj)]). Daha yeni tarihli kayıt kazanır (eşitse TCMB)."""
    bs, notlar = bugun.strftime("%Y-%m-%d"), []
    takvim = sorted(ppk_takvimi or [])
    sec = {"oran": manuel.get("oran"), "karar_tarihi": manuel.get("karar_tarihi"), "sonraki_ppk": manuel.get("sonraki_ppk"),
           "kaynak": "MANUEL (ayarlar.json)"}
    if oto and oto.get("yururluk") and oto["yururluk"] >= str(manuel.get("karar_tarihi") or ""):
        sec.update({"oran": oto["oran"], "karar_tarihi": oto["yururluk"], "kaynak": f"OTOMATİK ({oto.get('kaynak', 'TCMB')})",
                    "sonraki_ppk": next((p for p in takvim if p >= oto["yururluk"]), manuel.get("sonraki_ppk"))})
        if oto["oran"] != manuel.get("oran"):
            notlar.append(("NOT", f"Politika faizi TCMB'den otomatik alındı: %{oto['oran']:g} ({oto['yururluk']} yürürlük); "
                                  f"ayarlar.json'daki %{manuel.get('oran'):g} eski — elle güncellemen gerekmiyor"))
        if oto["yururluk"] > bs:
            notlar.append(("NOT", f"Yeni politika faizi %{oto['oran']:g} {oto['yururluk']} tarihinden itibaren geçerli"))
    p = sec.get("sonraki_ppk")
    if p and p < bs:
        try:
            p_d = datetime.strptime(p, "%Y-%m-%d").date()
        except ValueError:
            return sec, notlar + [("UYARI", f"sonraki_ppk tarihi okunamadı ({p}) — format YYYY-AA-GG olmalı")]
        gecen = sum(1 for i in range(1, (bugun - p_d).days + 1) if is_gunu(p_d + timedelta(days=i)))
        if oto is None:
            notlar.append(("UYARI", f"{p} PPK geçti; TCMB faiz tablosu okunamadı → ayarlar.json politika_faizi güncellenmeli."))
        elif gecen >= bekle:
            sec.update({"karar_tarihi": p, "kaynak": sec["kaynak"] + " + sabit tutma varsayımı",
                        "sonraki_ppk": next((x for x in takvim if x > p), None)})
            if gecen <= not_gun:
                notlar.append(("NOT", f"{p} PPK sonrası TCMB tablosunda yeni satır yok → faiz %{sec['oran']:g}'da SABİT "
                                      "tutulmuş kabul edildi (haberle teyit et)"))
        else:
            notlar.append(("NOT", f"{p} PPK kararı TCMB tablosuna henüz yansımadı; {bekle} iş günü beklenir"))
    return sec, notlar

def politika_guncelle():
    """Çalışmanın başında: TCMB tablosunu okur, POLITIKA_FAIZI'ni (yerinde) günceller — aşağıdaki her hesap bunu kullanır."""
    oto = safe_not("politika_tcmb", politika_tcmb, "elle girilen politika faizi kullanılıyor")
    sec, notlar = politika_karar(POLITIKA_MANUEL, oto, PPK_TAKVIMI, NOW.date())
    POLITIKA_FAIZI.clear()
    POLITIKA_FAIZI.update(sec)
    for seviye, mesaj in notlar:
        anahtar = "politika_faizi_guncelle" if seviye == "UYARI" else "politika_faizi_oto"
        HEALTH[anahtar] = (HEALTH[anahtar] + " | " if anahtar in HEALTH else f"{seviye}: ") + mesaj
    return {"secilen": dict(sec), "tcmb": oto, "manuel": dict(POLITIKA_MANUEL), "notlar": [m for _, m in notlar]}

def aofm_yedek(yeni, onceki, bugun, azami_gun=7):
    """17 Ara: AOFM bu turda alınamadıysa önceki iyi değer (veri tarihi en çok azami_gun eski). Saf hesap.
    Dönüş: (kullanılacak sözlük, önceki mi)."""
    if isinstance(yeni, dict) and yeni.get("oran") is not None:
        return yeni, False
    if isinstance(onceki, dict) and onceki.get("oran") is not None and onceki.get("tarih"):
        try:
            yas = (datetime.strptime(bugun, "%Y-%m-%d") - datetime.strptime(onceki["tarih"], "%Y-%m-%d")).days
        except Exception:
            yas = None
        if yas is not None and 0 <= yas <= azami_gun:
            return {**{k: v for k, v in onceki.items() if k not in ("onceki_veri", "son_deneme_hata")},
                    "onceki_veri": True, "son_deneme_hata": (yeni or {}).get("hata") if isinstance(yeni, dict) else None}, True
    return yeni, False

def tcmb_block():
    """Politika faizi: politika_guncelle() (TCMB tablosu, yoksa ayarlar.json) + EVDS AOFM."""
    out = {"politika_faizi": dict(POLITIKA_FAIZI)}
    try:
        if POLITIKA_FAIZI.get("sonraki_ppk"):
            out["ppk_kalan_gun"] = (datetime.strptime(POLITIKA_FAIZI["sonraki_ppk"], "%Y-%m-%d").date() - NOW.date()).days
    except Exception as e:
        HEALTH["politika_faizi_tarih"] = f"UYARI: sonraki_ppk tarihi okunamadı ({str(e)[:60]}) — format YYYY-AA-GG olmalı"
    if not os.environ.get("EVDS_API_KEY"):
        out["aofm"] = {"not": "EVDS_API_KEY tanımlı değil — fiili fonlama maliyeti alınmıyor"}
        return out
    def _aofm():
        ev = evds_cagir(bp.evds_series, "TP.APIFON4", period="3mo", frequency="daily")   # frekans açıkça (22 Eyl dersi)
        df = ev.to_frame() if isinstance(ev, pd.Series) else ev
        df = to_dt_index(df.copy())
        num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        s_ = df[num[0]].dropna()
        val = float(s_.iloc[-1])
        if not 15 <= val <= 70:
            raise ValueError(f"makul olmayan değer {val}")
        prev30 = s_[s_.index <= s_.index[-1] - pd.Timedelta(days=30)]
        return {"oran": round(val, 2), "tarih": s_.index[-1].strftime("%Y-%m-%d"),
                "30g_once": round(float(prev30.iloc[-1]), 2) if len(prev30) else None,
                "kaynak": "TCMB EVDS (TP.APIFON4)"}
    out["aofm"] = safe("evds_aofm", _aofm) or {"hata": "alınamadı"}
    return out


KESIF_FILE = "output/evds_kesif.json"
KESIF_TERIMLER = {
    "yabanci_hisse_islemleri": "yurt dışı yerleşiklerin hisse senedi",
    "yabanci_menkul_kiymet": "yurt dışı yerleşikler menkul kıymet",
    "rezerv": "rezerv varlıklar",
    "brut_rezerv": "brüt rezerv",
    "piyasa_katilimcilari_anketi": "piyasa katılımcıları anketi",
    "beklenti_enflasyon": "12 ay sonrası TÜFE beklentisi",
    "beklenti_kur": "12 ay sonrası döviz kuru beklentisi",
    "mevduat_faizi": "mevduat faiz oranları",
    "tufe": "tüketici fiyat endeksi",
}

def evds_kesif():
    """Bir kerelik: EVDS'de arama yapıp seri kodlarını dosyaya yazar. Dosya varsa çalışmaz.
    Tekrar çalıştırmak için depodan output/evds_kesif.json silinir."""
    if os.path.exists(KESIF_FILE):
        return "zaten var"
    out = {"zaman": NOW.strftime("%Y-%m-%d %H:%M")}
    for ad, terim in KESIF_TERIMLER.items():
        try:
            df = evds_cagir(bp.evds_search, terim)
            out[ad] = {"terim": terim, "sonuc": J(df.head(20)) if hasattr(df, "head") else J(df)}
        except Exception as e:
            out[ad] = {"terim": terim, "hata": f"{type(e).__name__}: {str(e)[:150]}"}
    os.makedirs("output", exist_ok=True)
    json.dump(out, open(KESIF_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return "yazıldı"


KESIF2_FILE = "output/evds_kesif2.json"
KESIF2_GRUPLAR = {                      # 1. keşifte bulunan grupların içini aç
    "yabanci_portfoy": "bie_mknethar",
    "mevduat_faizi_akim": "bie_mt100h",
    "tufe_2025": "bie_tukfiy2025",
}
KESIF2_TERIMLER = {                     # 1. keşifte bulunamayanlar, farklı kelimelerle
    "haftalik_rezerv": "haftalık rezerv",
    "brut_doviz_rezervi": "brüt döviz rezervleri",
    "uluslararasi_rezervler": "uluslararası rezervler",
    "katilimci": "piyasa katılımcıları",
    "beklenti_anketi": "beklenti anketi",
    "enflasyon_beklentisi": "enflasyon beklentisi",
    "kur_beklentisi": "döviz kuru beklentisi",
}

def evds_kesif2():
    """2. keşif, bir kerelik. Dosya varsa çalışmaz."""
    if os.path.exists(KESIF2_FILE):
        return "zaten var"
    e = bp.EVDS()
    out = {"zaman": NOW.strftime("%Y-%m-%d %H:%M")}
    for ad, grup in KESIF2_GRUPLAR.items():
        try:
            out["grup_" + ad] = {"grup": grup, "seriler": J(e.series_in_group(grup).head(80))}
        except Exception as ex:
            out["grup_" + ad] = {"grup": grup, "hata": f"{type(ex).__name__}: {str(ex)[:150]}"}
    for ad, terim in KESIF2_TERIMLER.items():
        try:
            out["ara_" + ad] = {"terim": terim, "sonuc": J(evds_cagir(bp.evds_search, terim).head(25))}
        except Exception as ex:
            out["ara_" + ad] = {"terim": terim, "hata": f"{type(ex).__name__}: {str(ex)[:150]}"}
    try:
        dg = e.datagroups()
        mask = dg.astype(str).apply(
            lambda r: r.str.contains("Katılımcı|Beklenti|Rezerv", case=False, regex=True)).any(axis=1)
        out["veri_gruplari_filtre"] = J(dg[mask].head(80))
    except Exception as ex:
        out["veri_gruplari_filtre"] = {"hata": f"{type(ex).__name__}: {str(ex)[:150]}"}
    os.makedirs("output", exist_ok=True)
    json.dump(out, open(KESIF2_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return "yazıldı"


EVDS_SERILER = {   # 22 Eyl keşfiyle doğrulandı — (kod, frekans). Frekans AÇIKÇA verilir:
    # verilmezse borsapy haftalık serileri aylık ortalamaya çeviriyor (22 Eyl hatası).
    "yabanci_hisse_net_haftalik": ("TP.MKNETHAR.M7", "weekly"),
    "yabanci_dibs_net_haftalik": ("TP.MKNETHAR.M8", "weekly"),
    "mevduat_tl_1ay": ("TP.TRY.MT01", "weekly"),
    "mevduat_tl_3ay": ("TP.TRY.MT02", "weekly"),
    "tufe_endeks": ("TP.TUKFIY2025.GENEL", "monthly"),
    "pka_12ay_enflasyon": ("TP.ENFBEK.PKA12ENF", "monthly"),
    "brut_doviz_rezerv": ("TP.AB.N07", "weekly"),
    "net_uluslararasi_rezerv": ("TP.AB.N06", "weekly"),
    # 6 Ara (e): yurt içi yerleşiklerin döviz mevduatı (milyon $, haftalık; endeks24 kaynak gösterimi) ve TCMB resmi kuru
    "dth_yurtici": ("TP.HPBITABLO4.2", "weekly"),
    "usd_tcmb": ("TP.DK.USD.S.YTL", "daily"),
}
EVDS_DENEME = {"dth_yurtici", "usd_tcmb"}        # 6 Ara: yeni seriler — kod/birim teyit edilene kadar hata bildirim açmaz
EVDS_ESKI_ESIK = {"haftalik": 21, "aylik": 70}   # bu kadar gün yeni veri yoksa uyarı
DTH_ARALIK_MN_USD = (50_000, 600_000)            # makullük: yurt içi yerleşik DTH (milyon $)

# ---- 19 Ara: EVDS DEVRE KESİCİ ----
# 18 Ara 18:52: GitHub sunucusu EVDS'ye bağlanamadı; her seri SSL zaman aşımında ~1–2 dk bekledi → 25 dk süre
# bütçesi EVDS'de bitti, gram altın geçmişi ve tahvil analizi atlandı (gram canlı fiyat boş kaldı).
# Art arda EVDS_KESICI_ESIK bağlantı hatasından sonra bu turdaki diğer EVDS çağrıları hemen atlanır
# (hata yine kaydedilir, önceki veri evds_birlestir/aofm_yedek ile korunur).
EVDS_KESICI = {"ardisik": 0, "acik": False, "atlanan": 0}
EVDS_KESICI_ESIK = 2

def baglanti_hatasi_mi(ex):
    m = f"{type(ex).__name__}: {ex}".lower()
    return any(x in m for x in ("timed out", "timeout", "handshake", "connectionerror", "max retries",
                                "network is unreachable", "connection reset", "connection refused"))

def evds_cagir(fn, *a, **k):
    """bp.evds_series / bp.evds_search çağrısı, devre kesiciyle."""
    if EVDS_KESICI["acik"]:
        EVDS_KESICI["atlanan"] += 1
        raise ConnectionError("EVDS devre kesici açık — bu turda EVDS'ye ulaşılamadı, deneme atlandı")
    try:
        sonuc = fn(*a, **k)
    except Exception as ex:
        if baglanti_hatasi_mi(ex):
            EVDS_KESICI["ardisik"] += 1
            if EVDS_KESICI["ardisik"] >= EVDS_KESICI_ESIK and not EVDS_KESICI["acik"]:
                EVDS_KESICI["acik"] = True
                HEALTH["evds_devre_kesici"] = (f"NOT: EVDS'ye art arda {EVDS_KESICI['ardisik']} kez bağlanılamadı → "
                                               f"bu turdaki diğer EVDS çağrıları atlandı (önceki veri korunur, süre bütçesi korunur)")
        raise
    EVDS_KESICI["ardisik"] = 0
    return sonuc

def _evds_frame(code, yil=2, freq=None):
    start = (NOW - timedelta(days=365 * yil)).strftime("%Y-%m-%d")
    df = evds_cagir(bp.evds_series, code, start=start, frequency=freq) if freq else evds_cagir(bp.evds_series, code, start=start)
    df = df.to_frame() if isinstance(df, pd.Series) else df
    df = to_dt_index(df.copy())
    num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not num:
        raise ValueError(f"{code}: sayısal sütun yok {list(df.columns)[:5]}")
    ser = df[num[0]].dropna()
    if ser.empty:
        raise ValueError(f"{code}: boş seri")
    return ser

def _ozet(ser, n=6):
    return {"son": J(ser.iloc[-1]), "tarih": ser.index[-1].strftime("%Y-%m-%d"),
            "onceki": J(ser.iloc[-2]) if len(ser) > 1 else None,
            "veri_yasi_gun": (NOW.date() - ser.index[-1].date()).days,
            "son_gozlemler": [{"t": d.strftime("%Y-%m-%d"), "v": J(v)} for d, v in ser.tail(n).items()]}

def pka_faiz_beklentisi():
    """Piyasa katılımcılarının politika faizi beklentisi (grup içinden adla; seçimi doğrulama için yazar)."""
    e = bp.EVDS()
    adaylar = []
    for grp in ("bie_pkauo", "bie_urbek"):
        try:
            df = e.series_in_group(grp)
        except Exception as ex:
            adaylar.append(f"[{grp} alınamadı: {type(ex).__name__}]")
            continue
        nc = next(c for c in df.columns if str(c).upper() == "SERIE_NAME")
        cc = next(c for c in df.columns if str(c).upper() == "SERIE_CODE")
        fz = df[df[nc].astype(str).str.contains("politika faiz|repo", case=False, regex=True)]
        adaylar += [f"{r[cc]} | {r[nc]}" for _, r in fz.head(12).iterrows()]
        sec = fz[fz[nc].astype(str).str.contains("12 ay|yıl sonu|yil sonu", case=False, regex=True)]
        if len(sec):
            row = sec.iloc[0]
            ser = _evds_frame(row[cc], freq="monthly")
            return {"kod": row[cc], "ad": row[nc], **_ozet(ser), "adaylar": adaylar}
    raise ValueError("politika faizi beklentisi bulunamadı; adaylar: " + "; ".join(adaylar[:8]))

def pka_kur_beklentisi():
    """Kur beklentisi serisini grup içinden adla bulur; seçimi ve adayları yazar (doğrulama için)."""
    e = bp.EVDS()
    adaylar_tum = []
    for grp in ("bie_pkauo", "bie_urbek"):
        try:
            df = e.series_in_group(grp)
        except Exception as ex:
            adaylar_tum.append(f"[{grp} alınamadı: {type(ex).__name__}]")
            continue
        nc = next(c for c in df.columns if str(c).upper() == "SERIE_NAME")
        cc = next(c for c in df.columns if str(c).upper() == "SERIE_CODE")
        kur = df[df[nc].astype(str).str.contains("kur|dolar|USD", case=False, regex=True)]
        adaylar_tum += [f"{r[cc]} | {r[nc]}" for _, r in kur.head(12).iterrows()]
        sec = kur[kur[nc].astype(str).str.contains("12 ay", case=False)]
        if len(sec):
            row = sec.iloc[0]
            ser = _evds_frame(row[cc], freq="monthly")
            return {"kod": row[cc], "ad": row[nc], "grup": grp, **_ozet(ser), "adaylar": adaylar_tum}
    raise ValueError("12 ay kur beklentisi bulunamadı; adaylar: " + "; ".join(adaylar_tum[:8]))

def evds_birlestir(yeni, onceki):
    """14 Ara: bu turda alınamayan (hata) seriler için önceki çalışmanın iyi verisi korunur.
    Saf hesap. Dönüş: (birleşik sözlük, korunan seri adları)."""
    yeni = dict(yeni or {})
    onceki = onceki if isinstance(onceki, dict) else {}
    korunan = []
    for ad, v in list(yeni.items()):
        eski = onceki.get(ad)
        if isinstance(v, dict) and v.get("hata") and isinstance(eski, dict) and not eski.get("hata"):
            yeni[ad] = {**{k: x for k, x in eski.items() if k not in ("onceki_veri", "son_deneme_hata")},
                        "onceki_veri": True, "son_deneme_hata": v.get("hata")}
            korunan.append(ad)
    return yeni, korunan

def evds_resmi():
    out = {}
    for ad, (code, freq) in EVDS_SERILER.items():
        if ad in EVDS_DENEME:
            ser = safe_not(f"evds_{ad}", lambda code=code, freq=freq: _evds_frame(code, freq=freq), "yeni seri (gösterge)")
        else:
            ser = safe(f"evds_{ad}", lambda code=code, freq=freq: _evds_frame(code, freq=freq))
        if ser is None:
            out[ad] = {"kod": code, "hata": "alınamadı"}
            continue
        o = {"kod": code, **_ozet(ser)}
        if ad == "dth_yurtici":
            son = float(ser.iloc[-1])
            if not DTH_ARALIK_MN_USD[0] <= son <= DTH_ARALIK_MN_USD[1]:
                HEALTH["evds_dth_birim"] = (f"NOT: DTH serisi ({code}) beklenen aralıkta değil ({son:,.0f}; milyon $ bekleniyordu) "
                                            "— gösterge kullanılmadı")
                out[ad] = {**o, "birim_supheli": True}
                continue
            o["son_mlr_usd"] = round(son / 1000, 1)
            if len(ser) >= 5:
                o["4hafta_degisim_mlr_usd"] = round((son - float(ser.iloc[-5])) / 1000, 1)
                o["4hafta_degisim_pct"] = pct(ser.iloc[-1], ser.iloc[-5])
        if ad == "tufe_endeks" and len(ser) >= 13:
            o["aylik_pct"] = pct(ser.iloc[-1], ser.iloc[-2])
            o["yillik_pct"] = pct(ser.iloc[-1], ser.iloc[-13])
            o["uc_aylik_pct"] = pct(ser.iloc[-1], ser.iloc[-4])        # 6 Ara: mevsimsellikten arınmış reel ölçü için
        if "rezerv" in ad and len(ser) >= 5:
            o["4hafta_degisim_pct"] = pct(ser.iloc[-1], ser.iloc[-5])
        if ad.startswith("yabanci_"):
            o["son_4_hafta_toplam"] = J(ser.tail(4).sum())
        esik = EVDS_ESKI_ESIK["aylik"] if ad in ("tufe_endeks", "pka_12ay_enflasyon") else EVDS_ESKI_ESIK["haftalik"]
        if o["veri_yasi_gun"] > esik:
            HEALTH[f"evds_{ad}"] = (("NOT" if ad in EVDS_DENEME else "UYARI")
                                    + f": son veri {o['veri_yasi_gun']} gün önce ({code}) — seri güncellenmiyor olabilir")
        out[ad] = o
    out["pka_kur_beklentisi"] = safe("evds_pka_kur", pka_kur_beklentisi) or {"hata": "alınamadı"}
    out["pka_faiz_beklentisi"] = safe("evds_pka_faiz", pka_faiz_beklentisi) or {"hata": "alınamadı"}
    return out


# ---- RAKİP FON TARAMASI (28 Eyl) -------------------------------------------
TASFIYE_KURUCULAR = AYAR.get("tasfiye_kurucular") or ["TERA", "PUSULA", "HEDEF", "ATLAS", "A1 CAPITAL", "A1 PORTFOY", "PARDUS", "BULLS"]
# ---- 6 Ara (e): swap hariç net rezerv + döviz mevduatı (DTH) — GÖSTERGE, tetik değil -----------------------------------
# Swap stoku: TCMB'nin haftalık "Uluslararası Rezervler ve Döviz Likiditesi" tablosu (RT<cuma>TR.pdf), Bölüm II-2
# "forward ve futures … (swapların vadeli bacağı dahil) açık pozisyon" toplamı (milyon $). Net rezerv: EVDS TP.AB.N06
# (bin TL) ÷ TCMB kuru. Sonuç = net rezerv − swap. Haber ajanslarının "swap hariç net rezerv"inden farklı tanımla
# hesaplanır (seviyesi kıyaslanmaz, YÖNÜ izlenir). Eşik sınamasından geçmediği için TL stresi kararını değiştirmez.
RT_URL = "https://www.tcmb.gov.tr/wps/wcm/connect/cc755e33-b5c0-4632-bfe4-2434d35da011/RT{t}TR.pdf?MOD=AJPERES"
REZERV_GECMIS_FILE = "output/rezerv_gecmis.json"
REZERV_TANI_FILE = "output/rezerv_tani.json"
_RT_SAYI = r"[-−–]?\(?\d{1,3}(?:\.\d{3})+(?:,\d+)?\)?|[-−–]?\d+(?:,\d+)?"

def rt_metin_coz(metin):
    """Saf hesap: RT tablosunun düz metninden (milyon $) resmi rezerv toplamı ve forward/swap açık pozisyonu.
    9 Ara (gerçek tablonun metniyle): PDF'ten çıkan metinde etiketler ve sayılar karışık sırada; ilk sürüm 'forward'
    kelimesinden sonraki ilk dörtlüyü alıyordu → I. bölümdeki 'nakit ve mevduatlar' satırını (42.727 = 1.782 + 0 + 40.945)
    swap sandı. Doğru satır: II. bölümün (önceden belirlenmiş net çıkışlar) içindeki İLK 'Açık pozisyonlar (-)' satırı
    (bölüm sırası: 1 krediler, 2 forward/future, 3 diğer). Toplam = 3 vade diliminin toplamı değilse okunmuş sayılmaz."""
    t = re.sub(r"[ \t\u00a0]+", " ", str(metin))
    out = {}
    rt = re.search(r"\b(\d{2})\.(\d{2})\.(20\d{2})\b", t)
    if rt:
        out["referans_tarihi"] = f"{rt.group(3)}-{rt.group(2)}-{rt.group(1)}"
    m = re.search(r"resm[iî] rezerv varl[ıi]klar[ıi]", t, re.I)
    if m:
        aday = [x for x in (_tr_sayi(v) for v in re.findall(_RT_SAYI, t[m.end(): m.end() + 400])) if x is not None]
        aday = [abs(x) for x in aday if 20_000 <= abs(x) <= 400_000]
        if aday:
            out["rezerv_toplam_mn_usd"] = aday[0]
    if "rezerv_toplam_mn_usd" not in out:      # gerçek metin: sayı bloğunda 'toplam, döviz, altın' ardışık (toplam = döviz + altın)
        sayilar = [x for x in (_tr_sayi(v) for v in re.findall(_RT_SAYI, t)) if x is not None]
        for k in range(len(sayilar) - 2):
            a, b, c = sayilar[k:k + 3]
            if 50_000 <= a <= 300_000 and 30_000 <= b < a and 1_000 <= c < b and abs(a - (b + c)) <= 2:
                out.update({"rezerv_toplam_mn_usd": a, "altin_mn_usd": c})
                break
    ii = re.search(r"(?<![IV])II\.\s", t)
    iii = re.search(r"(?<![IV])III\.\s", t[ii.end():]) if ii else None
    bolum = t[ii.end(): ii.end() + iii.start()] if iii else (t[ii.end():] if ii else "")
    m = re.search(r"A[çc][ıi]k pozisyonlar\s*(?:\(\s*[-–−]\s*\))?([^\n]*)", bolum, re.I)
    if m:
        s4 = [x for x in (_tr_sayi(v) for v in re.findall(_RT_SAYI, m.group(1))) if x is not None]
        if len(s4) >= 4:
            a, b, c, d = s4[:4]
            ok = 1_000 <= abs(a) <= 200_000 and abs(a - (b + c + d)) <= max(2.0, abs(a) * 0.001)
            out.update({"swap_acik_mn_usd": abs(a), "vade_mn_usd": {"1_aya_kadar": abs(b), "1_3_ay": abs(c), "3_12_ay": abs(d)},
                        "dogrulandi": bool(ok)})
    return out

def rezerv_rt():
    """Son 5 cumanın RT tablosunu yeniden eskiye dener (yayın ~1 hafta gecikmeli). Ağ hatasında hemen vazgeçer."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("pypdf kurulu değil (radar.yml kurulum satırı)")
    import io
    import requests
    cuma = NOW.date() - timedelta(days=(NOW.weekday() - 4) % 7)
    denenen = []
    for k in range(5):
        g = cuma - timedelta(days=7 * k)
        r = requests.get(RT_URL.format(t=g.strftime("%Y%m%d")), timeout=(10, 30), headers={"User-Agent": "Mozilla/5.0"})
        denenen.append(f"{g:%d.%m}:{r.status_code}")
        icerik = r.content or b""
        if r.status_code != 200 or not icerik[:5] == b"%PDF-":
            continue
        metin = "\n".join((sy.extract_text() or "") for sy in PdfReader(io.BytesIO(icerik)).pages)
        o = rt_metin_coz(metin)
        # 7 Ara: ilk gerçek okumada yanlış satır seçildi (42,7 mlr $; doğrusu 29,1) → okuma doğrulanana kadar
        # tablonun düz metni her seferinde saklanır (herkese açık TCMB verisi; kişisel veri yok)
        os.makedirs("output", exist_ok=True)
        json.dump({"zaman": NOW.strftime("%Y-%m-%d %H:%M"), "dosya": g.strftime("%Y-%m-%d"), "okunan": o,
                   "uzunluk": len(metin), "metin": metin[:30000]},
                  open(REZERV_TANI_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if not o.get("swap_acik_mn_usd") or not o.get("dogrulandi"):
            if not o.get("swap_acik_mn_usd"):
                raise ValueError(f"{g} tablosu açıldı ama swap satırı okunamadı (tanı: {REZERV_TANI_FILE})")
            HEALTH["rezerv_rt_dogrulama"] = (f"NOT: {g} rezerv tablosunda swap toplamı vade dilimleriyle doğrulanamadı "
                                             f"(okunan {o['swap_acik_mn_usd']:,.0f} mn $; tanı: {REZERV_TANI_FILE})")
        return {"tablo_tarihi": o.get("referans_tarihi") or (g - timedelta(days=7)).strftime("%Y-%m-%d"),
                "dosya_tarihi": g.strftime("%Y-%m-%d"), "kaynak": "TCMB haftalık rezerv ve döviz likiditesi tablosu", **o}
    raise ValueError("son 5 haftanın rezerv tablosu alınamadı: " + ", ".join(denenen))

SWAP_OKUMA_DOGRULANDI = True    # 9 Ara: gerçek tablo metniyle düzeltildi (27.11: açık pozisyon 29.066 mn $); 7 Ara yanlış okuma
SWAP_SURUM = 2                  # bu sürümden önceki geçmiş kayıtları (yanlış okuma) atılır

def tl_stres_gosterge(R, gecmis=None, swap_goster=None):
    """DTH ve swap hariç net rezervin özeti. 'gecmis': {tablo_tarihi: kayıt} (dosyadan); dönüşte güncellenmiş hali."""
    swap_goster = SWAP_OKUMA_DOGRULANDI if swap_goster is None else swap_goster
    ev = R.get("evds_resmi") or {}
    out = {"not": "Gösterge — tetik DEĞİL: eşik sınamasından geçene kadar TL stresi kararını değiştirmez"}
    dth = ev.get("dth_yurtici") or {}
    if dth.get("son_mlr_usd") is not None:
        out["dth"] = {"son_mlr_usd": dth["son_mlr_usd"], "4hafta_degisim_mlr_usd": dth.get("4hafta_degisim_mlr_usd"),
                      "tarih": dth.get("tarih"), "okuma": "artış = yerleşikler dövize kaçıyor (dolarizasyon)",
                      "uyari_isareti": bool((dth.get("4hafta_degisim_mlr_usd") or 0) >= 5)}
    rt = R.get("rezerv_rt") or {}
    net = ev.get("net_uluslararasi_rezerv") or {}
    kur = (ev.get("usd_tcmb") or {}).get("son") or (((R.get("doviz_altin") or {}).get("USD") or {}).get("last"))
    gecmis = {k: v for k, v in (gecmis or {}).items() if isinstance(v, dict) and v.get("surum", 0) >= SWAP_SURUM}
    if not swap_goster:
        out["swap_haric_net_rezerv"] = {"durum": "GÖSTERİLMİYOR — TCMB tablosundaki swap satırının okunuşu doğrulanıyor",
                                        "tablo_tarihi": rt.get("tablo_tarihi")}
    elif rt.get("swap_acik_mn_usd") and rt.get("dogrulandi") and net.get("son") and kur and kur > 1:
        net_mlr = round(float(net["son"]) * 1000 / float(kur) / 1e9, 1)
        swap_mlr = round(rt["swap_acik_mn_usd"] / 1000, 1)
        sh = round(net_mlr - swap_mlr, 1)
        if -150 <= sh <= 200:
            kayit = {"net_mlr_usd": net_mlr, "swap_mlr_usd": swap_mlr, "swap_haric_mlr_usd": sh, "net_tarih": net.get("tarih"),
                     "surum": SWAP_SURUM,
                     "rezerv_toplam_mlr_usd": round(rt["rezerv_toplam_mn_usd"] / 1000, 1) if rt.get("rezerv_toplam_mn_usd") else None}
            gecmis[rt["tablo_tarihi"]] = kayit
            t0 = datetime.strptime(rt["tablo_tarihi"], "%Y-%m-%d").date()
            eski = [(k, v) for k, v in sorted(gecmis.items()) if datetime.strptime(k, "%Y-%m-%d").date() <= t0 - timedelta(days=27)]
            out["swap_haric_net_rezerv"] = {**kayit, "tablo_tarihi": rt["tablo_tarihi"], "kur": kur,
                                            "4hafta_degisim_mlr_usd": round(sh - eski[-1][1]["swap_haric_mlr_usd"], 1) if eski else None,
                                            "yontem": "EVDS net uluslararası rezerv (TP.AB.N06) ÷ TCMB kuru − RT tablosu swap açık pozisyonu",
                                            "okuma": "düşüş = TCMB'nin kendi dövizi eriyor; seviye haber rakamlarıyla kıyaslanmaz"}
        else:
            HEALTH["swap_haric_makul_degil"] = f"NOT: swap hariç net rezerv makul değil ({sh} mlr $) — gösterge kullanılmadı"
    return out, gecmis

def _tr_up(x):
    x = str(x).upper()
    for a, b in (("İ", "I"), ("Ş", "S"), ("Ğ", "G"), ("Ü", "U"), ("Ö", "O"), ("Ç", "C")):
        x = x.replace(a, b)
    return x
RAKIP_GRUPLARI = {
    "para_piyasasi": {"bizim": list(CEPHANE),
                      # "SEPET HESAP": bankaya özel, TEFAS'ta işleme kapalı fonlar (29 Eyl ZA2 dersi)
                      "filtre": lambda n: "PARA PIYASASI" in n and "SERBEST" not in n and "SEPET HESAP" not in n and "OZEL FON" not in n,
                      "esik": {"1m": 0.15, "3m": 0.40, "1y": 1.5}, "supheli_1m": 0.6, "supheli_1y": 8.0},
    "bist30_endeks": {"bizim": list(BORSA),
                      "filtre": lambda n: "BIST 30" in n and "ENDEKS" in n and "OZEL FON" not in n,
                      "esik": {"1m": 0.0, "3m": 0.5, "1y": 2.0}, "supheli_1m": 3.0, "supheli_1y": 10.0},
    "bist100_endeks": {"bizim": [],
                       "filtre": lambda n: ("BIST 100 ENDEKS" in n or "BIST100 ENDEKS" in n) and "DISI" not in n,
                       "esik": {"1m": 0.0, "3m": 0.5, "1y": 2.0}, "supheli_1m": 3.0, "supheli_1y": 10.0},
}
MIN_FON_BUYUKLUGU = AYAR.get("min_fon_buyuklugu", 500_000_000)   # aday için asgari büyüklük (likidite)
RAKIP_SURUM = 7                   # yapı değişince artır → ilk çalışmada tarama önbelleği yenilenir
RAKIP_KUNYE_MAX = 60              # grup başına künyesi çekilecek en fazla fon (kota/limit koruması)
RAKIP_ADAY_MAX = 20               # listelenecek en fazla aday (eskiden 3'tü — 29 Eyl kullanıcı talebi)

KUNYE_FILE = "output/fon_kunye.json"      # tüm evren için künye önbelleği
EVREN_CSV = "output/fon_evreni.csv"        # bütün fonlar tek tabloda (analiz için)
KUNYE_TTL_GUN = 7                          # künye bu kadar günden eskiyse yenilenir
KUNYE_GUNLUK_LIMIT = 150                   # bir çalışmada en fazla yenilenecek künye (Fonoloji varken)
KUNYE_GUNLUK_LIMIT_BORSAPY = 40            # Fonoloji yoksa (TEFAS'ı yormamak için)

def _kunye_cek(code):
    """Tek fon künyesi — önce Fonoloji (1 kayıt), yoksa borsapy."""
    if os.environ.get("FONOLOJI_KEY"):
        try:
            yan = fonoloji_get(f"/funds/{code}") or {}
            f = yan.get("fund") or {}
            if f:
                pc = lambda v: J(v * 100) if isinstance(v, (int, float)) else None
                pf = yan.get("portfolio") or {}
                num = lambda k: float(pf.get(k) or 0)
                portfoy = {"portfoy_yok": True} if not pf else {}
                portfoy = portfoy or ({"kamu_payi": round(num("government_bond") + num("treasury_bill"), 2),
                            "ozel_payi": round(num("corporate_bond"), 2), "hisse_payi": round(num("stock"), 2),
                            "nakit_repo_payi": round(num("cash"), 2), "eurobond_payi": round(num("eurobond"), 2),
                            "altin_payi": round(num("gold"), 2), "fon_payi": round(num("fund"), 2)} if pf else {})
                return {**portfoy, "buyukluk": J(f.get("aum")), "yatirimci": J(f.get("investor_count")),
                        "alis_valoru": f.get("buy_valor"), "satis_valoru": f.get("sell_valor"), "risk": f.get("risk_score"),
                        "kurucu": f.get("management_company"), "tefas_durum": f.get("trading_status"),
                        "max_dusus_1y": pc(f.get("max_drawdown_1y")), "reel_getiri_1y": pc(f.get("real_return_1y")),
                        "yonetim_ucreti": f.get("management_fee"), "kunye_kaynak": "fonoloji"}
        except FonolojiLimit:
            raise                                   # 6 Eki: geçici — çağıran bu turu durdurur, fon işaretlenmez
        except Exception:
            FONOLOJI_SAYAC["hata"] += 1             # 6 Eki: yutulmaz, sayılır (çıktıda fonoloji_cagri.hata)
    import time
    bi = tefas_cagri(lambda: bp.Fund(code).info) or {}
    time.sleep(0.3)
    return {"buyukluk": J(bi.get("fund_size")), "yatirimci": J(bi.get("investor_count")),
            "satis_valoru": J(bi.get("sell_valor")), "risk": J(bi.get("risk_value")), "kunye_kaynak": "borsapy"}

def tefas_disi(k):
    """22 Ara: Fonoloji kapalı fonu "TEFAS'ta İşlem Görmüyor" diye yazıyor; "KAPALI" arayan işaret bunu tanımıyordu (KHP önerildi).
    Yalnız ÖNERİ listelerinde kullanılır: sınıf ortalamaları ve elimizdeki fonun takibi (YLB de böyle görünür) değişmez."""
    k = k or {}
    return bool(k.get("tefas_kapali")) or "ISLEM GORMUYOR" in _tr_up(k.get("tefas_durum") or "")

def _kunye_isaretle(k):
    durum = _tr_up((k or {}).get("tefas_durum") or "")
    k["tefas_kapali"] = bool(durum) and ("KAPAL" in durum or "CLOSED" in durum or "PASIF" in durum)
    k["kucuk"] = bool(k.get("buyukluk")) and k["buyukluk"] < MIN_FON_BUYUKLUGU
    return k

def kunye_onbellek_guncelle(evren_df, oncelikli):
    """Künye önbelleğini yükler; eksik/eskimiş olanlardan günlük limit kadarını yeniler.
    Öncelik: bizim gruplardaki fonlar, sonra 1 yıllık getirisi yüksek olanlar."""
    cache = {}
    if os.path.exists(KUNYE_FILE):
        try:
            cache = json.load(open(KUNYE_FILE, encoding="utf-8"))
        except Exception:
            cache = {}
    bugun = NOW.date()
    fono = bool(os.environ.get("FONOLOJI_KEY"))
    # 6 Eki tek seferlik onarım: hız sınırı (429) yüzünden yanlışlıkla 'Fonoloji vermiyor' işaretlenen künyeler temizlenir
    meta = cache.get("_meta") or {}
    if meta.get("kunye_surum", 1) < 2:
        for v in cache.values():
            if isinstance(v, dict):
                v.pop("fonoloji_denendi", None)
        cache["_meta"] = {**meta, "kunye_surum": 2}
    def eski(code):
        e = cache.get(code) or {}
        # 3 Eki: eski kodla çekilmiş, portföy bilgisi olmayan künyeler süresini beklemeden yenilenir
        if fono and e.get("kunye_kaynak") == "fonoloji" and "kamu_payi" not in e and not e.get("portfoy_yok"):
            return True
        # 6 Eki: TEFAS'tan gelmiş (portföysüz) künye → Fonoloji yeniden denenir; kapsamadığı fonlar için 3 günde bir
        if fono and e.get("kunye_kaynak") == "borsapy":
            dn = e.get("fonoloji_denendi")
            if not dn or (bugun - datetime.strptime(dn, "%Y-%m-%d").date()).days >= 3:
                return True
        t = e.get("t")
        return (not t) or (bugun - datetime.strptime(t, "%Y-%m-%d").date()).days >= KUNYE_TTL_GUN
    eksik = [c for c in oncelikli if eski(c) and "kamu_payi" not in (cache.get(c) or {})]
    sirali = list(dict.fromkeys(eksik + list(oncelikli) +
                                list(evren_df.sort_values("return_1y", ascending=False)["fund_code"])))
    limit = KUNYE_GUNLUK_LIMIT if os.environ.get("FONOLOJI_KEY") else KUNYE_GUNLUK_LIMIT_BORSAPY
    yenilenen, hata = 0, 0
    limit_durdu = False
    sure_durdu = False
    for code in sirali:
        if yenilenen >= limit:
            break
        if butce_doldu():                           # 12 Eki: süre bütçesi → kalanlar sonraki ağır çalışmada
            sure_durdu = True
            break
        if not eski(code):
            continue
        try:
            try:
                k = _kunye_cek(code)
            except FonolojiLimit:
                limit_durdu = True                  # hız sınırı: bu tur bitti, fonlar sonraki ağır çalışmada
                break
            k["t"] = bugun.strftime("%Y-%m-%d")
            if fono and k.get("kunye_kaynak") == "borsapy":
                k["fonoloji_denendi"] = k["t"]      # Fonoloji bu fonu vermedi → 3 gün sonra tekrar
            # büyüklük geçmişi: sınıf bazında "para nereye akıyor" hesabı için (son 10 kayıt)
            g = list((cache.get(code) or {}).get("g") or [])
            if k.get("buyukluk"):
                g = [x for x in g if x[0] != k["t"]] + [[k["t"], k["buyukluk"]]]
            k["g"] = g[-10:]
            cache[code] = _kunye_isaretle(k)
            yenilenen += 1
        except Exception:
            hata += 1
            if hata > 25:
                break
    os.makedirs("output", exist_ok=True)
    json.dump(cache, open(KUNYE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    kapsam = sum(1 for c in evren_df["fund_code"] if c in cache)
    if sure_durdu:
        HEALTH["kunye_sure"] = f"NOT: süre bütçesi — künye yenileme {yenilenen}. fonda durdu, kalanlar sonraki ağır çalışmada"
    if limit_durdu:
        HEALTH["kunye_hiz_siniri"] = f"NOT: Fonoloji hız sınırı — künye yenileme {yenilenen}. fonda durdu, kalanlar sonraki ağır çalışmada"
    return cache, {"yenilenen": yenilenen, "hata": hata, "kapsam": kapsam, "evren": int(len(evren_df)),
                   "hiz_siniri_durdurdu": limit_durdu}

def evren_tablosu(df, cache, supheli_kodlar):
    """Bütün fonlar tek tabloda + kategori özetleri."""
    rows = []
    for _, x in df.iterrows():
        k = cache.get(x["fund_code"]) or {}
        n = x["_n"]
        rows.append({"kod": x["fund_code"], "ad": x["name"], "kategori": x.get("fund_type") or "",
                     "1a": x.get("return_1m"), "3a": x.get("return_3m"), "6a": x.get("return_6m"),
                     "yb": x.get("return_ytd"), "1y": x.get("return_1y"), "3y": x.get("return_3y"),
                     "buyukluk": k.get("buyukluk"), "yatirimci": k.get("yatirimci"), "kurucu": k.get("kurucu"),
                     "satis_valoru": k.get("satis_valoru"), "risk": k.get("risk"),
                     "tasfiye_kurucu": isinstance(x.get("elenen"), str), "nitelikli_serbest": "SERBEST" in n,
                     "sepet": "SEPET HESAP" in n, "ozel_fon": "OZEL FON" in n, "tefas_kapali": bool(k.get("tefas_kapali")),
                     "sinif": _sinif(x["name"], x.get("fund_type") or "", k),
                     "kamu_payi": k.get("kamu_payi"), "ozel_payi": k.get("ozel_payi"), "hisse_payi": k.get("hisse_payi"),
                     "max_dusus_1y": k.get("max_dusus_1y"),
                     "kucuk": bool(k.get("kucuk")), "supheli": x["fund_code"] in supheli_kodlar,
                     "kunye_tarihi": k.get("t")})
    tab = pd.DataFrame(rows)
    os.makedirs("output", exist_ok=True)
    tab.to_csv(EVREN_CSV, index=False)
    temiz = tab[~(tab["tasfiye_kurucu"] | tab["nitelikli_serbest"] | tab["sepet"] | tab["ozel_fon"] | tab["tefas_kapali"] | tab["supheli"])]
    ozet = {}
    for kat, g in temiz.groupby("kategori"):
        if not kat:
            continue
        uygun = g[~g["kucuk"] & g["buyukluk"].notna()].sort_values("1y", ascending=False)
        ozet[kat] = {"fon_sayisi": int(len(g)),
                     "medyan_1a": J(g["1a"].median()), "medyan_3a": J(g["3a"].median()), "medyan_1y": J(g["1y"].median()),
                     "en_iyi_5_buyuk": J(uygun[["kod", "ad", "1a", "3a", "1y", "buyukluk", "kurucu"]].head(5))}
    return {"toplam_fon": int(len(tab)), "temiz_fon": int(len(temiz)), "kategori_sayisi": len(ozet),
            "kategoriler": ozet, "tablo_dosyasi": EVREN_CSV}


ADAY_IZLEME_FILE = "output/aday_izleme.json"
OLGUNLUK_IS_GUNU = 20            # aday en az bu kadar iş günü görülmeli (~4 hafta)
OLGUNLUK_TAKVIM_GUN = 28         # ve ilk görülmesinin üstünden en az bu kadar gün geçmeli
BASABAS_MAX_GUN = 30             # geçiş maliyeti avantajla en fazla bu kadar günde çıkmalı

def gecis_basabas(bizim, aday, kategori_hisse):
    """Geçişte para kaç gün piyasa dışında kalır, bu maliyeti aday avantajı kaç günde çıkarır."""
    sat = bizim.get("satis_valoru")
    al = aday.get("alis_valoru")
    sat = int(sat) if isinstance(sat, (int, float)) else (2 if kategori_hisse else 0)
    al = int(al) if isinstance(al, (int, float)) else (1 if kategori_hisse else 0)
    # T+0 satışta para genelde öğleden sonra gelir → alım ertesi günün fiyatından: en az 1 gün boşluk
    bosluk = max(1, sat) + (0 if kategori_hisse else 0)
    y_biz = bizim.get("1y")
    fark_1y = aday.get("fark_1y")
    if y_biz is None or not fark_1y or fark_1y <= 0:
        return {"piyasa_disi_gun": bosluk, "basabas_gun": None}
    gunluk_biz = y_biz / 365.0
    gunluk_avantaj = fark_1y / 365.0
    # para piyasasında maliyet = kaçan getiri; hisse fonunda kaçan getiri yerine piyasa riski (gün olarak raporlanır)
    maliyet = bosluk * gunluk_biz if not kategori_hisse else 0.0
    return {"piyasa_disi_gun": bosluk,
            "basabas_gun": round(maliyet / gunluk_avantaj, 1) if gunluk_avantaj > 0 and maliyet > 0 else 0.0}

def aday_izleme_guncelle(rt):
    """Her büyük adayın kaç farklı günde aday olduğunu kaydeder (günde bir kez sayılır)."""
    iz = {}
    if os.path.exists(ADAY_IZLEME_FILE):
        try:
            iz = json.load(open(ADAY_IZLEME_FILE, encoding="utf-8"))
        except Exception:
            iz = {}
    bugun = NOW.strftime("%Y-%m-%d")
    for grup in ("para_piyasasi", "bist30_endeks"):
        for kod, v in ((rt.get(grup) or {}).get("bizim") or {}).items():
            for a in v.get("buyuk_adaylar") or []:
                k = iz.setdefault(kod, {}).setdefault(a["kod"], {"ilk": bugun, "gunler": []})
                if bugun not in k["gunler"]:
                    k["gunler"].append(bugun)
                k["gunler"] = k["gunler"][-80:]
                k["son"] = bugun
                k["son_fark_1y"] = a.get("fark_1y")
    os.makedirs("output", exist_ok=True)
    json.dump(iz, open(ADAY_IZLEME_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    ozet = {}
    for kod, adaylar in iz.items():
        for ak, k in adaylar.items():
            gun_sayisi = len(k["gunler"])
            takvim = (NOW.date() - datetime.strptime(k["ilk"], "%Y-%m-%d").date()).days
            aktif = k.get("son") == bugun
            ozet.setdefault(kod, {})[ak] = {"ilk_goruldu": k["ilk"], "aday_gun_sayisi": gun_sayisi,
                                             "takvim_gun": takvim, "bugun_hala_aday": aktif,
                                             "olgun": bool(aktif and gun_sayisi >= OLGUNLUK_IS_GUNU and takvim >= OLGUNLUK_TAKVIM_GUN),
                                             "son_fark_1y": k.get("son_fark_1y")}
    return ozet


def _kunye(code, cache):
    """Fon künyesi: büyüklük, yatırımcı, valör, kurucu, TEFAS durumu. Önce Fonoloji (1 kayıt), yoksa borsapy."""
    if code in cache:
        return cache[code]
    out = {}
    if os.environ.get("FONOLOJI_KEY"):
        try:
            f = (fonoloji_get(f"/funds/{code}") or {}).get("fund") or {}
            out = {"buyukluk": J(f.get("aum")), "yatirimci": J(f.get("investor_count")),
                   "satis_valoru": f.get("sell_valor"), "risk": f.get("risk_score"),
                   "kurucu": f.get("management_company"), "tefas_durum": f.get("trading_status"), "kunye_kaynak": "fonoloji"}
        except Exception:
            out = {}
    if not out:
        try:
            import time
            bi = tefas_cagri(lambda: bp.Fund(code).info) or {}
            out = {"buyukluk": J(bi.get("fund_size")), "yatirimci": J(bi.get("investor_count")),
                   "satis_valoru": J(bi.get("sell_valor")), "risk": J(bi.get("risk_value")), "kunye_kaynak": "borsapy"}
            time.sleep(0.3)
        except Exception:
            out = {"kunye_kaynak": "alınamadı"}
    durum = _tr_up(out.get("tefas_durum") or "")
    out["tefas_kapali"] = bool(durum) and ("KAPAL" in durum or "CLOSED" in durum or "PASIF" in durum)
    out["kucuk"] = bool(out.get("buyukluk")) and out["buyukluk"] < MIN_FON_BUYUKLUGU
    cache[code] = out
    return out

def _fon_evreni_cek():
    """TEFAS fon taraması — sabahları takılabiliyor (6 Eki): 3 deneme, aralarda artan bekleme."""
    import time
    bekle = 0 if (os.environ.get("RADAR_TEST_NOW") or os.environ.get("RADAR_TEST_HIZLI")) else 15
    son_hata = None
    for deneme in range(1 if (TEFAS_DURUM["kapali"] or TEFAS_DURUM["tek_deneme"]) else 3):  # 12 Eki: TEFAS kapalıysa / saatlik tekrarda tek deneme
        try:
            return bp.screen_funds(fund_type="YAT", limit=5000)
        except Exception as e:
            son_hata = e
            time.sleep(bekle * (deneme + 1))
    raise son_hata

def rakip_tarama():
    """TEFAS'taki tüm yatırım fonlarını çekip her fonumuzu kendi grubuyla karşılaştırır."""
    df = _fon_evreni_cek()
    if df is None or len(df) < 50:
        raise ValueError(f"fon evreni eksik: {0 if df is None else len(df)}")
    df = df.copy()
    df["_n"] = df["name"].map(_tr_up)
    df["elenen"] = df["_n"].map(lambda n: next((k for k in TASFIYE_KURUCULAR if k in n), None))
    out = {"evren": int(len(df)), "zaman": NOW.strftime("%Y-%m-%d %H:%M")}
    grup_fonlari = df.loc[df["_n"].map(lambda n: any(g["filtre"](n) for g in RAKIP_GRUPLARI.values())), "fund_code"].tolist()
    oncelikli = []
    # 5 Eki: tahvil kararları için borçlanma ailesi de öncelikli (portföy bilgisi = kamu/özel ayrımı)
    borc_maske = df["_n"].str.contains("BORCLANMA|TAHVIL|BONO|KIRA SERTIFIKA|TUFE|ENFLASYON|EUROBOND", regex=True) & \
                 ~df["_n"].str.contains("SERBEST|OZEL FON|SEPET HESAP", regex=True)
    oncelikli = [c for c in df.loc[borc_maske].sort_values("return_3m", ascending=False)["fund_code"]]
    oncelikli += [c for c in grup_fonlari if c not in oncelikli]   # 6 Eki: tahvil kararı için borçlanma ailesi en önde
    kcache_global, out["kunye_durumu"] = kunye_onbellek_guncelle(df[df["elenen"].isna()], oncelikli)
    supheli_tum = set()
    for grup, g in RAKIP_GRUPLARI.items():
        d = df[df["_n"].map(g["filtre"])].copy()
        if d.empty:
            out[grup] = {"hata": "grup boş"}
            continue
        temiz = d[d["elenen"].isna()]
        med1 = temiz["return_1m"].median()
        med1y = temiz["return_1y"].median()
        # Tera dersi: grubundan kısa VEYA uzun vadede belirgin ayrışan getiri = şüpheli, aday değil
        d["supheli"] = (d["return_1m"] > med1 + g["supheli_1m"]) | (d["return_1y"] > med1y + g.get("supheli_1y", 99))
        aday_havuz = d[d["elenen"].isna() & ~d["supheli"]].copy()
        aday_havuz = aday_havuz.sort_values("return_1y", ascending=False, na_position="last").reset_index(drop=True)
        aday_havuz["sira"] = aday_havuz.index + 1
        cols = ["fund_code", "name", "return_1m", "return_3m", "return_1y"]
        # künye: bizim en zayıf fonumuzdan daha iyi (ya da ona eşit) sıradaki herkes + bizimkiler
        bizim_sira = aday_havuz.loc[aday_havuz["fund_code"].isin(g["bizim"]), "sira"]
        kesme = int(bizim_sira.max()) if len(bizim_sira) else 10
        kunye_kodlari = list(aday_havuz.loc[aday_havuz["sira"] <= kesme, "fund_code"])[:RAKIP_KUNYE_MAX]
        kunye_kodlari += [k for k in g["bizim"] if k not in kunye_kodlari]
        kcache = {c: v for c, v in kcache_global.items()}
        siralama = []
        for _, x in aday_havuz.iterrows():
            row = {"sira": int(x["sira"]), "kod": x["fund_code"], "ad": x["name"],
                   "1a": J(x["return_1m"]), "3a": J(x["return_3m"]), "1y": J(x["return_1y"]),
                   "bizim": x["fund_code"] in g["bizim"]}
            if x["fund_code"] in kcache or x["fund_code"] in kunye_kodlari:
                row.update(_kunye(x["fund_code"], kcache))
            siralama.append(row)
        supheli_tum |= set(d.loc[d["supheli"], "fund_code"])
        res = {"surum": RAKIP_SURUM, "fon_sayisi": int(len(d)), "temiz_havuz": int(len(aday_havuz)),
               "medyan_1m": J(med1), "medyan_1y": J(med1y),
               "elenen_tasfiye": d.loc[d["elenen"].notna(), "fund_code"].tolist(),
               "supheli_yuksek": d.loc[d["supheli"] & d["elenen"].isna(), "fund_code"].tolist(),
               "tefas_kapali": [r["kod"] for r in siralama if r.get("tefas_kapali")],
               "en_iyi_5_1y": J(aday_havuz[cols].head(5)),
               "siralama": siralama, "bizim": {}}
        sira_map = {r["kod"]: r for r in siralama}
        for kod in g["bizim"]:
            r = d[d["fund_code"] == kod]
            if r.empty:
                res["bizim"][kod] = {"hata": "grupta bulunamadı"}
                continue
            r = r.iloc[0]
            # 2 Kas (hata #28): TEFAS sabah kesintisinde bizim fonun getirisi 0/eksik geldi → tüm rakipler sahte biçimde
            # "47 puan önde" göründü ve yanlış rotasyon sinyali çıktı. Bizim getiri yoksa karşılaştırma yapılmaz.
            if all(pd.isna(r[c]) or abs(float(r[c])) < 1e-9 for c in ("return_1m", "return_3m", "return_1y")):
                res["bizim"][kod] = {"hata": f"{kod} getirisi 0/eksik geldi — bu turda rakip karşılaştırması yapılmadı (veri hatası)"}
                HEALTH[f"rakip_{kod}_getiri_yok"] = f"NOT: {kod} fon evreninde getirisi 0/eksik — rakip karşılaştırması atlandı"
                continue
            e = g["esik"]
            def gecer(x):
                ok = True
                for per, col in (("1m", "return_1m"), ("3m", "return_3m"), ("1y", "return_1y")):
                    if pd.notna(x[col]) and pd.notna(r[col]):
                        ok &= (x[col] - r[col]) >= e[per]
                    elif per != "1y":
                        ok = False
                return bool(ok)
            gecen = aday_havuz[(aday_havuz["fund_code"] != kod) & aday_havuz.apply(gecer, axis=1)].head(RAKIP_ADAY_MAX)
            aday_list = []
            for _, a in gecen.iterrows():
                kun = sira_map.get(a["fund_code"], {})
                if "kunye_kaynak" not in kun:
                    kun = {**kun, **_kunye(a["fund_code"], kcache)}
                item = {"kod": a["fund_code"], "ad": a["name"], "sira": int(a["sira"]),
                        "fark_1m": J(a["return_1m"] - r["return_1m"]) if pd.notna(a["return_1m"]) else None,
                        "fark_3m": J(a["return_3m"] - r["return_3m"]) if pd.notna(a["return_3m"]) else None,
                        "fark_1y": J(a["return_1y"] - r["return_1y"]) if pd.notna(a["return_1y"]) and pd.notna(r["return_1y"]) else None,
                        "buyukluk": kun.get("buyukluk"), "yatirimci": kun.get("yatirimci"),
                        "satis_valoru": kun.get("satis_valoru"), "kurucu": kun.get("kurucu"),
                        "tefas_kapali": kun.get("tefas_kapali"), "kucuk": kun.get("kucuk"),
                        "risk": kun.get("risk"), "max_dusus_1y": kun.get("max_dusus_1y"),
                        "yonetim_ucreti": kun.get("yonetim_ucreti"), "alis_valoru": kun.get("alis_valoru")}
                bizim_kun = {**sira_map.get(kod, {}), "1y": J(r["return_1y"])}
                item.update(gecis_basabas(bizim_kun, item, grup != "para_piyasasi"))
                if kun.get("kucuk"):
                    item["not"] = "küçük fon — likidite riski"
                if tefas_disi(kun):
                    item["not"] = "TEFAS'ta işleme kapalı"
                aday_list.append(item)
            buyuk = [a for a in aday_list if not a.get("not") and a.get("buyukluk")][:5]
            res["bizim"][kod] = {"return_1m": J(r["return_1m"]), "return_3m": J(r["return_3m"]),
                                 "return_1y": J(r["return_1y"]),
                                 "gruptaki_sira_1y": sira_map.get(kod, {}).get("sira"),
                                 "aday_havuz_sayisi": int(len(aday_havuz)),
                                 "gecis_adaylari": aday_list, "buyuk_adaylar": buyuk}
        out[grup] = res
    # kategori içi şüpheli (Tera dersi) — tüm kategoriler için
    for kat, g in df[df["elenen"].isna()].groupby("fund_type"):
        if len(g) >= 5:
            m1, m1y = g["return_1m"].median(), g["return_1y"].median()
            supheli_tum |= set(g.loc[(g["return_1m"] > m1 + 3 * max(g["return_1m"].std(), 0.2)) |
                                     (g["return_1y"] > m1y + 3 * max(g["return_1y"].std(), 2.0)), "fund_code"])
    out["evren_ozeti"] = evren_tablosu(df, kcache_global, supheli_tum)
    out["aday_izleme"] = aday_izleme_guncelle(out)
    try:
        out["sektor_akis"] = sektor_akis(out, kcache_global)
    except Exception as e:
        out["sektor_akis"] = {"hata": str(e)[:120]}
    try:
        out["tahvil_adaylari"] = tahvil_adaylari(df, kcache_global, supheli_tum)
    except Exception as e:
        out["tahvil_adaylari"] = {"hata": f"{type(e).__name__}: {str(e)[:120]}"}
    try:
        out["varlik_siniflari"] = varlik_siniflari(df, kcache_global, supheli_tum)
    except Exception as e:
        out["varlik_siniflari"] = {"hata": f"{type(e).__name__}: {str(e)[:120]}"}
    return out


# ---- FONOLOJİ (28 Eyl): fonlar için BİRİNCİL kaynak; borsapy çapraz kontrol/yedek --------
FONOLOJI_BASE = "https://fonoloji.com/v1"

FONOLOJI_SAYAC = {"cagri": 0, "limit_429": 0, "bekleme_sn": 0.0, "hata": 0}
_TEST_HIZLI = bool(os.environ.get("RADAR_TEST_NOW") or os.environ.get("RADAR_TEST_HIZLI"))
FONOLOJI_ARALIK_SN = 0.0 if _TEST_HIZLI else 0.4    # 6 Eki: istekler arası asgari süre (dakikada ~150)
FONOLOJI_429_BUTCE_SN = 360                          # bir çalışmada 429 için en fazla bekleme (31 Ara: 240 yetmiyordu; ~195 çağrı ~220 sn bekletiyor, sona kalan sektör referansı her sabah düşüyordu)
_FONOLOJI_SON = [0.0]

class FonolojiLimit(Exception):
    """Fonoloji hız sınırı (429) — geçici; fonu 'Fonoloji vermiyor' diye İŞARETLEMEMEK için ayrı tür."""

def fonoloji_get(path, params=None, timeout=20):
    import requests, time
    key = os.environ.get("FONOLOJI_KEY")
    if not key:
        raise ValueError("FONOLOJI_KEY tanımlı değil")
    for deneme in range(3):
        bekle = FONOLOJI_ARALIK_SN - (time.time() - _FONOLOJI_SON[0])
        if bekle > 0:
            time.sleep(bekle)
        _FONOLOJI_SON[0] = time.time()
        FONOLOJI_SAYAC["cagri"] += 1
        try:
            r = requests.get(FONOLOJI_BASE + path, params=params or {}, headers={"X-API-Key": key}, timeout=timeout)
        except Exception as e:                       # 15 Eki: tek seferlik zaman aşımında bir kez daha dene
            if deneme == 0 and any(k in f"{type(e).__name__} {e}".lower() for k in ("timeout", "timed out", "connection")):
                FONOLOJI_SAYAC["ag_tekrar"] = FONOLOJI_SAYAC.get("ag_tekrar", 0) + 1
                time.sleep(0 if _TEST_HIZLI else 3)
                continue
            raise
        if r.status_code == 429:
            FONOLOJI_SAYAC["limit_429"] += 1
            try:
                ra = float(r.headers.get("retry-after") or 30)
            except (TypeError, ValueError):
                ra = 30.0
            if deneme < 2 and FONOLOJI_SAYAC["bekleme_sn"] + ra <= FONOLOJI_429_BUTCE_SN:
                FONOLOJI_SAYAC["bekleme_sn"] += ra
                time.sleep(0 if _TEST_HIZLI else min(ra, 60))
                continue
            raise FonolojiLimit(f"Fonoloji hız sınırı (429), retry-after={ra}, bütçe {FONOLOJI_SAYAC['bekleme_sn']:.0f} sn")
        r.raise_for_status()
        return r.json()
    raise FonolojiLimit("Fonoloji hız sınırı (429): denemeler tükendi")

def _getiri_gun(ser, gun):
    """6 Ara: son fiyatın 'gun' takvim günü önceki (ya da daha eski en yakın) fiyata göre % değişimi; veri yetmezse None."""
    if ser is None or len(ser) < 2:
        return None
    gecmis = ser[ser.index <= ser.index[-1] - pd.Timedelta(days=gun)]
    if not len(gecmis) or (ser.index[-1] - gecmis.index[-1]).days > gun + 10:
        return None
    return pct(ser.iloc[-1], gecmis.iloc[-1])

def fonoloji_fund(code):
    """Tek fon: künye + son 1 yıllık fiyat/büyüklük/yatırımcı geçmişi. Kota: 2 kayıt."""
    d = fonoloji_get(f"/funds/{code}")
    f = d.get("fund") or {}
    h = fonoloji_get(f"/funds/{code}/history", {"period": "1y"})
    pts = [p for p in (h.get("points") or []) if p.get("price")]
    if not f.get("current_price") or not pts:
        raise ValueError("fonoloji boş yanıt")
    ser = pd.Series({pd.Timestamp(p["date"]): float(p["price"]) for p in pts}).sort_index()
    aum = pd.Series({pd.Timestamp(p["date"]): p.get("total_value") for p in pts}).dropna().sort_index()
    inv = pd.Series({pd.Timestamp(p["date"]): p.get("investor_count") for p in pts}).dropna().sort_index()
    last_d = ser.index[-1]
    past = ser[ser.index <= last_d - pd.Timedelta(days=30)]
    def chg30(x):
        if not len(x):
            return None
        xp = x[x.index <= x.index[-1] - pd.Timedelta(days=30)]
        return pct(x.iloc[-1], xp.iloc[-1]) if len(xp) else None
    return {"kaynak": "fonoloji",
            "fiyat": J(ser.iloc[-1]), "fiyat_tarihi": last_d.strftime("%Y-%m-%d"),
            "gunluk_getiri_pct": pct(ser.iloc[-1], ser.iloc[-2]) if len(ser) > 1 else None,
            "getiri_30g_pct": pct(ser.iloc[-1], past.iloc[-1]) if len(past) else None,
            "getiri_90g_pct": _getiri_gun(ser, 90),
            "getiri_1y_pct": J(f["return_1y"] * 100) if f.get("return_1y") is not None else None,
            "akis": {"buyukluk_son": J(aum.iloc[-1]) if len(aum) else None,
                     "buyukluk_30g_degisim_pct": chg30(aum),
                     "yatirimci_son": J(inv.iloc[-1]) if len(inv) else None,
                     "yatirimci_30g_degisim_pct": chg30(inv)},
            "bilgi": {"name": f.get("name"), "category": f.get("category"), "risk_value": f.get("risk_score"),
                      "buy_valor": f.get("buy_valor"), "sell_valor": f.get("sell_valor"),
                      "fund_size": f.get("aum"), "investor_count": f.get("investor_count"),
                      "trading_status": f.get("trading_status"), "management_company": f.get("management_company")},
            "portfoy": d.get("portfolio")}

SEKTOR_REFERANS_N = 12          # sektör akışı için en büyük kaç rakip fonun geçmişine bakılır
GORELI_ESIK_BUYUKLUK = 15.0     # fonun 30 günlük büyüklük değişimi sektör ortancasından bu kadar puan kötüyse alarm
GORELI_ESIK_YATIRIMCI = 10.0    # yatırımcı sayısında aynı mantık
MUTLAK_ACIL_ESIK = -50.0        # sektörden bağımsız: büyüklük %50+ erirse her durumda alarm

def _akis30(code):
    """Fonoloji geçmişinden 30 günlük büyüklük ve yatırımcı değişimi (1 kayıt)."""
    h = fonoloji_get(f"/funds/{code}/history", {"period": "1y"})   # 6 Eki: "3m" çalışmıyordu; kendi fonlarımızda çalışan periyot
    pts = h.get("points") or []
    aum = pd.Series({pd.Timestamp(p["date"]): p.get("total_value") for p in pts}).dropna().sort_index()
    inv = pd.Series({pd.Timestamp(p["date"]): p.get("investor_count") for p in pts}).dropna().sort_index()
    def chg(x):
        if len(x) < 2:
            return None
        xp = x[x.index <= x.index[-1] - pd.Timedelta(days=30)]
        return pct(x.iloc[-1], xp.iloc[-1]) if len(xp) else None
    return {"buyukluk_30g": chg(aum), "yatirimci_30g": chg(inv)}

def sektor_akis(rt, kunye):
    """Her grubun en büyük rakiplerinin 30 günlük akış ortancası → 'sektör geneli mi, fona özgü mü?'"""
    if not os.environ.get("FONOLOJI_KEY"):
        return {"not": "FONOLOJI_KEY yok — sektör referansı hesaplanamadı"}
    out = {}
    for grup in ("para_piyasasi", "bist30_endeks"):
        g = rt.get(grup) or {}
        bizim = set((g.get("bizim") or {}).keys())
        adaylar = [r for r in g.get("siralama") or [] if r["kod"] not in bizim and (kunye.get(r["kod"]) or {}).get("buyukluk")]
        adaylar = sorted(adaylar, key=lambda r: -(kunye[r["kod"]]["buyukluk"]))[:SEKTOR_REFERANS_N]
        degerler, hatalar = [], []
        for r in adaylar:
            if butce_doldu():
                hatalar.append("süre bütçesi doldu — kalanlar atlandı")
                break
            try:
                degerler.append(_akis30(r["kod"]))
            except Exception as e:
                hatalar.append(f"{r['kod']}: {type(e).__name__}: {str(e)[:80]}")
        if adaylar and not degerler:
            # 6 Eki: hatayı yutma — referans yoksa alarmlar mutlak moda düşer, bunu bilmek gerekir
            HEALTH[f"sektor_akis_{grup}"] = _gizle(f"UYARI: sektör referansı hesaplanamadı ({len(hatalar)} fon), ilk hata: {hatalar[0] if hatalar else '?'}")
        b = [v["buyukluk_30g"] for v in degerler if v["buyukluk_30g"] is not None]
        y = [v["yatirimci_30g"] for v in degerler if v["yatirimci_30g"] is not None]
        out[grup] = {"referans_fon_sayisi": len(degerler), "hata_sayisi": len(hatalar),
                     "medyan_buyukluk_30g": J(float(np.median(b))) if b else None,
                     "medyan_yatirimci_30g": J(float(np.median(y))) if y else None}
    return out


SINIF_IZLEME_FILE = "output/sinif_izleme.json"
SINIF_ESIK_1A, SINIF_ESIK_3A = 0.2, 0.5     # PPF'yi bu kadar puan geçmeli (1 ay VE 3 ay)
SINIF_OLGUNLUK_IS_GUNU = 10                  # ~2 hafta kesintisiz üstünlük

def _sinif(n, kat, kunye=None):
    """Önce fonun GERÇEK portföyü (Fonoloji künyesi), yoksa isim/kategori kuralları."""
    n, kat = _tr_up(n), _tr_up(kat)
    k = kunye or {}
    if "PARA PIYASASI" in kat or "PARA PIYASASI" in n:
        return "Para piyasası"
    hp, kp, op = k.get("hisse_payi"), k.get("kamu_payi"), k.get("ozel_payi")
    if hp is not None and hp >= 50:
        return "BIST endeks hisse" if ("ENDEKS" in n and "DISI" not in n) else "Hisse (aktif)"
    if "ALTIN" in n or "KIYMETLI MADEN" in kat or "GUMUS" in n or (k.get("altin_payi") or 0) >= 50:
        return "Altın / kıymetli maden"
    if "TUFE" in n or "ENFLASYON" in n:
        return "Enflasyona endeksli"
    if "EUROBOND" in n or "DOVIZ" in n or "DOLAR" in n or "YABANCI BORCLANMA" in n or (k.get("eurobond_payi") or 0) >= 50:
        return "Eurobond / döviz"
    if "HISSE" in n or "HISSE" in kat or any(w in n for w in ("ENERJI", "TEKNOLOJI", "BANKACILIK", "SANAYI", "SURDURULEBILIRLIK", "TEMETTU")) and "BORCLANMA" not in n:
        return "BIST endeks hisse" if ("ENDEKS" in n and "DISI" not in n) else "Hisse (aktif)"
    if "KIRA SERTIFIKA" in n:
        return "Kira sertifikası / katılım"
    borc = "BORCLANMA" in kat or "BORCLANMA" in n or "TAHVIL" in n or "BONO" in n
    if borc:
        if "KISA VADE" in n:
            return "Kısa vadeli borçlanma"
        if (op is not None and op >= 40) or "OZEL SEKTOR" in n:
            return "Özel sektör borçlanma"
        if (kp is not None and kp >= 50) or any(w in n for w in ("KAMU", "DIBS", "DEVLET", "HAZINE")):
            return "Kamu borçlanma (devlet tahvili)"
        return "Borçlanma (karma)"
    if "KATILIM" in kat or "KATILIM" in n:
        return "Kira sertifikası / katılım"
    if "KARMA" in kat or "DEGISKEN" in kat:
        return "Karma / değişken"
    return None

def _getiri_serisi(ser):
    ser = ser.dropna()
    if len(ser) < 2:
        return {}
    son, t = ser.iloc[-1], ser.index[-1]
    def onceki(gun):
        x = ser[ser.index <= t - pd.Timedelta(days=gun)]
        return pct(son, x.iloc[-1]) if len(x) else None
    return {"1a": onceki(30), "3a": onceki(91), "1y": onceki(365)}

TAHVIL_KAMU_ESIK = 50.0   # portföyünün en az bu kadarı devlet kâğıdı olan fon "devlet tahvili ağırlıklı"

def tahvil_adaylari(df, kunye, supheli):
    """Devlet tahvili ağırlıklı, büyük, erişilebilir borçlanma fonları + veri kapsamı."""
    d = df[df["elenen"].isna() & ~df["fund_code"].isin(supheli)].copy()
    d = d[~d["_n"].str.contains("SERBEST|SEPET HESAP|OZEL FON|PARA PIYASASI", regex=True)]
    d = d[d["_n"].str.contains("BORCLANMA|TAHVIL|BONO|KIRA SERTIFIKA|TUFE|ENFLASYON", regex=True)]
    # 1 Ara (hata #31): tahvil modeli TL sabit getirili fonlar içindir — döviz/yabancı/eurobond fonları çıkarılır
    # (TDG = İş Portföy YABANCI Borçlanma Araçları Fonu, modelde "PPF'yi 5,6 puan geçer" diye görünüyordu)
    d = d[~d["_n"].str.contains("YABANCI|DOVIZ|EUROBOND|DOLAR|AVRO|EURO ", regex=True)]
    oz_esik = float({**OZEL_TAHVIL_VARSAYILAN, **(AYAR.get("ozel_tahvil_esik") or {})}.get("pay_pct", 10.0))
    aday, bilinmeyen = [], 0
    for _, x in d.iterrows():
        k = kunye.get(x["fund_code"]) or {}
        if tefas_disi(k):
            continue
        if "kamu_payi" not in k:
            bilinmeyen += 1
            continue
        if (k.get("kamu_payi") or 0) < TAHVIL_KAMU_ESIK or (k.get("buyukluk") or 0) < MIN_FON_BUYUKLUGU:
            continue
        if (k.get("ozel_payi") or 0) > oz_esik:          # 1 Ara: özel sektör borcu sınırı (YFV %15,3)
            continue
        n = x["_n"]
        vade = "uzun" if "UZUN VADE" in n else ("kısa" if "KISA VADE" in n else "orta/belirsiz")
        tur = "enflasyona endeksli" if ("TUFE" in n or "ENFLASYON" in n) else ("kira sertifikası" if "KIRA" in n else "sabit/karma")
        aday.append({"kod": x["fund_code"], "ad": x["name"], "vade_ipucu": vade, "tur": tur,
                     "kamu_payi": k.get("kamu_payi"), "ozel_payi": k.get("ozel_payi"), "nakit_repo_payi": k.get("nakit_repo_payi"),
                     "buyukluk": k.get("buyukluk"), "yatirimci": k.get("yatirimci"), "kurucu": k.get("kurucu"),
                     "satis_valoru": k.get("satis_valoru"), "risk": k.get("risk"), "max_dusus_1y": k.get("max_dusus_1y"),
                     "1a": J(x.get("return_1m")), "3a": J(x.get("return_3m")), "1y": J(x.get("return_1y"))})
    aday.sort(key=lambda a: (-(a["kamu_payi"] or 0), -(a["buyukluk"] or 0)))
    return {"esik_kamu_payi": TAHVIL_KAMU_ESIK, "aday_sayisi": len(aday), "adaylar": aday[:25],
            "portfoyu_bilinmeyen_borclanma_fonu": bilinmeyen,
            "not": "Portföyü bilinmeyen fonlar künye yenilendikçe değerlendirmeye girer."}


def varlik_siniflari(df, kunye, supheli):
    """Paranın gidebileceği her yer aynı panoda: fon sınıfları + mevduat, dolar, gram altın."""
    d = df[df["elenen"].isna()].copy()
    d = d[~d["_n"].str.contains("SERBEST|SEPET HESAP|OZEL FON", regex=True) & ~d["fund_code"].isin(supheli)]
    d = d[~d["fund_code"].map(lambda c: bool((kunye.get(c) or {}).get("tefas_kapali")))]
    d["sinif"] = [_sinif(n, kt, kunye.get(c)) for n, kt, c in
                  zip(d["name"], d.get("fund_type", pd.Series([""] * len(d))).fillna(""), d["fund_code"])]
    d = d[d["sinif"].notna()]
    siniflar = {}
    for snf, g in d.groupby("sinif"):
        buyuk = g[g["fund_code"].map(lambda c: (kunye.get(c) or {}).get("buyukluk") or 0) >= MIN_FON_BUYUKLUGU]
        # sınıf riski: künyesi bilinenlerin 1 yıllık en derin düşüş ortancası
        dd = [kunye[c]["max_dusus_1y"] for c in g["fund_code"] if (kunye.get(c) or {}).get("max_dusus_1y") is not None]
        # sınıf para akışı: ~30 gün önceki büyüklükle karşılaştırılabilen fonların toplamı
        simdi = once = 0.0; n_akis = 0
        sinir = (NOW.date() - timedelta(days=25)).strftime("%Y-%m-%d")
        for c in g["fund_code"]:
            gg = (kunye.get(c) or {}).get("g") or []
            eski = [x for x in gg if x[0] <= sinir]
            if gg and eski:
                simdi += gg[-1][1]; once += eski[-1][1]; n_akis += 1
        siniflar[snf] = {"fon_sayisi": int(len(g)), "buyuk_fon_sayisi": int(len(buyuk)),
                         "medyan_max_dusus_1y": J(float(np.median(dd))) if dd else None,
                         "akis_30g_pct": pct(simdi, once) if once else None, "akis_kapsam": n_akis,
                         "1a": J(g["return_1m"].median()), "3a": J(g["return_3m"].median()), "1y": J(g["return_1y"].median()),
                         "en_iyi_3_buyuk": J(buyuk.sort_values("return_3m", ascending=False)[["fund_code", "name", "return_1m", "return_3m", "return_1y"]].head(3))}
    # fon dışı karşılaştırmalar
    disari = {}
    try:
        disari["Gram altın (fiziki)"] = _getiri_serisi(norm_ohlc(bp.FX("gram-altin").history(period="1y"))["Close"])
    except Exception as e:
        disari["Gram altın (fiziki)"] = {"hata": str(e)[:60]}
    try:
        disari["Dolar (USD/TRY)"] = _getiri_serisi(norm_ohlc(bp.FX("USD").history(period="1y"))["Close"])
    except Exception as e:
        disari["Dolar (USD/TRY)"] = {"hata": str(e)[:60]}
    try:
        ev = _evds_frame("TP.TRY.MT01", yil=1, freq="weekly")      # 1 aya kadar TL mevduat, yıllık %
        r = float(ev.iloc[-1])
        disari["TL mevduat (1 ay, brüt)"] = {"yillik_oran": round(r, 2), "1a": round(r * 30 / 365, 2), "3a": round(r * 91 / 365, 2),
                                            "not": "faiz oranından hesaplanan beklenen getiri, gerçekleşen değil"}
    except Exception as e:
        disari["TL mevduat (1 ay, brüt)"] = {"hata": str(e)[:60]}
    ppf = siniflar.get("Para piyasası") or {}
    ustu = {}
    for ad, v in list(siniflar.items()) + list(disari.items()):
        if ad == "Para piyasası" or not isinstance(v, dict):
            continue
        if None in (v.get("1a"), v.get("3a"), ppf.get("1a"), ppf.get("3a")):
            continue
        f1, f3 = round(v["1a"] - ppf["1a"], 2), round(v["3a"] - ppf["3a"], 2)
        v["ppf_farki_1a"], v["ppf_farki_3a"] = f1, f3
        if f1 >= SINIF_ESIK_1A and f3 >= SINIF_ESIK_3A:
            ustu[ad] = {"fark_1a": f1, "fark_3a": f3}
    # kalıcılık takibi (günde bir kez sayılır)
    iz = {}
    if os.path.exists(SINIF_IZLEME_FILE):
        try:
            iz = json.load(open(SINIF_IZLEME_FILE, encoding="utf-8"))
        except Exception:
            iz = {}
    bugun = NOW.strftime("%Y-%m-%d")
    for ad in ustu:
        k = iz.setdefault(ad, {"gunler": []})
        if bugun not in k["gunler"]:
            k["gunler"].append(bugun)
        k["gunler"] = k["gunler"][-60:]
    json.dump(iz, open(SINIF_IZLEME_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    for ad, v in ustu.items():
        g = iz.get(ad, {}).get("gunler", [])
        # kesintisiz: son kayıtlı günlerin bugüne kadar ardışık iş günleri olması
        ardisik = 0
        gun = pd.Timestamp(NOW.date())
        for t in sorted(g, reverse=True):
            if pd.Timestamp(t) == gun:
                ardisik += 1
                gun = gun - pd.offsets.BDay(1)
            else:
                break
        v["ardisik_is_gunu"] = ardisik
        v["olgun"] = ardisik >= SINIF_OLGUNLUK_IS_GUNU
    return {"siniflar": siniflar, "fon_disi": disari, "para_piyasasi_ustu": ustu,
            "not": "Vergi farkları (fon stopajı, hisse yoğun fon, mevduat, fiziki altın/döviz) karar anında ayrıca hesaplanır."}


def fon_capraz(fonoloji, borsapy_fon):
    """İki bağımsız aktarım hattını karşılaştırır. Fark → HEALTH uyarısı."""
    out = {}
    for c, a in (fonoloji or {}).items():
        b = (borsapy_fon or {}).get(c)
        if not a or not b or not a.get("fiyat") or not b.get("fiyat"):
            continue
        r = {"fonoloji_fiyat": a["fiyat"], "borsapy_fiyat": b["fiyat"],
             "fonoloji_tarih": a["fiyat_tarihi"], "borsapy_tarih": b["fiyat_tarihi"]}
        if a["fiyat_tarihi"] == b["fiyat_tarihi"]:
            fark = pct(a["fiyat"], b["fiyat"])
            r["fark_pct"] = fark
            if fark is not None and abs(fark) > 0.05:
                HEALTH[f"fon_{c}_kaynak_celiskisi"] = (f"UYARI: {c} fiyatı iki kaynakta farklı — fonoloji {a['fiyat']} vs "
                                                        f"borsapy {b['fiyat']} ({fark}%) — aktarım hatası olabilir")
        else:
            r["not"] = "tarihler farklı — biri geriden geliyor"
            HEALTH[f"fon_{c}_tarih_farki"] = f"UYARI: {c} fonoloji {a['fiyat_tarihi']}, borsapy {b['fiyat_tarihi']}"
        out[c] = r
    return out


def onceki_islem_gunu_getirisi(kapanislar, fon_tarihi):
    """Hisse fonunun 'D' tarihli fiyatı, D'den önceki son işlem gününün kapanışıyla hesaplanır (TEFAS).
    Bu yüzden fonun D günkü getirisi, endeksin D'den ÖNCEKİ son işlem günündeki getirisiyle karşılaştırılır.
    kapanislar: [{"t": "YYYY-MM-DD", "k": fiyat}, ...] (tamamlanmış günler)."""
    once = [x for x in kapanislar if x["t"] < fon_tarihi]
    if len(once) < 2:
        return None
    return pct(once[-1]["k"], once[-2]["k"])


def fon_tutarlilik(R):
    """Bağımsız kaynak yok → iç tutarlılık kontrolleri (28 Eyl). Sapma varsa HEALTH'e yazar."""
    fon = R.get("fonlar") or {}
    son_is = onceki_is_gunu(NOW.date())          # 30 Eki: tatile duyarlı
    b30 = R.get("bist30") or {}
    kap = list(b30.get("son_5_kapanis") or [])
    if b30.get("son_bar_kismi_mi"):
        kap = kap[:-1]
    out = {}
    # 9 Kas: diğer fonlar bugünün fiyatını yayınlamışken bir fon geride kalabiliyor (TIE 9 Kas gün boyu 6 Kas'ta kaldı);
    # "son iş günü" ölçüsü bunu yakalamaz → en yeni fon tarihine göre de bakılır (NOT: bildirim açmaz, gündemde görünür)
    en_yeni = max((x["fiyat_tarihi"] for x in fon.values() if x and x.get("fiyat_tarihi")), default=None)
    for c, fb in fon.items():
        if not fb or fb.get("fiyat_tarihi") is None:
            continue
        r = {}
        ft = datetime.strptime(fb["fiyat_tarihi"], "%Y-%m-%d").date()
        yas = (son_is - ft).days
        r["fiyat_yasi_is_gunu"] = yas
        if yas > 1:
            HEALTH[f"fon_{c}_bayat"] = f"UYARI: {c} fiyatı {fb['fiyat_tarihi']} tarihli, son iş günü {son_is} — bayat olabilir"
        elif en_yeni and fb["fiyat_tarihi"] < en_yeni:
            r["akranlardan_geride"] = en_yeni
            HEALTH[f"fon_{c}_geride"] = (f"NOT: {c} fiyatı {fb['fiyat_tarihi']} tarihli, diğer fonlar {en_yeni} — "
                                         "bu fonun yeni fiyatı henüz gelmedi (değeri bir gün geriden)")
        g = fb.get("gunluk_getiri_pct")
        if c in CEPHANE and g is not None and abs(g) > 0.35:
            HEALTH[f"fon_{c}_gunluk_sapma"] = f"UYARI: para piyasası fonu {c} günde %{g} hareket etti (normal ±0,15) — veri şüpheli"
            r["sapma"] = "para piyasası için anormal günlük hareket"
        endeks_gun = onceki_islem_gunu_getirisi(kap, fb["fiyat_tarihi"]) if c in BORSA else None
        if c in BORSA and g is not None and endeks_gun is not None:
            fark = round(g - endeks_gun, 2)
            r["endeks_gun"] = endeks_gun; r["fon_eksi_endeks"] = fark
            if abs(fark) > 1.5:
                HEALTH[f"fon_{c}_takip_sapmasi"] = f"UYARI: {c} günlük %{g}, BIST 30 %{endeks_gun} — {fark} puan sapma, veri veya takip sorunu"
        out[c] = r
    return out


FON_HIST = "output/fon_gecmis.json"

def fon_akis_trend(fonlar):
    """Fon künyesindeki büyüklük ve yatırımcı sayısını günlük kaydeder, ≤30 günlük değişimi hesaplar."""
    hist = {}
    if os.path.exists(FON_HIST):
        try:
            hist = json.load(open(FON_HIST, encoding="utf-8"))
        except Exception:
            hist = {}
    bugun = NOW.strftime("%Y-%m-%d")
    snap = {}
    for c, fb in (fonlar or {}).items():
        bi = (fb or {}).get("bilgi") or {}
        if bi.get("fund_size") and bi.get("investor_count"):
            snap[c] = {"b": bi["fund_size"], "y": bi["investor_count"]}
    if snap:
        hist[bugun] = snap
    hist = dict(sorted(hist.items())[-60:])
    json.dump(hist, open(FON_HIST, "w", encoding="utf-8"), ensure_ascii=False)
    tarihler = sorted(hist)
    esik = (NOW - timedelta(days=30)).strftime("%Y-%m-%d")
    uygun = [t for t in tarihler if t <= esik]
    ref = uygun[-1] if uygun else tarihler[0]
    out = {"referans_tarih": ref, "gun": (NOW.date() - datetime.strptime(ref, "%Y-%m-%d").date()).days}
    for c, v in hist.get(bugun, {}).items():
        r = hist[ref].get(c)
        if r:
            out[c] = {"buyukluk_degisim_pct": pct(v["b"], r["b"]), "yatirimci_degisim_pct": pct(v["y"], r["y"])}
    return out


ARSIV_FILE = "output/gunluk_arsiv.csv"

def _sinif_arsiv(R):
    """Arşive kısa sütunlar: sınıf ortancaları (1a, 3a) — gidişatı izlemek için."""
    kis = {"Para piyasası": "ppf", "Kamu borçlanma (devlet tahvili)": "kamu_borc", "Özel sektör borçlanma": "ozel_borc",
           "Borçlanma (karma)": "karma_borc", "Kısa vadeli borçlanma": "kisa_borc",
           "Enflasyona endeksli": "tufe", "Kira sertifikası / katılım": "katilim", "Altın / kıymetli maden": "altin_fon",
           "Eurobond / döviz": "eurobond", "BIST endeks hisse": "bist_endeks"}
    sn = (((R.get("rakip_tarama") or {}).get("varlik_siniflari") or {}).get("siniflar") or {})
    out = {}
    for ad, k in kis.items():
        v = sn.get(ad) or {}
        out[f"{k}_1a"], out[f"{k}_3a"] = v.get("1a"), v.get("3a")
    tz = (R.get("tetikler") or {}).get("tahvil_zamanlama") or {}
    out["iki_yil_eksi_politika"] = tz.get("iki_yil_eksi_politika")
    verim = {str(x.get("maturity")): x.get("yield") for x in (R.get("tahvil") or []) if isinstance(x, dict)}
    out["tahvil_2y"], out["tahvil_5y"], out["tahvil_10y"] = verim.get("2Y"), verim.get("5Y"), verim.get("10Y")
    for kod, v in ((R.get("pozisyon_takip") or {}).items()):
        if isinstance(v, dict):
            out[f"poz_{kod}_getiri"], out[f"poz_{kod}_fark"] = v.get("getiri_pct"), v.get("fark_puan")
    out["egri_egimi"] = tz.get("egri_egimi_10y_2y")
    out["pka_faiz_beklentisi"] = tz.get("pka_politika_faizi_beklentisi")
    return out

def gunluk_arsiv(R):
    """Her iş günü akşam (18:00 sonrası ilk çalışmada) günün özetini tek satır ekler. Silinmez."""
    if not is_gunu(NOW.date()) or NOW.hour < 18:      # 30 Eki: tatil günü satır yazılmaz (bayat veri)
        return "saat değil"
    T = R.get("tetikler") or {}
    b = R.get("bist100") or {}
    g = R.get("genislik") or {}
    g30 = R.get("genislik_bist30") or {}
    fx = R.get("doviz_altin") or {}
    fon = R.get("fonlar") or {}
    reel = T.get("reel_getiri") or {}
    def fxl(k):
        v = fx.get(k); return v.get("last") if isinstance(v, dict) else None
    satir = {
        "tarih": NOW.strftime("%Y-%m-%d"),
        "bist100": b.get("son_fiyat"), "bist100_gun_pct": b.get("gunluk_degisim_pct"),
        "rsi14": b.get("rsi14_anlik") or b.get("rsi14_tamamlanmis"),
        "bist30": (R.get("bist30") or {}).get("son_fiyat"),
        "banka_gun_pct": (R.get("sektor", {}).get("XBANK") or {}).get("gunluk_degisim_pct"),
        "tum_yukselen_pct": g.get("yukselen_orani_pct"), "tum_taban": g.get("tabana_kilitli"),
        "tum_medyan_pct": g.get("medyan_degisim_pct"), "bist30_yukselen_pct": g30.get("yukselen_orani_pct"),
        "yapay_taban": T.get("yapay_taban_sinyali"), "kamu_alim_proxy": T.get("kamu_alim_proxy"),
        "aofm": T.get("aofm"), "aofm_30g_puan": T.get("aofm_30g_degisim_puan"),
        "politika_faizi": T.get("politika_faizi"),
        "yabanci_ort_oran": (R.get("yabanci") or {}).get("bugun_ort_yabanci_orani"),
        "yabanci_hisse_net_hafta": T.get("yabanci_hisse_net_son_hafta"),
        "brut_rezerv_4h_pct": T.get("brut_rezerv_4hafta_pct"),
        "tufe_aylik": T.get("tufe_aylik"), "dolar_makasi": T.get("dolar_makasi_puan"),
        "usd": fxl("USD"), "gram_altin": fxl("gram-altin"), "brent": fxl("BRENT"),
        "gram_altin_canli": (R.get("gram_altin_canli") or {}).get("canli"),   # 5 Kas: gram_altin bir gün geriden gelir
        "risk_primi_bp": (R.get("risk_primi") or {}).get("prim_bp"),          # 1 Ara: CDS yerine
        "vix": T.get("vix"), "nasdaq_zirveden": T.get("nasdaq_zirveden_pct"),
        # 6 Ara: yeni göstergeler (eşik sınaması için arşivlenir)
        "politika_kaynak": POLITIKA_FAIZI.get("kaynak"),
        "dth_mlr_usd": ((T.get("tl_stres_gosterge") or {}).get("dth") or {}).get("son_mlr_usd"),
        "dth_4h_mlr_usd": ((T.get("tl_stres_gosterge") or {}).get("dth") or {}).get("4hafta_degisim_mlr_usd"),
        "swap_mlr_usd": ((T.get("tl_stres_gosterge") or {}).get("swap_haric_net_rezerv") or {}).get("swap_mlr_usd"),
        "swap_haric_net_mlr_usd": ((T.get("tl_stres_gosterge") or {}).get("swap_haric_net_rezerv") or {}).get("swap_haric_mlr_usd"),
        "kur_capraz_fark_pct": (T.get("kur_capraz") or {}).get("seviye_fark_pct"),
        "bist_capraz_fark_pct": (T.get("bist_capraz") or {}).get("fark_pct"),
        **{f"sinif_{k}": v for k, v in _sinif_arsiv(R).items()},
    }
    for c in FUNDS:
        satir[f"fiyat_{c}"] = (fon.get(c) or {}).get("fiyat")
    for c in CEPHANE:
        satir[f"reel_net_{c}"] = (reel.get(c) or {}).get("reel_net_pct")
    yeni = pd.DataFrame([satir])
    if os.path.exists(ARSIV_FILE):
        eski = pd.read_csv(ARSIV_FILE)
        eski = eski[eski["tarih"] != satir["tarih"]]          # aynı gün tekrar çalışırsa üzerine yaz
        yeni = pd.concat([eski, yeni], ignore_index=True)
    os.makedirs("output", exist_ok=True)
    yeni.to_csv(ARSIV_FILE, index=False)
    return f"{len(yeni)} gün kayıtlı"


def find_monthly_cpi(obj):
    """Enflasyon çıktısında aylık TÜFE değişimini arar."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if any(w in kl for w in ("monthly", "aylik", "aylık", "mom")) and isinstance(v, (int, float)):
                return float(v)
            r = find_monthly_cpi(v)
            if r is not None:
                return r
    if isinstance(obj, list):
        for v in obj:
            r = find_monthly_cpi(v)
            if r is not None:
                return r
    return None

# ---- ANA AKIŞ -------------------------------------------------------------
def tufe_yenile_gerekli(son_tarih, simdi):
    """TÜİK ayın ilk günlerinde (≤8) 10:00'da açıklar. Elimizdeki son TÜFE geçen aydan eskiyse yenile."""
    if not son_tarih or simdi.day > 8 or simdi.hour < 10:
        return False
    ilk = simdi.replace(day=1)
    beklenen = (ilk - timedelta(days=1)).replace(day=1).strftime("%Y-%m-%d")   # geçen ayın 1'i
    return son_tarih < beklenen


_FIYAT_ONBELLEK = {}

def _fiyat_serisi(code):
    """Fonun fiyat serisi (çalışma içi önbellekli): önce Fonoloji (1 yıl), yoksa borsapy (3 ay)."""
    if code not in _FIYAT_ONBELLEK:
        _FIYAT_ONBELLEK[code] = _fiyat_serisi_cek(code)
    return _FIYAT_ONBELLEK[code]

def _fiyat_serisi_cek(code):
    if os.environ.get("FONOLOJI_KEY"):
        try:
            h = fonoloji_get(f"/funds/{code}/history", {"period": "1y"})
            pts = [p for p in (h.get("points") or []) if p.get("price")]
            if pts:
                return pd.Series({pd.Timestamp(p["date"]): float(p["price"]) for p in pts}).sort_index()
        except FonolojiLimit:
            raise
        except Exception:
            FONOLOJI_SAYAC["hata"] += 1
    h = to_dt_index(tefas_cagri(lambda: bp.Fund(code).history(period="3mo")).copy())
    pc = next(c for c in h.columns if str(c).lower() in ("price", "fiyat", "close"))
    return pd.to_numeric(h[pc], errors="coerce").dropna().sort_index()

VERIM_ARSIV = "output/verim_gecmisi.json"
VERIM_EVDS = "output/verim_evds.json"
VERIM_TV = "output/verim_tv.json"
TAHVIL_TANI = "output/tahvil_tani.json"

# ---- TAHVİL FAİZİ YEDEKLERİ (15 Eki) ----------------------------------------
# 14 Eki 15:17'den beri borsapy'nin doviz.com okuyucusu 'Bond table not found' veriyor; sayfa insan gözüyle açık.
# Sıra: (1) borsapy (doviz.com) → (2) doviz.com'u kendimiz okuruz (tablo kimliğine bağlı değil, satır metninden)
# → (3) TradingView (TVC:TR02Y …). Başarısız okumada sayfanın ne döndürdüğü output/tahvil_tani.json'a yazılır.
DOVIZ_TAHVIL_URL = "https://www.doviz.com/tahvil"
TV_TAHVIL = {"2Y": ("TR02Y", "TR2Y"), "5Y": ("TR05Y", "TR5Y"), "10Y": ("TR10Y",)}

def _sayi(x):
    try:
        t = str(x).replace("%", "").replace("\xa0", " ").strip()
        t = t.replace(".", "").replace(",", ".") if "," in t else t
        return float(t)
    except (TypeError, ValueError):
        return None

def tahvil_doviz_kendi():
    import requests
    from bs4 import BeautifulSoup
    r = requests.get(DOVIZ_TAHVIL_URL, timeout=20, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "tr-TR,tr;q=0.9"})
    html = getattr(r, "text", "") or ""
    soup = BeautifulSoup(html, "html.parser")
    tani = {"zaman": NOW.strftime("%Y-%m-%d %H:%M"), "http": getattr(r, "status_code", None), "uzunluk": len(html),
            "baslik": soup.title.get_text(strip=True)[:80] if soup.title else None,
            "tablo_kimlikleri": [t.get("id") for t in soup.find_all("table")][:10],
            "bot_isareti": any(k in html.lower() for k in ("just a moment", "cf-chl", "captcha", "access denied", "attention required"))}
    out = []
    for tr in soup.find_all("tr"):
        hucre = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        if len(hucre) < 2:
            continue
        m = re.search(r"(\d+)\s*YIL", _tr_up(hucre[0]))
        vade = f"{int(m.group(1))}Y" if m else None
        if vade not in ("2Y", "5Y", "10Y") or any(o["maturity"] == vade for o in out):
            continue
        y = _sayi(hucre[1])
        if y is None or not 5 <= y <= 80:
            continue
        out.append({"name": hucre[0], "maturity": vade, "yield": y, "change": None,
                    "change_pct": _sayi(hucre[2]) if len(hucre) > 2 else None, "kaynak": "doviz.com (kendi okuma)"})
    tani["bulunan_vadeler"] = [o["maturity"] for o in out]
    os.makedirs("output", exist_ok=True)
    json.dump(tani, open(TAHVIL_TANI, "w", encoding="utf-8"), ensure_ascii=False)
    if not any(o["maturity"] == "2Y" for o in out):
        raise ValueError(f"doviz.com tahvil sayfası okunamadı (HTTP {tani['http']}, başlık '{tani['baslik']}', "
                         f"bot işareti {tani['bot_isareti']}, tablolar {tani['tablo_kimlikleri']})")
    return out

def _tv_provider():
    try:
        from borsapy._providers.tradingview import get_tradingview_provider
        return get_tradingview_provider()
    except Exception:
        return getattr(bp, "_TEST_TV", None)          # yalnızca test düzeneği (sahte borsapy paket değil)

def _tv_tahvil_seri(vade, period="5d"):
    tv = _tv_provider()
    if tv is None:
        raise ValueError("TradingView sağlayıcısı bulunamadı")
    son_hata = None
    for sem in TV_TAHVIL[vade]:
        try:
            df = tv.get_history(sem, period=period, interval="1d", exchange="TVC")
            col = next((c for c in df.columns if str(c).lower() == "close"), None)
            c = pd.to_numeric(df[col], errors="coerce").dropna() if col is not None else pd.Series(dtype=float)
            if len(c) and 5 <= float(c.iloc[-1]) <= 80:
                return f"TVC:{sem}", c
            son_hata = f"TVC:{sem}: boş ya da makul olmayan veri"
        except Exception as e:
            son_hata = f"TVC:{sem}: {type(e).__name__}: {str(e)[:60]}"
    raise ValueError(son_hata)

def _bilesik(s):
    """15 Eki: TradingView TR tahvil verimi yarıyıllık (tahvil eşdeğeri) — doviz.com/arşivimiz yıllık bileşik.
    Ölçülen fark sabit ~3,3 puandı; (1+s/200)^2−1 dönüşümü farkı ~0,1 puana indiriyor."""
    return round(((1 + float(s) / 200.0) ** 2 - 1) * 100, 3)

def tahvil_tradingview():
    out = []
    for vade in ("2Y", "5Y", "10Y"):
        try:
            sem, c = _tv_tahvil_seri(vade)
        except Exception:
            if vade == "2Y":
                raise
            continue
        son = _bilesik(c.iloc[-1]); onc = _bilesik(c.iloc[-2]) if len(c) > 1 else None
        out.append({"name": f"TR {vade} ({sem}, bileşiğe çevrildi)", "maturity": vade, "yield": round(son, 2),
                    "change": round(son - onc, 4) if onc else None, "change_pct": pct(son, onc) if onc else None, "kaynak": sem})
    return out

def verim_gecmisi_tv():
    """15 Eki: 2 yıllık gösterge faizinin geçmişi TradingView'den (2 yıl). Kendi arşivimizle çakışan günlerde
    karşılaştırılır; ortalama fark ≤1 puan ise 'doğrulandı' sayılır ve faize duyarlılık hesabında kullanılır."""
    sem, c = _tv_tahvil_seri("2Y", period="2y")
    c.index = pd.to_datetime(c.index)
    seri = {d.strftime("%Y-%m-%d"): _bilesik(v) for d, v in c.items()}      # yıllık bileşik (arşivle aynı birim)
    arsiv = json.load(open(VERIM_ARSIV, encoding="utf-8")) if os.path.exists(VERIM_ARSIV) else {}
    ortak = [(seri[d], v.get("2Y")) for d, v in arsiv.items() if d in seri and v.get("2Y") is not None]
    fark = round(sum(abs(a - b) for a, b in ortak) / len(ortak), 2) if ortak else None
    out = {"kod": sem, "birim": "yıllık bileşik (TradingView yarıyıllık verimden çevrildi)", "gozlem": len(seri), "ilk": min(seri) if seri else None, "son": max(seri) if seri else None,
           "arsivle_ortak_gun": len(ortak), "ortalama_fark_puan": fark, "dogrulandi": bool(ortak) and fark <= 1.0,
           "zaman": NOW.strftime("%Y-%m-%d %H:%M"), "seri": seri}
    os.makedirs("output", exist_ok=True)
    json.dump(out, open(VERIM_TV, "w", encoding="utf-8"), ensure_ascii=False)
    if ortak and fark > 1.0:
        HEALTH["verim_tv_dogrulama"] = f"UYARI: TradingView {sem} kendi arşivimizden ortalama {fark} puan farklı — kullanılmadı"
    return {k: v for k, v in out.items() if k != "seri"}

def _makul_verim(vade, v):
    return vade in ("2Y", "5Y", "10Y") and isinstance(v, (int, float)) and not isinstance(v, bool) and 5 <= v <= 80

def verim_arsivi_guncelle(tahvil_listesi):
    """bp.bonds() anlık verimlerini günlük arşive yazar (her çalışma; aynı gün üzerine yazar)."""
    arsiv = {}
    if os.path.exists(VERIM_ARSIV):
        try:
            arsiv = json.load(open(VERIM_ARSIV, encoding="utf-8"))
        except Exception as e:
            HEALTH["verim_arsivi"] = f"UYARI: verim arşivi okunamadı, yeniden başlatıldı ({type(e).__name__})"
            arsiv = {}
    # 15 Eki: 14 Eki 14:17'de kaynak 'çalıştı' ama yanlış sütunu okudu (2Y=3,29) → makul olmayan değer arşive giremez,
    # eski bozuk kayıtlar temizlenir
    temiz = {d: {k: v for k, v in (e or {}).items() if _makul_verim(k, v)} for d, e in arsiv.items()}
    temiz = {d: e for d, e in temiz.items() if e}
    if temiz != arsiv:
        HEALTH["verim_arsivi_temizlik"] = f"NOT: verim arşivinden makul olmayan kayıtlar silindi ({sorted(set(arsiv) - set(temiz)) or 'kısmi'})"
        arsiv = temiz
        os.makedirs("output", exist_ok=True)
        json.dump(arsiv, open(VERIM_ARSIV, "w", encoding="utf-8"), ensure_ascii=False)
    gun = {str(x.get("maturity")): x.get("yield") for x in (tahvil_listesi or [])
           if isinstance(x, dict) and _makul_verim(str(x.get("maturity")), x.get("yield"))}
    if gun:
        arsiv[NOW.strftime("%Y-%m-%d")] = gun
        arsiv = dict(sorted(arsiv.items())[-900:])
        os.makedirs("output", exist_ok=True)
        json.dump(arsiv, open(VERIM_ARSIV, "w", encoding="utf-8"), ensure_ascii=False)
    return {"gun_sayisi": len(arsiv), "ilk": min(arsiv) if arsiv else None, "son": max(arsiv) if arsiv else None}

def _evds_sutun(df, *adlar):
    """9 Eki: borsapy evds_search sütunları gerçekte CODE / NAME_TR / NAME_EN / FREQUENCY_STR / hit_type.
    Eski varsayım (SERIE_CODE / SERIE_NAME) sessizce hiçbir sonucu okumuyordu → ikisini de kabul et."""
    up = {str(c).upper(): c for c in df.columns}
    return next((up[a] for a in adlar if a in up), None)

_IKI_YIL = re.compile(r"(^|[^0-9])(2\s*(YIL|YEAR|Y\b|-YEAR)|24\s*AY|IKI\s*YIL)")
VERIM_ARAMA_TERIMLERI = ("gösterge", "benchmark", "devlet iç borçlanma", "dibs", "tahvil", "bono")
VERIM_TEKRAR_GUN = 7          # bulunamazsa haftada bir yeniden aranır (her saat EVDS kataloğu taranmaz)

def verim_gecmisi_evds():
    """EVDS'de 2 yıllık gösterge tahvil faizi serisini arar; bulursa 1,5 yıllık geçmişi kaydeder.
    9 Eki: (1) sütun adları gerçek API'ye göre düzeltildi; (2) ayarlar.json 'verim_evds_kodu' ile seri elle verilebilir;
    (3) bulunamazsa hata DEĞİL bilgi notu: adaylar dosyaya yazılır (Claude inceler), haftada bir yeniden denenir.
    Etkin süre bu durumda kendi günlük verim arşivimizle birikir (20 hafta)."""
    onceki = {}
    if os.path.exists(VERIM_EVDS):
        try:
            onceki = json.load(open(VERIM_EVDS, encoding="utf-8"))
        except Exception as e:
            HEALTH["verim_evds_okuma"] = f"UYARI: EVDS verim dosyası okunamadı ({type(e).__name__})"
    kod_ayar = AYAR.get("verim_evds_kodu")
    if not kod_ayar and not onceki.get("seri") and onceki.get("son_deneme"):
        try:
            gecen = (NOW.date() - datetime.strptime(onceki["son_deneme"][:10], "%Y-%m-%d").date()).days
        except Exception:
            gecen = VERIM_TEKRAR_GUN
        if gecen < VERIM_TEKRAR_GUN:
            return {k: v for k, v in onceki.items() if k != "seri"} | {"durum": f"bulunamadı; {VERIM_TEKRAR_GUN - gecen} gün sonra yeniden aranacak"}
    adaylar, gruplar, secilen = [], [], None
    if kod_ayar:
        secilen = (str(kod_ayar), "ayarlar.json (elle verildi)")
    else:
        for terim in VERIM_ARAMA_TERIMLERI:
            try:
                df = evds_cagir(bp.evds_search, terim, scope="series")
            except Exception as e:
                adaylar.append(f"[{terim}: {type(e).__name__}: {str(e)[:60]}]")
                continue
            if df is None or not len(df):
                continue
            cc = _evds_sutun(df, "CODE", "SERIE_CODE")
            nc = _evds_sutun(df, "NAME_TR", "SERIE_NAME", "NAME")
            ec = _evds_sutun(df, "NAME_EN", "SERIE_NAME_ENG")
            fc = _evds_sutun(df, "FREQUENCY_STR")
            gc = _evds_sutun(df, "DATAGROUP_TR")
            if not cc or not nc:
                adaylar.append(f"[{terim}: beklenmeyen sütunlar {list(df.columns)[:6]}]")
                continue
            for _, r in df.head(40).iterrows():
                ad, ad_en = str(r[nc]), (str(r[ec]) if ec else "")
                frek = str(r[fc]) if fc else ""
                adaylar.append(f"{r[cc]} | {ad} | {frek}")
                if gc and str(r[gc]) not in gruplar:
                    gruplar.append(str(r[gc]))
                n = _tr_up(ad + " " + ad_en)
                if secilen is None and _IKI_YIL.search(n) and ("GOSTERGE" in n or "BENCHMARK" in n):
                    secilen = (r[cc], ad)
            if secilen:
                break
    if not secilen:
        out = {"kod": None, "seri": {}, "adaylar": adaylar[:80], "veri_gruplari": gruplar[:30],
               "son_deneme": NOW.strftime("%Y-%m-%d %H:%M"), "dogrulandi": False}
        os.makedirs("output", exist_ok=True)
        json.dump(out, open(VERIM_EVDS, "w", encoding="utf-8"), ensure_ascii=False)
        HEALTH["verim_evds"] = (f"NOT: EVDS'de 2 yıllık gösterge faiz serisi bulunamadı ({len(adaylar)} aday incelendi; "
                                f"liste output/verim_evds.json). Faize duyarlılık kendi günlük verim arşivimizle birikiyor; "
                                f"o zamana kadar kaba tahmin kullanılır")
        return {k: v for k, v in out.items() if k != "seri"}
    start = (NOW - timedelta(days=550)).strftime("%Y-%m-%d")
    df = evds_cagir(bp.evds_series, secilen[0], start=start, frequency="daily")
    df = df.to_frame() if isinstance(df, pd.Series) else df
    df = to_dt_index(df.copy())
    num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    ser = df[num[0]].dropna()
    if len(ser) < 60 or not (5 <= float(ser.iloc[-1]) <= 80):     # makullük: TL 2Y verim puan cinsinden
        raise ValueError(f"seçilen seri ({secilen[0]}) makul değil: {len(ser)} gözlem, son değer {float(ser.iloc[-1]) if len(ser) else None}")
    out = {"kod": secilen[0], "ad": secilen[1], "seri": {d.strftime("%Y-%m-%d"): J(v) for d, v in ser.items()},
           "adaylar": adaylar[:15], "son_deneme": NOW.strftime("%Y-%m-%d %H:%M"),
           "zaman": NOW.strftime("%Y-%m-%d %H:%M"), "dogrulandi": False}
    json.dump(out, open(VERIM_EVDS, "w", encoding="utf-8"), ensure_ascii=False)
    return out

def _verim_serisi():
    """2 yıllık verim serisi: EVDS geçmişi + kendi arşivimiz (çakışan günlerde arşiv)."""
    s, evds_var, arsiv_var, tv_var = {}, False, False, False
    if os.path.exists(VERIM_TV):                       # 15 Eki: doğrulanmış TradingView geçmişi
        try:
            t = json.load(open(VERIM_TV, encoding="utf-8"))
            if t.get("dogrulandi") and t.get("seri"):
                s.update(t["seri"]); tv_var = True
        except Exception as e:
            HEALTH["verim_tv_okuma"] = f"UYARI: TradingView verim dosyası okunamadı ({type(e).__name__})"
    if os.path.exists(VERIM_EVDS):
        try:
            e = json.load(open(VERIM_EVDS, encoding="utf-8")).get("seri") or {}
            s.update(e); evds_var = bool(e)
        except Exception as e:
            HEALTH["verim_evds_okuma"] = f"UYARI: EVDS verim dosyası okunamadı ({type(e).__name__})"
    if os.path.exists(VERIM_ARSIV):
        for d, v in json.load(open(VERIM_ARSIV, encoding="utf-8")).items():
            if v.get("2Y") is not None:
                s[d] = v["2Y"]; arsiv_var = True
    kaynak = " + ".join(k for k, v in (("TradingView", tv_var), ("EVDS", evds_var), ("arşiv", arsiv_var)) if v) or "yok"
    ser = pd.Series({pd.Timestamp(d): float(v) for d, v in s.items() if v is not None}, dtype=float).sort_index()
    return ser, kaynak

# --- faize duyarlılık (etkin süre) ve senaryo matematiği ---
SURE_KABA = {"kısa": (0.3, 0.7), "orta/belirsiz": (1.0, 2.5), "uzun": (3.0, 5.0)}   # yıl, kategori kaba aralığı
SENARYO_DY = [-3, -2, -1, 0, 1, 2]       # puan; 3 aylık ufukta 2 yıllık faiz değişimi
TAHVIL_UCRET, PPF_UCRET = 1.5, 1.0       # yıllık yönetim ücreti varsayımı (%)

def etkin_sure(fiyat, verim):
    """Haftalık fon getirisi ~ a − D·Δverim regresyonu. D (yıl) = faiz 1 puan değişince fiyatın % değişimi."""
    f = fiyat.resample("W-FRI").last().dropna()
    y = verim.resample("W-FRI").last().dropna()
    df = pd.concat({"r": f.pct_change(), "dy": y.diff() / 100.0}, axis=1).dropna()
    df = df[-52:]
    if len(df) < 20 or df["dy"].std() == 0:
        return {"sure_yil": None, "gozlem": int(len(df)), "not": f"veri yetersiz ({len(df)} hafta; en az 20 gerekli)"}
    x, r = df["dy"].values, df["r"].values
    b = float(np.cov(x, r, ddof=0)[0, 1] / np.var(x))
    a = float(r.mean() - b * x.mean())
    tahmin = a + b * x
    r2 = float(1 - ((r - tahmin) ** 2).sum() / ((r - r.mean()) ** 2).sum()) if ((r - r.mean()) ** 2).sum() else 0.0
    D = -b
    guven = "iyi" if r2 >= 0.5 else ("orta" if r2 >= 0.2 else "zayıf")
    if D < 0 or D > 15:
        guven = "güvenilmez"
    return {"sure_yil": round(D, 2), "r2": round(r2, 2), "gozlem": int(len(df)), "guven": guven}

def tahvil_senaryo(sure, verim_2y, aofm, tasima_duzeltme=0.0):
    """3 aylık ufuk: tahvil fonu = taşıma (verim − ücret) − süre × Δverim; para piyasası = (fiili faiz − ücret + Δ/2).
    Varsayımlar sabit ve çıktıya yazılır; amaç büyüklük sırasını görmek, kesin tahmin değil."""
    tasima = (verim_2y - TAHVIL_UCRET + (tasima_duzeltme or 0.0)) * 0.25     # 30 Eki: gerçekleşenle kalibre
    ppf0 = (aofm - PPF_UCRET) * 0.25
    tablo = []
    for dy in SENARYO_DY:
        fon = round(tasima - sure * dy, 2)
        ppf = round(ppf0 + (dy / 2) * 0.25, 2)
        tablo.append({"verim_degisimi_puan": dy, "tahvil_fonu_3a_pct": fon, "para_piyasasi_3a_pct": ppf, "fark_puan": round(fon - ppf, 2)})
    payda = sure + 0.125
    basabas = round((tasima - ppf0) / payda, 2) if payda else None
    return {"ufuk": "3 ay", "senaryolar": tablo,
            "basabas_verim_degisimi_puan": basabas,
            "basabas_okuma": (f"2 yıllık faiz 3 ayda {basabas:+} puandan daha fazla düşerse tahvil fonu para piyasasını geçer"
                              if basabas is not None and basabas < 0 else
                              f"2 yıllık faiz 3 ayda {basabas:+} puandan daha az yükselirse tahvil fonu para piyasasını geçer"),
            "varsayimlar": {"tasima": f"2Y verim %{verim_2y} − yıllık ücret %{TAHVIL_UCRET}"
                                      + (f" {tasima_duzeltme:+.2f} puan kalibrasyon (gerçekleşen getiriden)" if tasima_duzeltme else ""),
                            "para_piyasasi": f"fiili faiz %{aofm} − ücret %{PPF_UCRET}; faiz değişiminin ortalama yarısı yansır",
                            "fiyat_etkisi": "anlık ve doğrusal (süre × Δverim); vergi her ikisinde aynı (%17,5) olduğu için brüt kıyas"}}

TAHVIL_ANALIZ_N = 8      # aday listesinden analiz edilecek en fazla fon (Fonoloji: fon başına 1 kayıt)

def tahvil_analiz(R):
    """Portföydeki tahvil fonları + en iyi adaylar için etkin süre ve senaryo tablosu."""
    verim, kaynak = _verim_serisi()
    tz = (R.get("tetikler") or {}).get("tahvil_zamanlama") or {}
    v2 = tz.get("iki_yil_verim")
    if v2 is None:
        v2 = next((x.get("yield") for x in (R.get("tahvil") or []) if isinstance(x, dict) and str(x.get("maturity")) == "2Y"), None)
    aofm = ((R.get("tcmb") or {}).get("aofm") or {}).get("oran") or POLITIKA_FAIZI["oran"]
    adaylar = (((R.get("rakip_tarama") or {}).get("tahvil_adaylari") or {}).get("adaylar") or [])
    vade_map = {a["kod"]: a.get("vade_ipucu", "orta/belirsiz") for a in adaylar}
    kodlar = list(dict.fromkeys(list(TAHVIL) + [a["kod"] for a in adaylar if a.get("vade_ipucu") != "kısa"][:TAHVIL_ANALIZ_N]))
    out = {"verim_kaynagi": kaynak, "verim_gozlem_gun": int(len(verim)), "iki_yil_verim": v2, "fiili_faiz": aofm, "fonlar": {}}
    for kod in kodlar:
        if butce_doldu() and kod not in TAHVIL:     # 12 Eki: portföydeki tahvil fonu her zaman, adaylar bütçe varsa
            out.setdefault("atlanan", []).append(kod)
            continue
        try:
            fiyat = _fiyat_serisi(kod)
            es = etkin_sure(fiyat, verim) if len(verim) else {"sure_yil": None, "not": "verim geçmişi yok"}
            vade = vade_map.get(kod, "orta/belirsiz")
            if es.get("sure_yil") is not None and es.get("guven") in ("iyi", "orta"):
                sure, sure_kaynak = es["sure_yil"], f"tahmin (regresyon, R²={es.get('r2')}, {es.get('gozlem')} hafta)"
            else:
                lo, hi = SURE_KABA.get(vade, SURE_KABA["orta/belirsiz"])
                sure, sure_kaynak = round((lo + hi) / 2, 2), f"KABA TAHMİN ({vade} vade kategorisi: {lo}-{hi} yıl) — {es.get('not') or es.get('guven')}"
            # 30 Eki: taşıma kalibrasyonu (gerçekleşen getiri ↔ model) — kıyas: pozisyon kuralındaki fon ya da ilk cephane fonu
            kalib, duz = None, 0.0
            kiyas_kod = (POZISYON_KURALLARI.get(kod) or {}).get("kiyas") or (CEPHANE[0] if CEPHANE else None)
            if v2 is not None and kiyas_kod and len(verim):
                try:
                    kalib = tasima_kalibrasyon(fiyat, _fiyat_serisi(kiyas_kod), verim, sure, v2, aofm)
                    kalib["kiyas"] = kiyas_kod
                    if kalib.get("uygulandi"):
                        duz = kalib["duzeltme_yillik_puan"]
                        if kod in TAHVIL and abs(duz) >= 3:
                            HEALTH[f"kalibrasyon_{kod}"] = (f"NOT: {kod} için model taşıma varsayımı gerçekleşenden {duz:+.1f} puan/yıl "
                                                            "sapıyor — senaryo tablosu gerçekleşen getiriye göre düzeltildi")
                except FonolojiLimit:
                    raise
                except Exception as e:
                    kalib = {"hata": f"{type(e).__name__}: {str(e)[:80]}"}
            out["fonlar"][kod] = {"portfoyde": kod in TAHVIL, "etkin_sure": es, "kullanilan_sure_yil": sure,
                                  "sure_kaynagi": sure_kaynak, "kalibrasyon": kalib,
                                  "senaryo": tahvil_senaryo(sure, v2, aofm, duz) if v2 is not None else {"not": "2Y verim yok"},
                                  "senaryo_kalibrasyonsuz_basabas": (tahvil_senaryo(sure, v2, aofm)["basabas_verim_degisimi_puan"]
                                                                     if v2 is not None and duz else None)}
        except FonolojiLimit:
            out["fonlar"][kod] = {"not": "Fonoloji hız sınırı — sonraki ağır çalışmada"}
        except Exception as e:
            out["fonlar"][kod] = {"hata": f"{type(e).__name__}: {str(e)[:80]}"}
            HEALTH[f"tahvil_analiz_{kod}"] = f"UYARI: {kod} tahvil analizi yapılamadı ({type(e).__name__})"
    return out


OZEL_TAHVIL_FILE = "output/ozel_tahvil_gecmis.json"
OZEL_TAHVIL_VARSAYILAN = {"pay_pct": 10.0, "artis_puan": 5.0, "onay_artis_puan": 2.0}
OZEL_TAHVIL_ONAY_GUN = 35   # 13 Ara: "gördüm" işareti bu kadar gün geçerli (30 günlük pencere o sürede kayar)


def ozel_tahvil_kontrol(R):
    """20 Eki (hata #25): elimizdeki para piyasası ve tahvil fonlarının içindeki ÖZEL SEKTÖR TAHVİLİ payı.
    Fon krizinde temerrüt riski bu kanaldan gelir; çıkışlarda yönetici önce kolay satılanı satar → pay yükselir
    (IJV, 30 Eyl → 1 Eki: %15,7 → %22,8). Alarm: pay > eşik (vars. %10) YA DA son 30 günün en düşüğüne göre
    ≥ artış eşiği (vars. 5 puan). Payın %75'ine gelince bildirimsiz not. Geçmiş: output/ozel_tahvil_gecmis.json."""
    esik = dict(OZEL_TAHVIL_VARSAYILAN)
    esik.update(AYAR.get("ozel_tahvil_esik") or {})
    bugun = NOW.strftime("%Y-%m-%d")
    try:
        with open(OZEL_TAHVIL_FILE, encoding="utf-8") as f:
            gecmis = json.load(f)
    except Exception:
        gecmis = {}
    if not isinstance(gecmis, dict):
        gecmis = {}
    simdi, eksik = {}, []
    for c in list(CEPHANE) + list(TAHVIL):
        pf = ((R.get("fonlar") or {}).get(c) or {}).get("portfoy")
        v = pf.get("corporate_bond") if isinstance(pf, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            simdi[c] = round(float(v), 2)
        else:
            eksik.append(c)
    if simdi:
        gecmis[bugun] = {**(gecmis.get(bugun) or {}), **simdi}
    alt90 = (NOW - pd.Timedelta(days=90)).strftime("%Y-%m-%d")
    gecmis = {t: v for t, v in sorted(gecmis.items()) if t >= alt90 and isinstance(v, dict)}
    os.makedirs("output", exist_ok=True)
    with open(OZEL_TAHVIL_FILE, "w", encoding="utf-8") as f:
        json.dump(gecmis, f, ensure_ascii=False, indent=1)
    alt30 = (NOW - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    out = {}
    for c, pay in simdi.items():
        onceki = [v[c] for t, v in gecmis.items()
                  if alt30 <= t < bugun and isinstance(v.get(c), (int, float)) and not isinstance(v.get(c), bool)]
        en_dusuk = min(onceki) if onceki else None
        artis = round(pay - en_dusuk, 2) if en_dusuk is not None else None
        if pay > esik["pay_pct"]:
            durum = "YÜKSEK PAY"
        elif artis is not None and artis >= esik["artis_puan"]:
            durum = "HIZLI ARTIŞ"
        else:
            durum = "OK"
        out[c] = {"ozel_tahvil_payi_pct": pay, "30g_en_dusuk_pct": en_dusuk, "artis_puan": artis,
                  "gozlem_gun": len(onceki), "durum": durum}
        # 13 Ara: kullanıcı hızlı artışı gördü ve 'bekle' dedi → işaretli seviye + onay_artis_puan'a ya da
        # pay eşiğine kadar bildirim yok (NOT). Yüksek pay (> pay_pct) hiçbir zaman susturulmaz.
        onay = ((AYAR.get("ozel_tahvil_onay") or {}).get(c)) or None
        if onay:
            try:
                yas = (pd.Timestamp(bugun) - pd.Timestamp(onay["tarih"])).days
            except Exception:
                yas = None
            yeniden = round(min(float(onay["seviye"]) + float(esik["onay_artis_puan"]), float(esik["pay_pct"])), 2)
            gecerli = yas is not None and 0 <= yas <= OZEL_TAHVIL_ONAY_GUN
            out[c]["onay"] = {"seviye": onay["seviye"], "tarih": onay["tarih"], "yeniden_uyari_pct": yeniden,
                              "gecerli": gecerli}
            if durum == "HIZLI ARTIŞ" and gecerli and pay < yeniden:
                durum = out[c]["durum"] = "ONAYLANDI"
                HEALTH[f"ozel_tahvil_{c}"] = (f"NOT: {c} özel sektör tahvili payı %{pay} (30 günde +{artis} puan) — "
                                             f"{onay['tarih']} 'gördüm' işaretli (%{onay['seviye']}); "
                                             f"%{yeniden} olursa yeniden uyarır")
        if durum in ("YÜKSEK PAY", "HIZLI ARTIŞ"):
            HEALTH[f"ozel_tahvil_{c}"] = (f"UYARI: {c} içindeki özel sektör tahvili payı %{pay}"
                                         + (f" (30 günün en düşüğüne göre +{artis} puan)" if artis is not None else "")
                                         + f" — eşik %{esik['pay_pct']} / +{esik['artis_puan']} puan → fonu değiştirmeyi değerlendir"
                                         + " (karar 'bekle' ise: ayarlar.json → ozel_tahvil_onay)")
        elif durum == "ONAYLANDI":
            pass
        elif pay >= 0.75 * esik["pay_pct"]:
            HEALTH[f"ozel_tahvil_{c}_yakin"] = f"NOT: {c} özel sektör tahvili payı %{pay}, eşiğe (%{esik['pay_pct']}) yaklaşıyor"
    return {"esikler": esik, "fonlar": out, "veri_yok": eksik,
            "not": "Para piyasası/tahvil fonlarımızda şirket tahvili payı (temerrüt kanalı); 'izleme' fonları dahil değil"}


def pozisyon_takip():
    """ayarlar.json → pozisyon_kurallari: alıştan bu yana getiri, kıyas fonla fark ve kuralların durumu.
    Bir kural tetiklenirse sağlık raporuna UYARI yazar → bildirim gelir."""
    out = {}
    bugun = NOW.strftime("%Y-%m-%d")
    for kod, k in POZISYON_KURALLARI.items():
        try:
            s1, s2 = _fiyat_serisi(kod), _fiyat_serisi(k["kiyas"])
            g = pd.Timestamp(k["giris_tarihi"])
            a1, a2 = s1[s1.index >= g], s2[s2.index >= g]
            if a1.empty or a2.empty:
                out[kod] = {"durum": "BEKLİYOR", "not": "giriş tarihinden sonraki fiyat henüz yok"}
                continue
            # 7 Eki (kontrol D2): banka teyitli giriş fiyatı varsa o esas; yoksa alım tarihinden sonraki ilk fiyat (tahmini)
            giris = float(k["giris_fiyati"]) if k.get("giris_fiyati") else float(a1.iloc[0])
            get1, get2 = pct(a1.iloc[-1], giris), pct(a2.iloc[-1], a2.iloc[0])
            fark = round(get1 - get2, 2)
            bas_pf = k.get("baslangic_politika_faizi")
            indirim = bool(bas_pf is not None and POLITIKA_FAIZI["oran"] < bas_pf)
            gz = k.get("goreli_zarar_puan")        # 19 Eki: kıyas fona göre zarar sınırı (puan, ≤ 0)
            durum, mesaj = "İZLEMEDE", None
            if get1 <= k["zarar_siniri_pct"]:
                durum = "ZARAR SINIRI"
                mesaj = f"{kod} alıştan bu yana %{get1} — zarar sınırı (%{k['zarar_siniri_pct']}) aşıldı: çık ve değerlendir"
            elif gz is not None and fark <= gz:
                durum = "GÖRELİ ZARAR SINIRI"
                mesaj = (f"{kod} {k['kiyas']}'in {fark} puan gerisinde — göreli zarar sınırı ({gz} puan) aşıldı: "
                         f"{k['kiyas']}'e dönüş değerlendir")
            elif bugun >= k["kar_tarihi"]:
                durum = "BAŞARILI" if fark >= k["kar_sarti_puan"] else "KÂR ŞARTI SAĞLANMADI"
                mesaj = f"{kod} kâr tarihi geldi: {k['kiyas']}'e göre {fark:+} puan (şart +{k['kar_sarti_puan']}) → {durum}"
            elif bugun >= k["zaman_duragi_tarihi"] and fark < 0 and not indirim:
                durum = "ZAMAN DURAĞI"
                mesaj = (f"{kod} zaman durağı: {k['zaman_duragi_tarihi']} geçti, faiz indirimi başlamadı ve "
                         f"{k['kiyas']}'in {fark} puan gerisinde → {k['kiyas']}'e dönüş değerlendir")
            if durum == "İZLEMEDE" and get1 <= 0.75 * k["zarar_siniri_pct"]:
                HEALTH[f"pozisyon_{kod}_yakin"] = (f"NOT: {kod} zarar sınırına yaklaşıyor: alıştan bu yana %{get1} "
                                                    f"(sınır %{k['zarar_siniri_pct']})")
            if durum == "İZLEMEDE" and gz is not None and gz < 0 and fark <= 0.75 * gz:
                HEALTH[f"pozisyon_{kod}_goreli_yakin"] = (f"NOT: {kod} göreli zarar sınırına yaklaşıyor: {k['kiyas']}'e göre "
                                                           f"{fark} puan (sınır {gz} puan)")
            out[kod] = {"giris_tarihi": k["giris_tarihi"], "giris_fiyati": J(giris),
                        "giris_fiyati_kaynak": "banka (ayarlar.json)" if k.get("giris_fiyati") else "tahmini (alım sonrası ilk fiyat)",
                        "son_fiyat": J(a1.iloc[-1]),
                        "son_fiyat_tarihi": a1.index[-1].strftime("%Y-%m-%d"), "getiri_pct": get1,
                        "kiyas": k["kiyas"], "kiyas_getiri_pct": get2, "fark_puan": fark,
                        "zarar_sinirina_mesafe_puan": round(get1 - k["zarar_siniri_pct"], 2),
                        "goreli_sinira_mesafe_puan": round(fark - gz, 2) if gz is not None else None,
                        "faiz_indirimi_basladi": indirim, "durum": durum, "kurallar": k}
            if mesaj:
                HEALTH[f"pozisyon_{kod}"] = "UYARI: POZİSYON KURALI — " + mesaj
        except FonolojiLimit:
            HEALTH[f"pozisyon_{kod}"] = "NOT: Fonoloji hız sınırı — pozisyon takibi sonraki ağır çalışmada"
        except Exception as e:
            HEALTH[f"pozisyon_{kod}"] = f"UYARI: pozisyon takibi hesaplanamadı ({type(e).__name__}: {str(e)[:60]})"
    return out



# ---- 30 EKİM: PİYASA TAKVİMİ, KÜRESEL PARA AKIŞI, USDT PRİMİ, KALİBRASYON ----------------
def _tufe_gunu(y, m):
    """TÜİK TÜFE'yi ayın 3'ünde açıklar; hafta sonu/tatilse sonraki iş günü."""
    d = date(y, m, 3)
    while not is_gunu(d):
        d += timedelta(days=1)
    return d

def piyasa_takvimi():
    """Bugün/yarın piyasa durumu, sonraki tatil, PPK ve TÜFE tarihleri. Yarın tatil/yarım günse NOT düşer."""
    bugun = NOW.date(); bs = bugun.strftime("%Y-%m-%d")
    def durum(d):
        if d.weekday() >= 5:
            return "hafta sonu"
        return {"tam": "TATİL (piyasa kapalı)", "yarim": "YARIM GÜN (öğleden sonra kapalı)"}.get(
            TATILLER.get(d.strftime("%Y-%m-%d")), "normal iş günü")
    ilk_hafta_ici = bugun + timedelta(days=1)
    while ilk_hafta_ici.weekday() >= 5:
        ilk_hafta_ici += timedelta(days=1)
    sonraki_tatil = next(({"tarih": d, "tur": t, "kalan_gun": (datetime.strptime(d, "%Y-%m-%d").date() - bugun).days}
                          for d, t in sorted(TATILLER.items())
                          if d > bs and datetime.strptime(d, "%Y-%m-%d").weekday() < 5), None)
    t = _tufe_gunu(bugun.year, bugun.month)
    if t < bugun:
        t = _tufe_gunu(bugun.year + (bugun.month == 12), bugun.month % 12 + 1)
    sonraki_ppk = next((d for d in PPK_TAKVIMI if d >= bs), None)
    out = {"bugun": durum(bugun), "sonraki_hafta_ici_gun": {"tarih": ilk_hafta_ici.strftime("%Y-%m-%d"), "durum": durum(ilk_hafta_ici)},
           "sonraki_is_gunu": sonraki_is_gunu(bugun).strftime("%Y-%m-%d"), "sonraki_tatil": sonraki_tatil,
           "sonraki_ppk": sonraki_ppk, "sonraki_tufe": t.strftime("%Y-%m-%d"),
           "tatil_listesi_son_tarih": max(TATILLER) if TATILLER else None}
    olay = [{"tarih": t.strftime("%Y-%m-%d"), "olay": "TÜFE (aylık enflasyon) 10:00"}]
    if sonraki_ppk:
        olay.append({"tarih": sonraki_ppk, "olay": "TCMB PPK faiz kararı 14:00"})
    if sonraki_tatil:
        olay.append({"tarih": sonraki_tatil["tarih"], "olay": "Borsa " + ("kapalı" if sonraki_tatil["tur"] == "tam" else "yarım gün")})
    out["yaklasan_olaylar"] = sorted(olay, key=lambda x: x["tarih"])
    yd = TATILLER.get(ilk_hafta_ici.strftime("%Y-%m-%d"))
    if yd:
        HEALTH["piyasa_takvimi_yarin"] = (f"NOT: {ilk_hafta_ici:%d.%m} borsa ve fon piyasası "
                                          + ("KAPALI" if yd == "tam" else "YARIM GÜN") + " — fon emirlerini bugün 13:30'dan önce ver")
    if out["tatil_listesi_son_tarih"] and out["tatil_listesi_son_tarih"] < (bugun + timedelta(days=60)).strftime("%Y-%m-%d"):
        HEALTH["piyasa_takvimi_liste"] = (f"NOT: tatil listesi {out['tatil_listesi_son_tarih']} tarihinde bitiyor — "
                                          "ayarlar.json 'tatiller' ile yeni yılın tatillerini ekle")
    pf_ppk = POLITIKA_FAIZI.get("sonraki_ppk")
    if sonraki_ppk and pf_ppk and pf_ppk >= bs and pf_ppk != sonraki_ppk:
        HEALTH["piyasa_takvimi_ppk"] = (f"NOT: ayarlar.json politika_faizi.sonraki_ppk ({pf_ppk}) PPK takvimindeki "
                                        f"sıradaki toplantıyla ({sonraki_ppk}) uyuşmuyor — kontrol et")
    return out

# ---- 25 ARALIK: DÜNYA TURU (kullanıcı: "kapsam geniş olsun ama hedef şaşmasın, dağılmayalım, halüsinasyon olmasın") ----
# YALNIZ BİLGİ: hiçbir alarm, sinyal ya da al-sat kuralı bu bölümü okumaz (tests/test_senaryo.py bölüm 11 denetler).
# (1) Olay takvimi (ayarlar.json → olay_takvimi): kaynağı yazılmamış, paramızın hangi parçasını etkilediği belli olmayan kayıt
#     içeri alınmaz; resmî kaynak yoksa iki ayrı yayın şart. (2) Dört sessiz ölçüm: günde iki kez okunur, telefonu çaldıramaz.
#     Bir ölçüm ancak geçmiş sınavını geçerse VE kullanıcı onaylarsa alarma bağlanır. İlk sınav (25 Ara, 2011–2026): sert hareketten
#     1 ve 3 ay sonraki altın/dolar getirisi, 32 deneme → anlamlı öncü etki 0. Dördü de sessiz kalır.
DUNYA_ETKI = ("altın", "dolar", "fonlar", "mevduat")            # elimizdeki para; hiçbirine dokunmayan olay takvime giremez
RESMI_ALAN = ("federalreserve.gov", "bls.gov", "ecb.europa.eu", "boj.or.jp", "tcmb.gov.tr", "tuik.gov.tr", "resmigazete.gov.tr", "spk.gov.tr")
OLAY_PENCERE_GUN, OLAY_TAZE_GUN = 14, 45                        # kaç gün önceden görünür · tarihi en geç kaç günde bir doğrulanmalı
DUNYA_OLCUM = {   # ad: (Yahoo simgesi, ne ölçer, paramızın hangi parçası)
    "yen": ("JPY=X", "1 dolar kaç yen (hızlı düşüş: yen değerleniyor, dünyada riskten kaçış olabilir)", ["altın", "dolar"]),
    "avro": ("EURUSD=X", "1 avro kaç dolar", ["altın", "dolar"]),
    "bakir": ("HG=F", "Bakır, dolar/libre (dünya ve Çin büyümesinin göstergesi)", ["altın"]),
    "dogalgaz": ("TTF=F", "Avrupa doğalgazı, avro/MWh (Türkiye'nin enerji faturası ve enflasyonu)", ["fonlar", "mevduat"])}
OLCUM_OLAGAN_DISI = 98.0                                        # 5 günlük hareket, son bir yıldaki hareketlerin bu yüzdesinden büyükse

def olay_ret(x):
    """Olay takvimi kaydı neden alınmaz? None: kayıt geçerli."""
    try:
        gun = [date.fromisoformat(t) for t in x["tarihler"]]
        date.fromisoformat(x["dogrulandi"])
        alan = {re.match(r"https://(?:www\.)?([a-z0-9.-]+\.[a-z]+)(?:/|$)", u).group(1) for u in x["kaynak"]}
        if not gun or not x["olay"].strip():
            return "adı ya da tarihi boş"
        etki = set(x["etki"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return "eksik ya da bozuk alan"
    if any(g.weekday() >= 5 for g in gun):
        return "tarih hafta sonuna düşüyor"
    if not etki or not etki <= set(DUNYA_ETKI):
        return "paramızın hangi parçasını etkilediği yazılmamış"
    if len(alan) < 2 and not any(a == r or a.endswith("." + r) for a in alan for r in RESMI_ALAN):
        return "resmî kaynak ya da iki ayrı yayın yok"
    return None

def dunya_olcum(onceki):
    """Dört sessiz ölçüm. Okunamayanın eski değeri 'güncel' diye taşınmaz; 3 iş günü okunamazsa arıza sayılır (22 Ara: arızalar sessiz kalmaz)."""
    bugun, out = NOW.strftime("%Y-%m-%d"), {}
    for ad, (simge, acik, etki) in DUNYA_OLCUM.items():
        def oku(simge=simge):
            c = norm_ohlc(yf.download(simge, period="400d", interval="1d", auto_adjust=False, progress=False))["Close"].dropna()
            c = c[c > 0]
            yas = (NOW.date() - c.index[-1].date()).days
            if yas > 4:
                raise ValueError(f"son veri {yas} gün önce ({c.index[-1]:%Y-%m-%d})")
            h = (c.pct_change(5) * 100).dropna()
            gecmis = h.iloc[:-1].tail(250).abs()
            yuzdelik = round(float((gecmis < abs(h.iloc[-1])).mean() * 100), 1) if len(gecmis) >= 120 else None
            return {"son": J(c.iloc[-1]), "tarih": f"{c.index[-1]:%Y-%m-%d}", "gun_pct": pct(c.iloc[-1], c.iloc[-2]), "hafta_pct": pct(c.iloc[-1], c.iloc[-6]),
                    "ay_pct": pct(c.iloc[-1], c.iloc[-22]), "yuzdelik": yuzdelik, "olagan_disi": bool(yuzdelik is not None and yuzdelik >= OLCUM_OLAGAN_DISI)}
        v = safe_not(f"dunya_{ad}", oku, "yalnız bilgi; hiçbir uyarı buna bağlı değil")
        try:
            son = bugun if v else date.fromisoformat(onceki[ad]["son_okuma"]).isoformat()
        except (KeyError, TypeError, ValueError):
            son = bugun                                    # hiç okunamamış ya da önceki kayıt bozuk: sayaç bugün başlar
        if not v and is_gunu_farki(son, bugun) >= KORUMA_ESIK["kor_is_gunu"]:
            HEALTH[f"dunya_{ad}"] = f"HATA: {acik.split(' (')[0]} {son} tarihinden beri okunamıyor ({str(HEALTH.get(f'dunya_{ad}', ''))[5:125]})"
        out[ad] = {**(v or {"hata": "okunamadı"}), "acik": acik, "etki": etki, "son_okuma": son}
    return out

def dunya_turu(olcumler):
    """Gündemdeki 'dünya turu' için: 14 gün içindeki doğrulanmış olaylar ve dört sessiz ölçüm."""
    bugun, olay, ret = NOW.date(), [], []
    kayitlar = AYAR.get("olay_takvimi")
    for x in kayitlar if isinstance(kayitlar, list) else []:
        neden = olay_ret(x)
        if neden:
            ret.append(f"{str(x.get('olay') if isinstance(x, dict) else x)[:40]}: {neden}")
            continue
        olay += [{"tarih": t, "kalan_gun": (date.fromisoformat(t) - bugun).days, "olay": x["olay"], "etki": x["etki"],
                  "kaynak": x["kaynak"][0], "dogrulandi": x["dogrulandi"]} for t in x["tarihler"] if date.fromisoformat(t) >= bugun]
    olay.sort(key=lambda o: (o["tarih"], o["olay"]))
    yakin = [o for o in olay if o["kalan_gun"] <= OLAY_PENCERE_GUN]
    eski = sorted({o["olay"] for o in yakin if (bugun - date.fromisoformat(o["dogrulandi"])).days > OLAY_TAZE_GUN})
    if ret:
        HEALTH["dunya_takvim_ret"] = "NOT: olay takvimine alınmayan kayıt — " + "; ".join(ret)
    if eski:
        HEALTH["dunya_takvim_eski"] = f"NOT: yaklaşan olayın tarihi {OLAY_TAZE_GUN}+ gün önce doğrulandı, kaynağından yeniden bak: {', '.join(eski)}"
    if not olay or (date.fromisoformat(olay[-1]["tarih"]) - bugun).days < 60:
        HEALTH["dunya_takvim_bitiyor"] = "NOT: olay takvimi bitiyor — yeni yılın tarihlerini kaynaklarından ekle (ayarlar.json → olay_takvimi)"
    return {"not": "Yalnız bilgi; hiçbir uyarı ya da al-sat kuralı bunu okumaz. Olağan dışı ölçüm, haberle doğrulanmadan söylenmez.",
            "yaklasan": yakin, "sonraki": olay[0] if olay else None, "olcumler": olcumler}

TURKIYE_OZGU_5G, TURKIYE_OZGU_20G = -5.0, -10.0     # TUR − EEM farkı (puan) → "Türkiye'ye özgü baskı"
KREDI_STRES_HYG, KREDI_STRES_EMB = -3.0, -4.0       # 1 aylık değişim (%) → "küresel kredi stresi"

def kuresel_akis(R):
    """Yabancının gözünden Türkiye (TUR vs EEM), küresel kredi stresi (HYG, EMB), Bitcoin (hafta sonu dahil risk iştahı)."""
    k = R.get("kuresel") or {}
    g = lambda n, f: (k.get(n) or {}).get(f)
    out = {}
    t5, e5, t20, e20 = (g("tur_etf", "haftalik_degisim_pct"), g("eem_etf", "haftalik_degisim_pct"),
                        g("tur_etf", "aylik_degisim_pct"), g("eem_etf", "aylik_degisim_pct"))
    if t5 is not None and e5 is not None:
        f5 = round(t5 - e5, 2); f20 = round(t20 - e20, 2) if t20 is not None and e20 is not None else None
        if f5 <= TURKIYE_OZGU_5G or (f20 is not None and f20 <= TURKIYE_OZGU_20G):
            d = "TÜRKİYE'YE ÖZGÜ BASKI"
        elif e5 <= -3 and abs(f5) < 3:
            d = "GELİŞMEKTE OLAN ÜLKELER GENELİNDE BASKI"
        elif f5 >= -TURKIYE_OZGU_5G:
            d = "TÜRKİYE'YE ÖZGÜ GÜÇ (yabancı ilgisi)"
        else:
            d = "NORMAL"
        out["turkiye_vs_gelismekte"] = {"tur_5g_pct": t5, "eem_5g_pct": e5, "fark_5g_puan": f5,
                                        "tur_20g_pct": t20, "eem_20g_pct": e20, "fark_20g_puan": f20, "durum": d,
                                        # 5 Kas: ABD seansı sürüyorsa rakamlar gün içi (kapanışta değişebilir)
                                        "seans_ici": bool(g("tur_etf", "son_bar_kismi_mi") or g("eem_etf", "son_bar_kismi_mi")),
                                        "okuma": "TUR: Türkiye hisseleri (dolar, ABD'de işlem görür); EEM: tüm gelişmekte olan ülkeler"}
        if d == "TÜRKİYE'YE ÖZGÜ BASKI":
            HEALTH["kuresel_turkiye_ozgu"] = f"NOT: Türkiye ETF'i gelişmekte olan ülkelerin 5 günde {f5} puan gerisinde — baskı Türkiye'ye özgü"
    h20, m20 = g("hyg_etf", "aylik_degisim_pct"), g("emb_etf", "aylik_degisim_pct")
    if h20 is not None or m20 is not None:
        stres = (h20 is not None and h20 <= KREDI_STRES_HYG) or (m20 is not None and m20 <= KREDI_STRES_EMB)
        out["kuresel_kredi"] = {"hyg_20g_pct": h20, "emb_20g_pct": m20, "hyg_zirveden_pct": g("hyg_etf", "zirveden_pct"),
                                "emb_zirveden_pct": g("emb_etf", "zirveden_pct"), "durum": "STRES" if stres else "NORMAL"}
        if stres:
            HEALTH["kuresel_kredi_stres"] = f"NOT: küresel kredi stresi — HYG 1 ayda %{h20}, EMB %{m20} (riskten kaçış)"
    bt = _SERI.get("Y:bitcoin")
    if g("bitcoin", "son_fiyat") is not None:
        b = {"son_usd": g("bitcoin", "son_fiyat"), "gunluk_pct": g("bitcoin", "gunluk_degisim_pct"),
             "haftalik_pct": g("bitcoin", "haftalik_degisim_pct"), "zirveden_pct": g("bitcoin", "zirveden_pct")}
        if bt is not None and len(bt):
            c = bt["Close"].dropna()
            cumalar = [d for d in c.index if d.weekday() == 4 and d < c.index[-1]]
            if cumalar:
                b["son_cumadan_beri_pct"] = pct(c.iloc[-1], c.loc[cumalar[-1]])
                b["son_cuma"] = cumalar[-1].strftime("%Y-%m-%d")
        out["bitcoin"] = b
    return out

def _gun_seri(df):
    s = df["Close"].dropna().copy()
    idx = pd.to_datetime(s.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep="last")]

def gram_altin_canli(R):
    """5 Kas (hata #29): borsapy/doviz.com gram altın değeri ÖNCEKİ günün kapanışı (update_time D−1) ve gün boyu
    değişmiyor → altın alım tetiği hızlı bir düşüşte 1 gün geç görülebilirdi.
    Canlı gram = ons (Yahoo GC=F) × USD/TRY (Yahoo TRY=X) / 31,1035 × kalibrasyon oranı.
    Kalibrasyon: son 20 ortak günde borsapy gram kapanışı ÷ (ons × kur / 31,1035) oranının medyanı (vadeli-spot farkını
    ve piyasa primini içerir). Makullük (C8): oran 0,90–1,10 dışında ya da canlı değer borsapy'den %8'den fazla
    farklıysa canlı değer KULLANILMAZ (borsapy'ye dönülür, sağlıkta not)."""
    g, o, u = _SERI.get("gram"), _SERI.get("Y:ons_altin"), _SERI.get("Y:usdtry_yahoo")
    if g is None or o is None or u is None:
        return {"durum": "SERİ EKSİK", "eksik": [a for a, s in (("gram", g), ("ons", o), ("kur", u)) if s is None]}
    gs, os_, us = _gun_seri(g), _gun_seri(o), _gun_seri(u)
    ort = pd.concat([gs.rename("g"), (os_ * us / ONS_GRAM).rename("h")], axis=1).dropna().tail(20)
    if len(ort) < 5:
        return {"durum": "YETERSİZ GÖZLEM", "gozlem": len(ort)}
    oran = float((ort["g"] / ort["h"]).median())
    if not 0.90 <= oran <= 1.10:
        HEALTH["gram_altin_canli"] = f"NOT: canlı gram kalibrasyonu makul değil (oran {oran:.3f}) — borsapy gram kullanılıyor"
        return {"durum": "KALİBRASYON ŞÜPHELİ", "kalibrasyon_orani": round(oran, 4), "gozlem": len(ort)}
    ons, kur = float(os_.iloc[-1]), float(us.iloc[-1])
    canli = ons * kur / ONS_GRAM * oran
    bp_son = float(gs.iloc[-1])
    fark = pct(canli, bp_son)
    fx = (R.get("doviz_altin") or {}).get("gram-altin")
    out = {"canli": J(round(canli, 2)), "ons_usd": J(round(ons, 2)), "ons_tarih": os_.index[-1].strftime("%Y-%m-%d"),
           "usdtry": J(round(kur, 4)), "kalibrasyon_orani": round(oran, 4), "gozlem": len(ort),
           "borsapy_son": J(round(bp_son, 2)), "borsapy_tarih": gs.index[-1].strftime("%Y-%m-%d"),
           "borsapy_update_time": fx.get("update_time") if isinstance(fx, dict) else None, "fark_pct": fark,
           "yontem": "ons × USD/TRY / 31,1035 × kalibrasyon (son 20 gün, borsapy gram kapanışlarına göre)"}
    if fark is None or abs(fark) > 8:
        HEALTH["gram_altin_canli"] = f"NOT: canlı gram {canli:.0f} borsapy {bp_son:.0f}'den %{fark} farklı — şüpheli, borsapy kullanılıyor"
        out["durum"] = "ŞÜPHELİ"
        return out
    zirve = max(float(gs.max()), canli)
    out.update({"zirve_1y": J(round(zirve, 2)), "zirveden_pct": pct(canli, zirve), "durum": "OK"})
    return out

def bist_dolar():
    """BIST 100'ün dolar bazında değeri (BIST / USDTRY) — yabancı gözüyle ucuzluk."""
    x, u = _SERI.get("XU100"), _SERI.get("Y:usdtry_yahoo")
    if x is None or u is None:
        return {"not": "BIST ya da USD/TRY geçmişi yok"}
    df = pd.concat({"x": _gun_seri(x), "u": _gun_seri(u)}, axis=1).dropna()
    df = df[(df["u"] > 1) & (df["x"] > 100)]
    if len(df) < 30:
        return {"not": f"ortak gün yetersiz ({len(df)})"}
    s = df["x"] / df["u"]; son = float(s.iloc[-1]); y = s.tail(252)
    dipten = pct(son, y.min())
    return {"son": round(son, 2), "tarih": s.index[-1].strftime("%Y-%m-%d"), "usdtry": round(float(df["u"].iloc[-1]), 4),
            "52h_zirve": round(float(y.max()), 2), "52h_dip": round(float(y.min()), 2),
            "zirveden_pct": pct(son, y.max()), "dipten_pct": dipten,
            "yuzdelik_1y": round(float((y < son).mean() * 100), 1),
            "20g_degisim_pct": pct(son, s.iloc[-21]) if len(s) > 21 else None,
            "durum": ("52 HAFTANIN DİBİNE YAKIN (dolar bazında ucuz)" if dipten is not None and dipten <= 5 else
                      ("52 HAFTANIN ZİRVESİNE YAKIN" if pct(son, y.max()) is not None and pct(son, y.max()) >= -5 else "ARADA"))}

# ---- 6 Ara (c): ikinci kaynak çapraz kontrolleri ---------------------------------------------------------------------
# Kur: Yahoo (TRY=X) ↔ doviz.com (borsapy) — seviye ve 20 iş günü değişimi. TL stresinin kur ayağı Yahoo'ya bağlıydı;
# Yahoo düşerse doviz.com'un 20 günlük değişimi yedek olur (eşik aynı, eşik sınaması Yahoo/TCMB verisiyle yapıldı).
# BIST 100: borsapy ↔ Yahoo (XU100.IS) aynı tamamlanmış günün kapanışı. Çelişki bildirim açmaz (NOT) — raporda görünür.
KUR_SEVIYE_ESIK_PCT, KUR_20G_ESIK_PUAN, BIST_CAPRAZ_ESIK_PCT = 1.5, 2.0, 1.0

def kur_capraz(R):
    k = (R.get("kuresel") or {}).get("usdtry_yahoo") or {}
    dv = (R.get("doviz_altin") or {}).get("USD")
    y_son, y20 = k.get("son_fiyat"), k.get("aylik_degisim_pct")
    d_son = dv.get("last") if isinstance(dv, dict) else None
    d20, d_tarih = None, None
    h = _SERI.get("doviz_usd")
    if h is not None:
        c = _gun_seri(h)
        c = c[c > 1]
        if len(c) > 22:
            d20, d_tarih = pct(c.iloc[-1], c.iloc[-22]), c.index[-1].strftime("%Y-%m-%d")
    out = {"yahoo": {"son": y_son, "20g_pct": y20, "tarih": k.get("son_bar_tarihi")},
           "doviz_com": {"son": d_son, "20g_pct": d20, "tarih": d_tarih}}
    if y_son and d_son:
        f = round((y_son / d_son - 1) * 100, 2)
        out["seviye_fark_pct"] = f
        if abs(f) > KUR_SEVIYE_ESIK_PCT:
            HEALTH["kur_capraz"] = (f"NOT: USD/TRY kaynakları %{f} ayrışıyor (Yahoo {y_son} ↔ doviz.com {d_son}) — "
                                    "birinde hatalı veri olabilir; TL stresi kararında haberle teyit et")
    if y20 is not None and d20 is not None:
        f20 = round(y20 - d20, 2)
        out["20g_fark_puan"] = f20
        if abs(f20) > KUR_20G_ESIK_PUAN:
            HEALTH["kur_capraz_20g"] = (f"NOT: kurun 20 günlük değişimi kaynaklarda farklı (Yahoo %{y20} ↔ doviz.com %{d20}) — "
                                        "TL stresi kur ayağı Yahoo'yu kullanıyor")
    out["tl_stres_20g_pct"] = y20 if y20 is not None else d20
    out["tl_stres_kaynak"] = "Yahoo" if y20 is not None else ("doviz.com (yedek)" if d20 is not None else "yok")
    if y20 is None and d20 is not None:
        HEALTH["kur_yedek"] = f"NOT: Yahoo kuru alınamadı → TL stresi kur ayağı doviz.com'dan (%{d20}, 20 gün)"
    return out

def bist_capraz(R):
    b = R.get("bist100") or {}
    x = _SERI.get("XU100")
    if x is None or "borsapy" not in str(b.get("kaynak", "")):
        return {"not": "BIST 100 birincil kaynaktan gelmedi (Yahoo yedeği kullanılıyor) — karşılaştırma yok"}
    y = norm_ohlc(yf.download(YAHOO_INDEX["XU100"], period="20d", interval="1d", auto_adjust=False, progress=False))
    bx, by = _gun_seri(x), _gun_seri(y)
    ortak = [d for d in bx.index.intersection(by.index) if d.date() < NOW.date()]
    if not ortak:
        return {"not": "iki kaynakta ortak tamamlanmış gün yok"}
    d = max(ortak)
    fb, fy = float(bx[d]), float(by[d])
    fark = round((fy / fb - 1) * 100, 2)
    out = {"tarih": d.strftime("%Y-%m-%d"), "borsapy": round(fb, 2), "yahoo": round(fy, 2), "fark_pct": fark,
           "esik_pct": BIST_CAPRAZ_ESIK_PCT, "borsapy_son_gun": bx.index[-1].strftime("%Y-%m-%d"),
           "yahoo_son_gun": by.index[-1].strftime("%Y-%m-%d")}
    if abs(fark) > BIST_CAPRAZ_ESIK_PCT:
        HEALTH["bist_capraz_fark"] = (f"NOT: BIST 100 {out['tarih']} kapanışı kaynaklarda %{fark} farklı (borsapy {fb:,.0f} ↔ "
                                      f"Yahoo {fy:,.0f}) — borsa planı seviyelerinde haberle teyit et")
    return out

USDT_FILE = "output/usdt_prim_gecmis.json"
USDT_ESIK = {"uyari_pct": 3.0, "artis_puan": 1.5}
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

def _usdt_btcturk():
    import requests
    r = requests.get("https://api.btcturk.com/api/v2/ticker", timeout=15, headers={"User-Agent": _UA})
    if getattr(r, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    j = r.json()
    for x in ((j.get("data") if isinstance(j, dict) else j) or []):
        if str(x.get("pair", "")).upper() == "USDTTRY" or str(x.get("pairNormalized", "")).upper() == "USDT_TRY":
            return float(x["last"]), "BtcTurk"
    raise ValueError("yanıtta USDTTRY çifti yok")

def _usdt_paribu():
    import requests
    r = requests.get("https://www.paribu.com/ticker", timeout=15, headers={"User-Agent": _UA})
    if getattr(r, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    j = r.json()
    x = j.get("USDT_TL") or j.get("usdt_tl") if isinstance(j, dict) else None
    if not x:
        raise ValueError("yanıtta USDT_TL yok")
    return float(x["last"]), "Paribu"

# ---- 1 Ara (kullanıcı onayı): TÜRKİYE DOLAR BORÇ RİSK PRİMİ (CDS yerine) ----------------------------
# CDS'in ücretsiz ve otomatik çekilebilen güvenilir kaynağı yok (investing.com robotları engelliyor). Aynı riski ölçen
# eurobond farkı hesaplanır: Ziraat Bankası'nın yayımladığı ~5 yıl vadeli Hazine dolar eurobond getirisi (borsapy)
# − ABD 5 yıllık faizi (Yahoo ^FVX). Seviyesi CDS'ten birkaç on baz puan farklı olabilir; yönü ve hızı aynıdır.
RISK_PRIMI_FILE = "output/risk_primi_gecmis.json"
RISK_PRIMI_ESIK = {"artis_20g_bp": 75.0, "hedef_vade_yil": 5.0, "vade_min_yil": 3.5, "vade_max_yil": 6.5, "isin_sayisi": 3,
                   "yenile_saat": 6.0, "hata_bekle_saat": 3.0, "butce_payi": 0.6}

def _cds_investing():
    """Gerçek 5 yıllık CDS — en iyi gayret (investing.com çoğu zaman otomatik erişimi engeller; hata bildirim açmaz)."""
    import requests
    r = requests.get("https://www.investing.com/rates-bonds/turkey-cds-5-years-usd", timeout=8,
                     headers={"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.8"})
    if getattr(r, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    m = re.search(r'data-test="instrument-price-last"[^>]*>\s*([0-9][0-9.,]*)\s*<', r.text or "")
    if not m:
        raise ValueError("sayfada değer bulunamadı")
    v = float(m.group(1).replace(",", ""))
    if not 50 <= v <= 2000:
        raise ValueError(f"makul değil: {v}")
    return v

def risk_primi_guvenli(R):
    """1 Ara: yeni kaynak (Ziraat) GitHub'dan erişilemezse bildirim (issue) açılmasın — açık kalan issue başka sorunların
    bildirimini de engeller. Hata raporda NOT olarak görünür; Claude gündemde kontrol eder."""
    try:
        return risk_primi(R)
    except Exception as ex:
        HEALTH["risk_primi_kaynak"] = _gizle(f"NOT: Türkiye risk primi hesaplanamadı — {type(ex).__name__}: {str(ex)[:120]}")
        return {"durum": "HATA", "hata": _gizle(f"{type(ex).__name__}: {str(ex)[:120]}")}

def risk_primi(R):
    """Türkiye ~5 yıl dolar eurobond getirisi − ABD 5 yıllık faiz (baz puan). Günlük seri dosyada tutulur; Ziraat'ten
    ilk çalışmada ~1 aylık geçmiş, sonra en fazla 6 saatte bir son günler çekilir (her saat 20+ istek atmamak için).
    Alarm: 20 iş günü önceye göre ≥ +75 baz puan → fırsat radarında TL stresi koşulu."""
    e = RISK_PRIMI_ESIK
    try:
        gec = json.load(open(RISK_PRIMI_FILE, encoding="utf-8")) if os.path.exists(RISK_PRIMI_FILE) else {}
    except Exception:
        gec = {}
    seri = {k: v for k, v in (gec.get("seri") or {}).items() if isinstance(v, dict) and v.get("tr5") is not None}
    us = _SERI.get("Y:abd_5y")
    if us is None:
        raise RuntimeError("ABD 5 yıllık faiz (^FVX) verisi yok")
    us_g = _gun_seri(us)
    if bp is None:
        raise RuntimeError("borsapy yok")
    son_cekim = gec.get("son_cekim")
    taze = False
    try:
        taze = son_cekim and (NOW - datetime.fromisoformat(son_cekim)).total_seconds() < e["yenile_saat"] * 3600
    except Exception:
        taze = False
    isinler = gec.get("isin") or []
    # 2 Ara: Ziraat yanıt vermezse her istek 30 sn bekler (~75 istek) → çalışmayı uzatmasın: hata sonrası 3 saat bekle,
    # süre bütçesinin %60'ı dolduysa ağa hiç çıkma (seri varsa eldekiyle devam)
    if not taze:
        try:
            bekle = gec.get("son_hata") and (NOW - datetime.fromisoformat(gec["son_hata"])).total_seconds() < e["hata_bekle_saat"] * 3600
        except Exception:
            bekle = False
        if bekle or gecen_dk() > SURE_BUTCE_DK * e["butce_payi"]:
            if not seri:
                raise RuntimeError("Ziraat: " + (f"son deneme başarısız ({gec.get('son_hata', '')[:16]}), {e['hata_bekle_saat']:g} saat beklemede"
                                                if bekle else "süre bütçesi dolu, bu çalışmada denenmedi"))
            taze = True
    if not taze:
      try:
          tablo = bp.eurobonds(currency="USD")
          if tablo is None or len(tablo) == 0:
              raise RuntimeError("Ziraat eurobond tablosu boş")
          t = tablo.copy()
          t["yil"] = pd.to_numeric(t["days_to_maturity"], errors="coerce") / 365.25
          t = t[(t["yil"] >= e["vade_min_yil"]) & (t["yil"] <= e["vade_max_yil"])]
          if len(t) == 0:
              raise RuntimeError("3,5–6,5 yıl vadeli dolar eurobond bulunamadı")
          t["uzak"] = (t["yil"] - e["hedef_vade_yil"]).abs()
          yeni = list(t.sort_values("uzak")["isin"].head(int(e["isin_sayisi"])))
          if sorted(yeni) != sorted(isinler):            # sepet değişti → seri yeniden kurulur
              isinler, seri = yeni, {}
          bas = (min(datetime.strptime(max(seri), "%Y-%m-%d").date() - timedelta(days=4), NOW.date())
                 if seri else NOW.date() - timedelta(days=35))
          gun = {}
          for i in isinler:
              h = bp.Eurobond(i).history(start=bas.strftime("%Y-%m-%d"))
              for d, x in h.iterrows():
                  ys = [float(v) for v in (x.get("bid_yield"), x.get("ask_yield")) if v is not None and pd.notna(v) and float(v) > 0]
                  if ys:
                      gun.setdefault(pd.Timestamp(d).strftime("%Y-%m-%d"), []).append(sum(ys) / len(ys))
          for d, ys in gun.items():
              tr5 = float(np.median(ys))
              u = us_g[us_g.index <= pd.Timestamp(d)]
              if not len(u) or not 2.0 <= tr5 <= 25.0:
                  continue
              us5 = float(u.iloc[-1])
              if not 0.0 <= us5 <= 10.0:
                  continue
              seri[d] = {"tr5": round(tr5, 3), "us5": round(us5, 3), "prim_bp": round((tr5 - us5) * 100, 1), "n": len(ys)}
          son_cekim = NOW.isoformat()
      except Exception:
        os.makedirs("output", exist_ok=True)
        json.dump({**gec, "son_hata": NOW.isoformat()}, open(RISK_PRIMI_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        raise
    if not seri:
        raise RuntimeError("risk primi serisi oluşturulamadı")
    gunler = sorted(seri)[-260:]
    seri = {d: seri[d] for d in gunler}
    os.makedirs("output", exist_ok=True)
    json.dump({"isin": isinler, "son_cekim": son_cekim, "seri": seri}, open(RISK_PRIMI_FILE, "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    son_t = gunler[-1]; son = seri[son_t]
    def onceki(n):
        return seri[gunler[-1 - n]]["prim_bp"] if len(gunler) > n else None
    p5, p20 = onceki(5), onceki(20)
    d5 = round(son["prim_bp"] - p5, 1) if p5 is not None else None
    d20 = round(son["prim_bp"] - p20, 1) if p20 is not None else None
    out = {"prim_bp": son["prim_bp"], "tarih": son_t, "tr_5y_dolar_getiri": son["tr5"], "abd_5y": son["us5"],
           "degisim_5g_bp": d5, "degisim_20g_bp": d20, "gozlem": len(gunler), "isin": isinler,
           "alarm": d20 is not None and d20 >= e["artis_20g_bp"], "esik_20g_bp": e["artis_20g_bp"],
           "yontem": "Hazine ~5 yıl dolar eurobond (Ziraat, 3 tahvil ortancası) − ABD 5 yıllık faiz; CDS ile aynı riski ölçer"}
    if NOW.date() - datetime.strptime(son_t, "%Y-%m-%d").date() > timedelta(days=5):
        HEALTH["risk_primi_bayat"] = f"NOT: risk primi son verisi {son_t} — Ziraat eurobond verisi güncellenmiyor olabilir"
    if out["alarm"]:
        HEALTH["risk_primi_artis"] = (f"NOT: Türkiye dolar borç risk primi 20 iş gününde +{d20} baz puan arttı "
                                      f"({son['prim_bp']} bp) — fırsat radarında TL stresi koşulu")
    try:
        cds = _cds_investing()
        out["cds_gercek"] = {"deger": cds, "kaynak": "investing.com", "prim_farki_bp": round(cds - son["prim_bp"], 1)}
    except Exception as ex:
        out["cds_gercek"] = {"durum": f"erişilemedi ({type(ex).__name__})"}
    return out

def usdt_prim(R):
    """Kripto borsasında 1 USDT'nin TL fiyatı ÷ resmi dolar kuru − 1. Dövize kaçış talebinin erken uyarısı."""
    fiyat = kaynak = None
    for ad, fn in (("usdt_btcturk", _usdt_btcturk), ("usdt_paribu", _usdt_paribu)):
        v = safe(ad, fn)
        if v:
            fiyat, kaynak = v
            break
    if kaynak == "Paribu" and str(HEALTH.get("usdt_btcturk", "")).startswith("HATA"):
        HEALTH["usdt_btcturk"] = "NOT: " + HEALTH["usdt_btcturk"][6:] + " (yedek Paribu çalıştı)"
    usd, ref = ((R.get("doviz_altin") or {}).get("USD") or {}).get("last"), "doviz.com (borsapy)"
    if not usd:
        usd, ref = ((R.get("kuresel") or {}).get("usdtry_yahoo") or {}).get("son_fiyat"), "Yahoo"
    if not fiyat or not usd:
        return {"not": "USDT fiyatı ya da resmi kur alınamadı"}
    if not 0.8 <= fiyat / usd <= 1.25:
        HEALTH["usdt_prim_makul"] = f"UYARI: USDT/TL {fiyat} ile dolar {usd} arasında makul olmayan fark — veri hatası olabilir"
        return {"not": "makul olmayan değer", "usdt_try": fiyat, "usdtry": usd}
    prim = round((fiyat / usd - 1) * 100, 2)
    bugun = NOW.date(); bs = bugun.strftime("%Y-%m-%d")
    try:
        gecmis = json.load(open(USDT_FILE, encoding="utf-8")) if os.path.exists(USDT_FILE) else {}
    except Exception:
        gecmis = {}
    if not isinstance(gecmis, dict):
        gecmis = {}
    if is_gunu(bugun):                                   # hafta sonu/tatilde resmi kur durur → kayda geçmez
        gecmis[bs] = prim
    alt = (bugun - timedelta(days=120)).strftime("%Y-%m-%d")
    gecmis = {d: v for d, v in sorted(gecmis.items()) if d >= alt and isinstance(v, (int, float))}
    os.makedirs("output", exist_ok=True)
    json.dump(gecmis, open(USDT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    alt30 = (bugun - timedelta(days=30)).strftime("%Y-%m-%d")
    onceki = [v for d, v in gecmis.items() if alt30 <= d < bs]
    med = round(float(np.median(onceki)), 2) if len(onceki) >= 5 else None
    e = {**USDT_ESIK, **(AYAR.get("usdt_prim_esik") or {})}
    if not is_gunu(bugun):
        d = "BİLGİ (piyasa kapalı; resmi kur sabit)"
    elif med is not None and prim >= e["uyari_pct"] and prim - med >= e["artis_puan"]:
        d = "ALARM"
        HEALTH["usdt_prim_alarm"] = (f"UYARI: USDT/TL primi %{prim} (30 günlük olağan %{med}) — kripto üzerinden dövize kaçış "
                                     "talebi artıyor; TL'ye karşı erken uyarı, dolar makası kuralını kontrol et")
    elif prim >= e["uyari_pct"]:
        d = "YÜKSEK (geçmiş birikiyor)" if med is None else "YÜKSEK (olağan seviyede)"
    else:
        d = "NORMAL"
    return {"usdt_try": round(fiyat, 4), "kaynak": kaynak, "usdtry": usd, "usdtry_kaynak": ref, "prim_pct": prim,
            "olagan_30g_pct": med, "gozlem_gun": len(onceki), "esikler": e, "durum": d}

KALIB_PENCERE_GUN, KALIB_MIN_GUN, KALIB_MAX_DUZELTME = 60, 25, 20.0
BORSA_PLAN_OYNAKLIK = 27.0      # 17/24 Eki simülasyonlarında varsayılan BIST yıllık oynaklığı (%)

def tasima_kalibrasyon(fiyat, kiyas, verim, sure, v2, aofm):
    """Son ~60 günde: gerçekleşen (tahvil fonu − para piyasası) farkından süre etkisi çıkarılınca kalan = fiili taşıma farkı.
    Model taşıma farkı (2Y − ücret) − (fiili faiz − ücret) ile karşılaştırılır; fark senaryoya düzeltme olarak eklenir."""
    son = min(fiyat.index[-1], kiyas.index[-1])
    hedef = son - pd.Timedelta(days=KALIB_PENCERE_GUN)
    f, k = fiyat[(fiyat.index >= hedef) & (fiyat.index <= son)], kiyas[(kiyas.index >= hedef) & (kiyas.index <= son)]
    if f.empty or k.empty:
        return {"not": "pencerede fiyat yok"}
    bas = max(f.index[0], k.index[0])
    f, k = f[f.index >= bas], k[k.index >= bas]
    gun = (son - bas).days
    if gun < KALIB_MIN_GUN:
        return {"not": f"pencere kısa ({gun} gün; en az {KALIB_MIN_GUN})"}
    vb, vs = verim[verim.index <= bas], verim[verim.index <= son]
    if vb.empty or vs.empty:
        return {"not": "pencere başında verim yok"}
    dy = float(vs.iloc[-1] - vb.iloc[-1])
    rf, rk = pct(f.iloc[-1], f.iloc[0]), pct(k.iloc[-1], k.iloc[0])
    gercek = rf - rk
    sure_etkisi = -sure * dy
    ima = (gercek - sure_etkisi) * 365.0 / gun
    model = (v2 - TAHVIL_UCRET) - (aofm - PPF_UCRET)
    duz = ima - model
    uygula = abs(duz) <= KALIB_MAX_DUZELTME
    return {"pencere": f"{bas:%Y-%m-%d} → {son:%Y-%m-%d} ({gun} gün)", "fon_getiri_pct": rf, "kiyas_getiri_pct": rk,
            "verim_degisimi_puan": round(dy, 2), "sure_etkisi_puan": round(sure_etkisi, 2), "gerceklesen_fark_puan": round(gercek, 2),
            "model_tasima_farki_yillik": round(model, 2), "ima_edilen_tasima_farki_yillik": round(ima, 2),
            "duzeltme_yillik_puan": round(duz, 2), "uygulandi": uygula,
            "okuma": (f"Faiz sabitken model fonun para piyasasını yılda {model:+.1f} puan geçmesini bekliyordu; "
                      f"son {gun} günde gerçekleşen {ima:+.1f} puan" + ("" if uygula else " (fark çok büyük — uygulanmadı)"))}

def kalibrasyon_ozet(R):
    """Tahmin modellerinin varsayımları ile gerçekleşenin karşılaştırması (aylık kontrol için)."""
    out = {}
    oy = (R.get("bist100") or {}).get("oynaklik_yillik_pct") or {}
    if oy:
        o60 = oy.get("60g") or oy.get("20g")
        out["bist_oynaklik"] = {"gerceklesen_20g": oy.get("20g"), "gerceklesen_60g": oy.get("60g"),
                                "simulasyon_varsayimi": BORSA_PLAN_OYNAKLIK,
                                "durum": ("VARSAYIMIN ÜSTÜNDE — simülasyonlar riski küçük gösteriyor" if o60 and o60 > BORSA_PLAN_OYNAKLIK * 1.25 else
                                          ("VARSAYIMIN ALTINDA" if o60 and o60 < BORSA_PLAN_OYNAKLIK * 0.75 else "UYUMLU"))}
    ta = (R.get("tahvil_analiz") or {}).get("fonlar") or {}
    th = {kod: {kk: v["kalibrasyon"].get(kk) for kk in ("model_tasima_farki_yillik", "ima_edilen_tasima_farki_yillik",
                                                        "duzeltme_yillik_puan", "uygulandi", "pencere")}
          for kod, v in ta.items() if isinstance(v, dict) and isinstance(v.get("kalibrasyon"), dict)
          and v["kalibrasyon"].get("duzeltme_yillik_puan") is not None}
    if th:
        out["tahvil_tasima"] = th
    return out


# ---- 31 EKİM: FIRSAT RADARI (kullanıcı talebi: "otopilot") --------------------------------
# Her varlık için kurallı sinyal: AL/ARTIR, AZALT/ÇIK, DEĞERLENDİR, İZLE, BEKLE. Yeni çıkan sinyal bildirim (UYARI)
# üretir; sürerse not (NOT) olarak kalır; kalkınca not düşer. Kullanıcının kapattığı sinyaller: ayarlar "firsat_sustur".
FIRSAT_FILE = "output/firsat_durum.json"
FIRSAT_ESIK = {
    "altin_zirveden_al": -18.0,          # gram altın 1 yıllık zirvesinden en az bu kadar aşağıda (%) = 1. alım basamağı
    # 19 Kas (kullanıcı kararı, seçenek 1): kademeli fırsat alımı — Fed şartı KALDIRILDI (hata #30: Fed artırırken
    # altın ucuzluyor, "ucuz + Fed gevşemesi" birlikte nadiren oluyor → fırsat kaçıyordu). Basamak: (zirveden %, hedef altın payı %).
    # Tutar sistemde hesaplanmaz (kişisel adetler repoda yok): Claude ana kayıttaki adetlerle payı hedefe tamamlar.
    "altin_basamak_2": -24.0, "altin_basamak_3": -30.0,
    "altin_pay_1": 20.0, "altin_pay_2": 22.5, "altin_pay_3": 25.0,
    "altin_zirve_azalt": -2.0,           # zirveye bu kadar yakın (%) → kâr al değerlendirmesi
    "faiz_yeniden_degerlendir": 30.0,    # politika faizi bunun altına inince para piyasası avantajı daralır
    "fed_gevseme_abd10y_aylik": -6.0,    # ABD 10 yıllık faiz 1 ayda %6+ düşerse (~0,3 puan) gevşeme beklentisi
    "tl_stres_makas": 10.0,              # TL faizi − beklenen kur artışı (puan) bunun altına inerse
    "tl_stres_rezerv_4h": -5.0,          # brüt rezerv 4 haftada (%)
    "tl_stres_kur_20g": 4.0,             # USD/TL 1 ayda (%)
    "mevduat_fark_yillik": 3.0,          # mevduat (EVDS ortalama, brüt) − para piyasası (brüt, yıllık) puan
    "ppf_aofm_agirlik": 0.6, "ppf_aofm_fark": 0.7,   # 6 Ara: beklenen fon getirisi = 0,6×AOFM + 0,4×AOFM(30g önce) − 0,7
    "stres_sonrasi_bekle_gun": 28,       # 6 Ara: TL stresi bittikten sonra altını %20'ye indirmeden önce beklenecek takvim günü
    "stres_sonrasi_azami_gun": 90,       # bu kadar gün sonra "stres sonrası" sinyali düşer
    "tl_stres_tasima_gun": 14,           # 14 Ara: girdisi eksik koşulun son "var" değeri en çok bu kadar gün taşınır
    "tahvil_cik_fark_3a": -2.0,          # kalibre senaryo: faiz sabitse 3 ayda para piyasasına fark (puan)
    "tahvil_gir_fark_3a": 0.5,
    "borsa_rsi": 30.0, "borsa_dolar_dipten": 3.0,
    "yurtdisi_nasdaq_zirveden": -15.0, "yurtdisi_sp500_zirveden": -12.0,
}

def reel_durum(brut30, brut90, tufe_ay, tufe_3ay):
    """6 Ara (tahmin turu dersi): tek aylık TÜFE ile 30 günlük getiri karşılaştırması Ocak/Nisan zam aylarında boşuna
    alarm üretir. Karar, varsa 90 günlük net getiri − son 3 ay TÜFE (aylık ortalama) ile verilir; yoksa eski 30 gün ölçüsü."""
    net30 = brut30 * (1 - STOPAJ_PP)
    r30 = round(net30 - tufe_ay, 2)
    o = {"brut_30g_pct": brut30, "net_30g_pct": round(net30, 2), "reel_net_pct": r30,
         "reel_brut_pct": round(brut30 - tufe_ay, 2)}
    if brut90 is not None and tufe_3ay is not None:
        r90 = round((brut90 * (1 - STOPAJ_PP) - tufe_3ay) / 3, 2)
        o.update({"brut_90g_pct": brut90, "reel_net_90g_aylik_pct": r90, "karar_olcusu": "90 gün / 3 ay TÜFE"})
        karar = r90
    else:
        o["karar_olcusu"] = "30 gün / aylık TÜFE (90 gün verisi yok)"
        karar = r30
    o["durum"] = "ACIL" if karar <= REEL_ACIL else ("ALARM" if karar < REEL_ALARM else "OK")
    return o

def beklenen_ppf(aofm, aofm_30g_once, agirlik=0.6, fark=0.7):
    """6 Ara (tahmin turu): para piyasası getirisi fonlama faizini (AOFM) ~1 ay gecikmeyle izler:
    yıllık brüt ≈ 0,6×AOFM(şimdi) + 0,4×AOFM(30 gün önce) − 0,7 (2024–26 fon verisiyle kalibre)."""
    if aofm is None:
        return None
    eski = aofm_30g_once if aofm_30g_once is not None else aofm
    return round(agirlik * aofm + (1 - agirlik) * eski - fark, 2)

TL_STRES_FILE = "output/tl_stres_durum.json"

def stres_sonrasi(tl_n, durum, bugun, bekle_gun=28, azami_gun=90):
    """6 Ara (tahmin turu dersi): stres biter bitmez altını %20'ye indirip sonra fırsat basamağında geri almak
    gereksiz alım-satım (makas) demek. Stres son görüldükten 'bekle_gun' gün sonra indirim sinyali; 'azami_gun' sonra düşer.
    Saf hesap. Dönüş: (yeni durum, bilgi)."""
    d = dict(durum) if isinstance(durum, dict) else {}
    if tl_n:
        if d.get("durum") != "STRES":
            d["stres_baslangic"] = bugun
        d.update({"durum": "STRES", "son_stres_tarihi": bugun})
        return d, {"durum": "STRES", "gun": 0, "son_stres": bugun, "baslangic": d.get("stres_baslangic")}
    son = d.get("son_stres_tarihi")
    if not son:
        return d, {"durum": "YOK"}
    gun = (datetime.strptime(bugun, "%Y-%m-%d").date() - datetime.strptime(son, "%Y-%m-%d").date()).days
    dur = "BEKLE" if gun < bekle_gun else ("INDIR" if gun <= azami_gun else "YOK")
    d["durum"] = dur
    return d, {"durum": dur, "gun": gun, "son_stres": son, "kalan_gun": max(0, bekle_gun - gun)}

def _ppf_brut_yillik(T):
    v = [x.get("brut_30g_pct") for x in (T.get("reel_getiri") or {}).values() if x.get("brut_30g_pct") is not None]
    return round(float(np.median(v)) * 365 / 30, 2) if v else None

def tahvil_giris_engeli(kod, analiz, tarama):
    """24 Ara (kullanıcı onayı; YFV yanlış alarmı): tahvil fonuna GİRİŞ sinyali ancak (1) fonun süre tahmini güvenilirse ve
    (2) fon son 3 ayda elimizdeki para piyasası fonlarının ortancasını GERÇEKTEN geçmişse verilir. Eksik veri kuralı gevşetmez.
    YFV: süre tahmini 'güvenilmez' (R² 0,06) → kalibrasyon hayali +11,5 puan taşıma üretti, model '+3,4 puan önde' dedi;
    gerçekte 3 ayda 1,4 puan gerideydi. Dönüş: engel nedeni (metin) ya da None. ÇIKIŞ sinyaline uygulanmaz."""
    guven = ((analiz or {}).get("etkin_sure") or {}).get("guven")
    if guven not in ("iyi", "orta"):
        return f"faiz duyarlılığı tahmini {guven or 'yok'}"
    pp = [x for x in ((tarama or {}).get("para_piyasasi") or {}).get("siralama") or [] if isinstance(x, dict)]
    ref = [y for y in (_gecerli(x.get("3a"), -100, 1000) for x in pp if x.get("kod") in CEPHANE) if y is not None]
    g = next((_gecerli(x.get("3a"), -100, 1000) for x in ((tarama or {}).get("tahvil_adaylari") or {}).get("adaylar") or []
              if isinstance(x, dict) and x.get("kod") == kod), None)
    if g is None or not ref:
        return "3 aylık gerçek getiri karşılaştırılamadı"
    med = float(np.median(ref))
    return None if g > med else f"son 3 ayda %{g:.1f}, para piyasası fonları %{med:.1f}"

def firsat_radari(R):
    T = R.get("tetikler") or {}
    e = {**FIRSAT_ESIK, **(AYAR.get("firsat_esikleri") or {})}
    sustur = set(AYAR.get("firsat_sustur") or [])
    k = R.get("kuresel") or {}
    kg = lambda n, f: (k.get(n) or {}).get(f)
    ka = (T.get("kuresel_akis") or {})
    # ortak göstergeler
    makas, rez, kur20 = T.get("dolar_makasi_puan"), T.get("brut_rezerv_4hafta_pct"), kg("usdtry_yahoo", "aylik_degisim_pct")
    if kur20 is None:                     # 6 Ara (c): Yahoo yoksa doviz.com'un 20 günlük değişimi
        kur20 = (T.get("kur_capraz") or {}).get("tl_stres_20g_pct")
    tl = {"usdt_primi_alarm": (T.get("usdt_prim") or {}).get("durum") == "ALARM",
          "dolar_makasi_dar": makas is not None and makas < e["tl_stres_makas"],
          "rezerv_dususu": rez is not None and rez <= e["tl_stres_rezerv_4h"],
          "kur_sicramasi": kur20 is not None and kur20 >= e["tl_stres_kur_20g"],
          # 1 Ara: Türkiye dolar borç risk primi (CDS yerine) 20 iş gününde ≥ +75 bp
          "risk_primi_artisi": bool((R.get("risk_primi") or {}).get("alarm"))}
    # 14 Ara: girdisi bu turda EKSİK olan koşul "yok" sayılmaz — son bilinen "var" değeri (en çok N gün) taşınır.
    # (14 Ara 08:17 EVDS kopukluğu: rezerv verisi boş → koşul düştü → yanlış "TL stresi YOK".)
    try:
        sd0 = json.load(open(TL_STRES_FILE, encoding="utf-8")) if os.path.exists(TL_STRES_FILE) else None
    except Exception:
        sd0 = None
    bugun_s = NOW.strftime("%Y-%m-%d")
    girdiler = {"usdt_primi_alarm": (T.get("usdt_prim") or {}).get("durum"), "dolar_makasi_dar": makas,
                "rezerv_dususu": rez, "kur_sicramasi": kur20, "risk_primi_artisi": (R.get("risk_primi") or {}).get("alarm")}
    son_k = dict((sd0 or {}).get("son_kosullar") or {}) if isinstance(sd0, dict) else {}
    eksik, tasinan = [], []
    for ad, girdi in girdiler.items():
        if girdi is None:
            eksik.append(ad)
            o = son_k.get(ad) or {}
            try:
                yas = (datetime.strptime(bugun_s, "%Y-%m-%d") - datetime.strptime(o.get("tarih", ""), "%Y-%m-%d")).days
            except Exception:
                yas = None
            if o.get("deger") is True and yas is not None and 0 <= yas <= int(e["tl_stres_tasima_gun"]):
                tl[ad] = True
                tasinan.append(ad)
        else:
            son_k[ad] = {"deger": bool(tl[ad]), "tarih": bugun_s}
    if eksik:
        HEALTH["tl_stres_eksik_girdi"] = (f"NOT: TL stresi girdisi bu turda eksik: {eksik}"
                                          + (f" — son bilinen 'var' değeri taşındı: {tasinan}" if tasinan else " — son bilinen değer 'yok'"))
    tl_n = sum(tl.values())
    a10 = kg("abd_10y", "aylik_degisim_pct")
    fed_gevseme = a10 is not None and a10 <= e["fed_gevseme_abd10y_aylik"]
    ortak = {"tl_stres": {"kosullar": tl, "sayi": tl_n, "durum": "GÜÇLÜ" if tl_n >= 2 else ("VAR" if tl_n else "YOK"),
                          "gostergeler": T.get("tl_stres_gosterge"), "kur_20g_kaynak": (T.get("kur_capraz") or {}).get("tl_stres_kaynak")},
             "fed_gevseme_beklentisi": {"abd10y_1a_pct": a10, "durum": fed_gevseme}}
    V = {}
    def koy(varlik, anahtar, yon, sinyal, kosullar, oneri):
        if anahtar in sustur:
            V.setdefault(varlik, {"sinyaller": []})["sinyaller"].append({"anahtar": anahtar, "yon": "SUSTURULDU", "sinyal": sinyal})
            return
        V.setdefault(varlik, {"sinyaller": []})["sinyaller"].append(
            {"anahtar": anahtar, "yon": yon, "sinyal": sinyal, "kosullar": kosullar, "oneri": oneri})
    ortak["tl_stres"].update({"eksik_girdi": eksik, "tasinan": tasinan})
    # 6 Ara: TL stresi sonrası bekleme (durum dosyada; sd0 yukarıda okundu)
    sd1, ss = stres_sonrasi(tl_n, sd0, bugun_s, int(e["stres_sonrasi_bekle_gun"]), int(e["stres_sonrasi_azami_gun"]))
    sd1 = {**(sd1 or {}), "son_kosullar": son_k}
    if sd1 != sd0 and sd1:
        try:
            os.makedirs("output", exist_ok=True)
            with open(TL_STRES_FILE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(sd1, f, ensure_ascii=False, indent=1)
            os.replace(TL_STRES_FILE + ".tmp", TL_STRES_FILE)
        except Exception as ex:
            HEALTH["tl_stres_dosya"] = f"NOT: TL stresi durum dosyası yazılamadı ({type(ex).__name__})"
    ortak["tl_stres"]["sonrasi"] = ss
    # ALTIN
    gz = T.get("gram_altin_zirveden_pct"); pf = POLITIKA_FAIZI.get("oran")
    if ss.get("durum") == "INDIR":
        koy("altin", "altin_stres_sonrasi", "AZALT/ÇIK",
            f"TL stresi {ss['gun']} gündür yok (son görülme {ss['son_stres']}) — {int(e['stres_sonrasi_bekle_gun'])} gün sakin geçti",
            ss, "Altın payın %20'nin üstündeyse (aktif fırsat basamağı varsa o basamağın payı) payı oraya indirmeyi "
                "değerlendir; satarken önce banka altın hesabı")
    if tl_n:
        koy("altin", "altin_tl_sigorta", "AL/ARTIR", "TL stresi var — altın sigortasını büyütme zamanı", tl,
            "Altın payını %25-30'a çıkarmayı değerlendir (kademeli; banka altın hesabı ya da fiziki)")
    basamaklar = [(1, e["altin_zirveden_al"], e["altin_pay_1"]), (2, e["altin_basamak_2"], e["altin_pay_2"]),
                  (3, e["altin_basamak_3"], e["altin_pay_3"])]
    for n, z, pay in basamaklar:          # 19 Kas: her basamak ayrı sinyal → yeni basamak yeni bildirim
        if gz is not None and gz <= z:
            sonraki = next((f"zirveden %{z2:g} → pay %{p2:g}" for n2, z2, p2 in basamaklar if n2 == n + 1), "son basamak")
            koy("altin", f"altin_basamak_{n}", "AL/ARTIR",
                f"Gram altın zirveden %{gz} — {n}. alım basamağı (≤%{z:g}): hedef altın payı %{pay:g}",
                {"gram_zirveden": gz, "basamak": n, "esik": z, "hedef_pay": pay, "fed_gevseme": fed_gevseme, "sonraki": sonraki},
                f"Altın payını hedefe (%{pay:g}) tamamla — tutar ana kayıttaki adetlerle; kaynak para piyasası fonu. Sonraki: {sonraki}"
                + ("" if fed_gevseme else ". Not: Fed gevşemiyor — düşüş sürebilir, bu yüzden kademeli"))
    if pf is not None and pf <= e["faiz_yeniden_degerlendir"]:
        koy("altin", "altin_faiz", "DEĞERLENDİR", f"Politika faizi %{pf} — para piyasasının altına üstünlüğü daralıyor", {"politika_faizi": pf},
            "Altın payını yeniden değerlendir")
    if gz is not None and gz >= e["altin_zirve_azalt"] and not tl_n:
        koy("altin", "altin_zirve", "AZALT/ÇIK", f"Gram altın 1 yıllık zirvesine yakın (%{gz}), TL stresi yok",
            {"gram_zirveden": gz}, "Altın payı %20'nin üstündeyse bir kısmında kâr almayı değerlendir")
    V.setdefault("altin", {"sinyaller": []})["bekle"] = {"gram_zirveden_pct": gz, "gram_kaynak": T.get("gram_altin_kaynak"), "fed_gevseme": fed_gevseme, "tl_stres": tl_n,
        "stres_sonrasi": ss,
        "basamaklar": [{"basamak": n, "zirveden": z, "hedef_pay": p, "ulasildi": gz is not None and gz <= z} for n, z, p in basamaklar],
        "ne_olursa": (f"TL stresi; ya da gram zirveden ≤%{e['altin_zirveden_al']} / %{e['altin_basamak_2']} / %{e['altin_basamak_3']} "
                      f"(altın payı %{e['altin_pay_1']} / %{e['altin_pay_2']} / %{e['altin_pay_3']}); ya da politika faizi ≤%{e['faiz_yeniden_degerlendir']}")}
    # DÖVİZ
    if T.get("dolar_gecis_tetik") or tl_n >= 2:
        koy("doviz", "doviz_gecis", "AL/ARTIR", "TL'nin dövize karşı avantajı kapanıyor ya da güçlü TL stresi",
            {"dolar_makasi": makas, **tl}, "Kalıcı paranın bir kısmını döviz/eurobond fonuna geçirmeyi değerlendir")
    V.setdefault("doviz", {"sinyaller": []})["bekle"] = {"dolar_makasi_puan": makas, "ne_olursa": "makas < 8 puan ya da TL stresi ≥ 2 koşul"}
    # MEVDUAT
    mv, ppf = T.get("mevduat_tl_1ay_brut"), _ppf_brut_yillik(T)
    olgun_mv = any("mevduat" in str(x).lower() for x in (T.get("varlik_sinifi_olgun") or []))
    # 3 Kas (kalibrasyon): EVDS ortalaması kullanıcının bankalarının gerçek teklifini yansıtmadı (%42 vs %38). Son 30 günde
    # alınmış gerçek teklif varsa karşılaştırma onunla yapılır; 30 gün geçince EVDS'ye döner → aylık yeniden teklif hatırlatması.
    gt = AYAR.get("mevduat_gercek_teklif") or {}
    gt_gecerli = False
    if gt.get("oran") is not None and gt.get("tarih"):
        try:
            gt_gecerli = (NOW.date() - datetime.strptime(gt["tarih"], "%Y-%m-%d").date()).days <= 30
        except Exception:
            gt_gecerli = False
    if gt_gecerli:
        mv_kaynak, mv_eski = f"gerçek teklif ({gt['tarih']}, {gt.get('banka', 'bankalar')})", mv
        mv, olgun_mv = gt["oran"], True
    else:
        mv_kaynak, mv_eski = "EVDS ortalaması (bankaların gerçek teklifi farklı olabilir)", None
    # 6 Ara (tahmin turu dersi): son 30 günün fon getirisi geriye bakar; fonlama faizi değişince fon ~1 ay geç yetişir.
    # 2 Ara'da geçmiş %34,4 iken beklenen ~%37 idi → mevduat avantajı 4 değil ~1,5 puandı. Sinyal ikisini de geçmeli.
    ao = (R.get("tcmb") or {}).get("aofm") or {}
    ppf_bek = beklenen_ppf(ao.get("oran"), ao.get("30g_once"), e["ppf_aofm_agirlik"], e["ppf_aofm_fark"])
    ppf_ref = max([x for x in (ppf, ppf_bek) if x is not None], default=None)
    # 17 Ara: iki ölçü de ŞART — biri eksikse (13:17 AOFM alınamadı → beklenen yok) kural gevşemez, sinyal çıkmaz
    if mv is not None and olgun_mv and (ppf is None or ppf_bek is None):
        HEALTH["mevduat_karsilastirma"] = (f"NOT: mevduat–fon karşılaştırması eksik veri yüzünden yapılmadı "
                                           f"(fon 30g: {ppf}, beklenen: {ppf_bek}) — sinyal bu turda değerlendirilmedi")
    if mv is not None and ppf is not None and ppf_bek is not None and olgun_mv and mv - ppf_ref >= e["mevduat_fark_yillik"]:
        koy("mevduat", "mevduat_teklif", "DEĞERLENDİR",
            f"TL mevduat (brüt %{mv}) para piyasasını hem son 30 günde (brüt ~%{ppf}) hem beklenen getiride "
            f"(~%{ppf_bek}, fonlama faizine göre) en az {round(mv - ppf_ref, 1)} puan geçiyor",
            {"mevduat_brut": mv, "ppf_brut_yillik": ppf, "ppf_beklenen_yillik": ppf_bek},
            "Bankalarından 32 günlük teklif al: teklif para piyasasının ~3 puan üstündeyse KALICI paranın bir kısmı için değerlendir (geçici para fonda kalır)")
    V.setdefault("mevduat", {"sinyaller": []})["bekle"] = {"mevduat_brut": mv, "kaynak": mv_kaynak, "evds_ortalama": mv_eski,
                                                           "ppf_brut_yillik": ppf, "ppf_beklenen_yillik": ppf_bek,
                                                           "fark": round(mv - ppf, 2) if mv is not None and ppf is not None else None,
                                                           "fark_beklenen": round(mv - ppf_bek, 2) if mv is not None and ppf_bek is not None else None}
    # PARA PİYASASI: reel getiri + rakip fon rotasyonu
    reel = T.get("reel_getiri") or {}
    kotu = {c: x["durum"] for c, x in reel.items() if x.get("durum") in ("ALARM", "ACIL")}
    if kotu:
        koy("para_piyasasi", "ppf_reel", "DEĞERLENDİR", f"Para piyasası enflasyonu yeterince geçmiyor: {kotu}", kotu,
            "Alternatiflere bak: mevduat teklifi, tahvil (kalibre senaryo), altın")
    # 19 Kas: geçiş adayının ÖZEL SEKTÖR borçlanma payı (IJV'den bu risk yüzünden çıktık; IRY %41,7 ile önerildi).
    # Kendi fonlarımızdaki sınır (ozel_tahvil_esik.pay_pct, vars. %10) adaylara da uygulanır.
    oz_esik = float({**OZEL_TAHVIL_VARSAYILAN, **(AYAR.get("ozel_tahvil_esik") or {})}.get("pay_pct", 10.0))
    oz_pay = {x.get("kod"): x.get("ozel_payi") for g in ("para_piyasasi",)
              for x in (((R.get("rakip_tarama") or {}).get(g) or {}).get("siralama") or []) if isinstance(x, dict)}
    # 22 Ara: gün içinde önbellekten gelen (düzeltme öncesi seçilmiş) aday da burada elenir
    disi = {x.get("kod") for g in ("para_piyasasi", "bist30_endeks")
            for x in (((R.get("rakip_tarama") or {}).get(g) or {}).get("siralama") or []) if isinstance(x, dict) and tefas_disi(x)}
    for fon, adaylar in (T.get("rakip_olgun_adaylar") or {}).items():
        for a in adaylar or []:
            if a.get("kod") in disi:
                HEALTH[f"firsat_rotasyon_{fon}_{a['kod']}_tefas"] = f"NOT: {fon}→{a['kod']} önerilmedi — {a['kod']} TEFAS'ta işlem görmüyor"
        adaylar = [a for a in (adaylar or []) if a.get("kod") not in disi]
        # 2 Kas: veri hatası koruması (para piyasasında yılda >15 puan fark gerçekçi değil) + aday bazında susturma
        tavan = 15.0 if fon in CEPHANE else 40.0
        riskli = {a.get("kod") for a in (adaylar or []) if fon in CEPHANE and oz_pay.get(a.get("kod")) is not None
                  and oz_pay[a.get("kod")] > oz_esik}
        for kod in sorted(riskli):
            HEALTH[f"firsat_rotasyon_{fon}_{kod}_ozel"] = (f"NOT: {fon}→{kod} önerilmedi — {kod} parasının %{oz_pay[kod]}'i özel sektör "
                                                           f"borçlanmasında (sınır %{oz_esik}); ek getiri bu riskin karşılığı")
        temiz = [a for a in (adaylar or []) if f"rotasyon_{fon}_{a.get('kod')}" not in sustur and a.get("kod") not in riskli
                 and (a.get("fark_1y") is None or abs(a["fark_1y"]) <= tavan)]
        for a in adaylar or []:
            if a.get("fark_1y") is not None and abs(a["fark_1y"]) > tavan:
                HEALTH[f"firsat_rotasyon_{fon}_{a.get('kod')}_suphe"] = (f"NOT: {fon}→{a.get('kod')} farkı {a['fark_1y']} puan — "
                                                                       "gerçekçi değil (veri hatası olabilir), sinyal üretilmedi")
        adaylar = temiz
        if adaylar:
            a = adaylar[0]
            fark = "1 yıllık geçmişi yok" if a.get("fark_1y") is None else f"1 yılda {a['fark_1y']} puan önde"
            koy("para_piyasasi" if fon in CEPHANE else "borsa", f"rotasyon_{fon}", "DEĞERLENDİR",
                f"{fon} yerine {a.get('kod')} — {fark}, {a.get('aday_gun')} gündür aday",
                {"adaylar": adaylar}, f"{a.get('kod')} künyesini (kurucu, büyüklük, portföy) incele; geçişi değerlendir")
    # TAHVİL
    ta = (R.get("tahvil_analiz") or {}).get("fonlar") or {}
    def fark0(v):
        return next((x.get("fark_puan") for x in ((v.get("senaryo") or {}).get("senaryolar") or []) if x.get("verim_degisimi_puan") == 0), None)
    for kod, v in ta.items():
        if not isinstance(v, dict) or fark0(v) is None:
            continue
        f0, kal = fark0(v), (v.get("kalibrasyon") or {}).get("uygulandi")
        if kod in TAHVIL and f0 <= e["tahvil_cik_fark_3a"]:
            koy("tahvil", f"tahvil_cik_{kod}", "AZALT/ÇIK", f"{kod}: faiz sabit kalırsa 3 ayda para piyasasının {f0} puan gerisinde (kalibre model)",
                {"fark_3a_faiz_sabit": f0, "kalibre": kal, "basabas": (v.get("senaryo") or {}).get("basabas_verim_degisimi_puan")},
                f"{kod}'u satıp para piyasasına dönmeyi değerlendir")
        elif kod not in TAHVIL and kal and f0 >= e["tahvil_gir_fark_3a"] and (engel := tahvil_giris_engeli(kod, v, R.get("rakip_tarama"))):
            HEALTH[f"firsat_tahvil_gir_{kod}_guven"] = f"NOT: {kod} giriş sinyali verilmedi (model +{f0} puan diyor) — {engel}"
        elif kod not in TAHVIL and kal and f0 >= e["tahvil_gir_fark_3a"] and tl_n:
            # 1 Ara: TL stresi varken TL tahvil fonuna giriş önerilmez (faiz artırımı riski) — yalnızca not
            HEALTH.setdefault("firsat_tahvil_tl_stres", "NOT: TL stresi var — tahvil fonu giriş sinyalleri bastırıldı:")
            HEALTH["firsat_tahvil_tl_stres"] += f" {kod} (+{f0})"
        elif kod not in TAHVIL and kal and f0 >= e["tahvil_gir_fark_3a"]:
            koy("tahvil", f"tahvil_gir_{kod}", "AL/ARTIR", f"{kod}: faiz sabit kalsa bile 3 ayda para piyasasını {f0} puan geçiyor (kalibre model)",
                {"fark_3a_faiz_sabit": f0}, f"{kod} künyesini incele; kademeli giriş değerlendir")
    V.setdefault("tahvil", {"sinyaller": []})
    # BORSA
    b = R.get("bist100") or {}; bd = T.get("bist_dolar") or {}
    pnk = ((T.get("borsa_plani") or {}).get("panik_dibi") or {}).get("durum")
    rsi_ = b.get("rsi14_tamamlanmis")
    bk = {"panik_dibi": pnk == "ALARM", "rsi_asiri_satim": rsi_ is not None and rsi_ < e["borsa_rsi"],
          "dolar_bazinda_dip": bd.get("dipten_pct") is not None and bd["dipten_pct"] <= e["borsa_dolar_dipten"],
          "tl_stres_yok": not tl_n,
          "turkiye_ozgu_baski_yok": (ka.get("turkiye_vs_gelismekte") or {}).get("durum") != "TÜRKİYE'YE ÖZGÜ BASKI",
          "kuresel_kredi_normal": (ka.get("kuresel_kredi") or {}).get("durum") != "STRES"}
    if bk["panik_dibi"] and (bk["rsi_asiri_satim"] or bk["dolar_bazinda_dip"]):
        koy("borsa", "borsa_panik_dibi", "DEĞERLENDİR", "Panik dibi + aşırı satım/dolar bazında dip", bk,
            "Plan B gereği küçük ve kurala bağlı ek alımı konuş (otomatik alım yok)")
    elif bk["rsi_asiri_satim"] and bk["dolar_bazinda_dip"] and bk["tl_stres_yok"] and bk["turkiye_ozgu_baski_yok"] and bk["kuresel_kredi_normal"]:
        koy("borsa", "borsa_ucuz", "İZLE", "Aşırı satım + dolar bazında 1 yılın dibi; TL ve küresel stres yok", bk,
            "Ön sinyal: alım ancak panik dibi teyidiyle (plan B) — yakından izle")
    V.setdefault("borsa", {"sinyaller": []})["bekle"] = bk
    # YURT DIŞI HİSSE
    nz, sz = kg("nasdaq", "zirveden_pct"), kg("sp500", "zirveden_pct")
    if (nz is not None and nz <= e["yurtdisi_nasdaq_zirveden"]) or (sz is not None and sz <= e["yurtdisi_sp500_zirveden"]):
        koy("yurtdisi", "yurtdisi_hisse", "AL/ARTIR" if fed_gevseme else "DEĞERLENDİR",
            f"ABD borsaları düzeltmede (Nasdaq zirveden %{nz}, S&P %{sz})" + (" + Fed gevşeme beklentisi" if fed_gevseme else "")
            + (" — ABD seansı sürüyor, kapanışta teyit edilecek" if (kg("nasdaq", "son_bar_kismi_mi") or kg("sp500", "son_bar_kismi_mi")) else ""),
            {"nasdaq_zirveden": nz, "sp500_zirveden": sz, "fed_gevseme": fed_gevseme},
            "TEFAS yurt dışı hisse fonuyla %5-10'luk başlangıç payını değerlendir (Türkiye riskini dağıtır)")
    V.setdefault("yurtdisi", {"sinyaller": []})["bekle"] = {"nasdaq_zirveden": nz, "sp500_zirveden": sz, "fed_gevseme": fed_gevseme}
    # durum + bildirim (yeni sinyal → UYARI bir kez; süren → NOT; kalkan → NOT)
    try:
        once = json.load(open(FIRSAT_FILE, encoding="utf-8")) if os.path.exists(FIRSAT_FILE) else {}
    except Exception:
        once = {}
    simdi, bs = {}, NOW.strftime("%Y-%m-%d")
    # 24 Kas: eşiğin etrafında gidip gelen sinyal (20 Kas: altın 2. basamak 08:17 açıldı, 09:17 kalktı) yeniden açılınca
    # tekrar bildirim üretmesin → kalkan sinyaller 3 gün hatırlanır, bu sürede yeniden açılırsa yalnızca NOT
    def _gun(t):
        try:
            return (NOW.date() - datetime.strptime(str(t)[:10], "%Y-%m-%d").date()).days
        except Exception:
            return 99
    kalkan = {a: x for a, x in (once.get("_kalkan") or {}).items() if isinstance(x, dict) and _gun(x.get("kalkti")) <= 3}
    once = {a: x for a, x in once.items() if not a.startswith("_")}
    for varlik, v in V.items():
        aktif = [x for x in v["sinyaller"] if x["yon"] not in ("SUSTURULDU",)]
        oncelik = {"AL/ARTIR": 0, "AZALT/ÇIK": 0, "DEĞERLENDİR": 1, "İZLE": 2}
        aktif.sort(key=lambda x: oncelik.get(x["yon"], 9))
        v["durum"] = aktif[0]["yon"] if aktif else "BEKLE"
        for x in aktif:
            a = x["anahtar"]
            simdi[a] = {"sinyal": x["sinyal"], "yon": x["yon"], "ilk": (once.get(a) or {}).get("ilk", bs), "son": bs}
            x["ilk_gorulme"] = simdi[a]["ilk"]
            if x["yon"] == "İZLE":
                continue
            if a not in once and a in kalkan:
                HEALTH[f"firsat_{a}"] = (f"NOT: fırsat radarı sinyali yeniden açıldı ({kalkan[a].get('kalkti')} kalkmıştı; "
                                         f"3 gün içinde — yeniden bildirim yok): {x['sinyal']}")
            elif a not in once:
                HEALTH[f"firsat_{a}"] = f"UYARI: FIRSAT RADARI — {x['yon']}: {x['sinyal']} → {x['oneri']}"
            else:
                HEALTH[f"firsat_{a}"] = f"NOT: fırsat radarı sinyali sürüyor ({simdi[a]['ilk']}'den beri): {x['sinyal']}"
    for a, x in once.items():
        if a not in simdi and x.get("yon") != "İZLE":
            HEALTH[f"firsat_{a}_kalkti"] = f"NOT: fırsat radarı sinyali kalktı: {x.get('sinyal')}"
            kalkan[a] = {"sinyal": x.get("sinyal"), "yon": x.get("yon"), "kalkti": bs}
    kalkan = {a: x for a, x in kalkan.items() if a not in simdi}
    if kalkan:
        simdi["_kalkan"] = kalkan
    os.makedirs("output", exist_ok=True)
    json.dump(simdi, open(FIRSAT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ozet = {varlik: v["durum"] for varlik, v in V.items()}
    return {"ozet": ozet, "varliklar": V, "ortak": ortak, "esikler": e, "susturulan": sorted(sustur)}

def agir_slot():
    """Bu çalışma hangi 'ağır iş' penceresinde? Hafta sonu ve gün içi: yok (önbellek)."""
    if NOW.weekday() >= 5:
        return None
    if 7 <= NOW.hour < 12:
        return NOW.strftime("%Y-%m-%d") + "-sabah"
    if (NOW.hour == 18 and NOW.minute >= 40) or NOW.hour >= 19:
        return NOW.strftime("%Y-%m-%d") + "-aksam"
    return None


PANIK_VARSAYILAN = {"dusus_pct": -3.0, "hacim_kat": 1.8, "donus_pct": 1.5, "taban_min": 40}
BORSA_REFLEKS_FILE = "output/borsa_refleks.json"
REFLEKS_VARSAYILAN = {"hedef_adim_gun": 42, "hedef_adim_oran": 1 / 3, "hedef_taban_pct": 3.0, "iz_koruma_pct": 7.0,
                      "iz_koruma_islem": "kalan TIE'nin tamamını sat (iz süren koruma)"}

def borsa_refleks(plan, durum, kap, kap_t, hk, hk_t, bugun):
    """5 Ara (kullanıcı kararı: hedef zamanla iner + iz süren koruma). Saf hesap: dosya/ağ yok.
    - Hedef adımı: 'baslangic'tan her 'hedef_adim_gun' günde bir, ulaşılmamış satış hedefleri o günkü kapanışa olan
      mesafenin 'hedef_adim_oran'ı kadar iner; hedef asla kapanışın %'hedef_taban_pct' üstünden aşağı inmez, asla yükselmez.
    - İz süren koruma: başlangıçtan beri görülen en yüksek haftalık kapanışın %'iz_koruma_pct' altı (haftalık kapanış altı kuralı).
    Dönüş: (etkin kurallar listesi, yeni durum, notlar)."""
    rf = plan.get("refleks") or {}
    kurallar = [dict(k) for k in (plan.get("kurallar") or [])]
    if not rf.get("aktif"):
        return kurallar, durum, []
    e = {**REFLEKS_VARSAYILAN, **{k: v for k, v in rf.items() if k in REFLEKS_VARSAYILAN}}
    bas = rf["baslangic"]
    d = {"baslangic": bas, "adimlar": [], "en_yuksek_haftalik": None, "en_yuksek_tarih": None}
    if isinstance(durum, dict) and durum.get("baslangic") == bas:      # başlangıç değişirse sıfırdan
        d.update({k: durum.get(k, d[k]) for k in d})
    notlar = []
    # 1) iz süren koruma: başlangıçtan sonra biten haftaların en yüksek kapanışı (ilk çalışmada son biten hafta tohum)
    if hk is not None and (d["en_yuksek_haftalik"] is None or hk > d["en_yuksek_haftalik"]):
        d["en_yuksek_haftalik"], d["en_yuksek_tarih"] = float(hk), hk_t
    # 2) hedef adımları (yalnız tamamlanmış günlük kapanış adım tarihinde/sonrasında ise)
    t0 = datetime.strptime(bas, "%Y-%m-%d").date()
    while kap is not None and kap_t:
        sira = len(d["adimlar"]) + 1
        adim_t = (t0 + timedelta(days=e["hedef_adim_gun"] * sira)).strftime("%Y-%m-%d")
        if not (bugun >= adim_t and kap_t >= adim_t):
            break
        onceki = d["adimlar"][-1]["seviyeler"] if d["adimlar"] else {}
        yeni = {}
        for k in kurallar:
            if k["tip"] != "gunluk_kapanis_ustu" or k.get("gerceklesti"):
                continue
            s0 = float(onceki.get(k["ad"], k["seviye"]))
            if kap >= s0:                                   # zaten ulaşılmış: kural kendisi tetikler, dokunma
                yeni[k["ad"]] = s0
                continue
            s1 = kap + (s0 - kap) * (1 - e["hedef_adim_oran"])
            s1 = max(s1, kap * (1 + e["hedef_taban_pct"] / 100))
            yeni[k["ad"]] = float(round(min(s0, s1) / 10) * 10)
        d["adimlar"].append({"sira": sira, "tarih": adim_t, "uygulama": kap_t, "kapanis": kap, "seviyeler": yeni})
        notlar.append(f"{sira}. hedef adımı ({adim_t}, kapanış {kap:,.0f}): "
                      + ", ".join(f"{a} {onceki.get(a, next(k['seviye'] for k in kurallar if k['ad'] == a)):,.0f}→{v:,.0f}"
                                  for a, v in yeni.items()))
    son = d["adimlar"][-1]["seviyeler"] if d["adimlar"] else {}
    for k in kurallar:
        if k["ad"] in son:
            k["seviye_ilk"], k["seviye"] = k["seviye"], son[k["ad"]]
    if d["en_yuksek_haftalik"] is not None:
        iz = rf.get("iz_koruma") or {}
        kurallar.append({"ad": "iz_koruma", "tip": "haftalik_kapanis_alti",
                         "seviye": float(round(d["en_yuksek_haftalik"] * (1 - e["iz_koruma_pct"] / 100) / 10) * 10),
                         "islem": iz.get("islem") or e["iz_koruma_islem"], "gerceklesti": bool(iz.get("gerceklesti")),
                         "dayanak": f"en yüksek haftalık kapanış {d['en_yuksek_haftalik']:,.0f} ({d['en_yuksek_tarih']}) − %{e['iz_koruma_pct']:g}"})
    sonraki = (t0 + timedelta(days=e["hedef_adim_gun"] * (len(d["adimlar"]) + 1))).strftime("%Y-%m-%d")
    d["sonraki_adim"] = sonraki
    return kurallar, d, notlar

# ---- 22 Ara: KURAL SINAVI ("bu varlığı bugün sıfırdan alır mıydık?") ----
# Ders (22 Ara, kullanıcı): sistem "kural tetiklendi mi?" diye bakıyordu, "kural hâlâ doğru mu?" diye bakmıyordu →
# borsa fonları haftalarca para piyasasının gerisinde kaldı, kimse sormadı. Bu modül her ağır çalışmada sorar.
# Ölçü: fonlama faizi bugünküne yakınken (±bant) girilip 63 iş günü beklenseydi, para piyasası fonunun stopaj
# sonrası getirisini geçer miydi? Üç ayrı bantta aynı sonuç çıkmazsa hüküm SINIRDA (bant seçimine bağlı sonuç yok).
SINAV_DOSYA = "output/kural_sinavi.json"
SINAV_UFUK = 63
SINAV_BANTLAR = (3.0, 5.0, 8.0)
SINAV_GECER = {"ort": 1.0, "kazanma": 55.0}     # ikisi de ≥ → GEÇTİ; ikisi de altında → KALDI; karışık → SINIRDA
SINAV_MIN_BAGIMSIZ = 4                          # en az bu kadar ayrı 3 aylık dilim yoksa VERİ AZ
SINAV_TEYIT_GUN = 5                             # yeni hüküm bu kadar gün sürerse kesinleşir (gürültü telefon çaldırmasın)
SINAV_KURAL_GUN, SINAV_KURAL_FAIZ = 35, 2.0     # kural bu kadar gündür sınanmadıysa / faiz bu kadar değiştiyse NOT
SINAV_VARLIK = {"borsa": "Borsa fonu (BIST 30)", "altin": "Gram altın", "dolar": "Dolar", "abd_hisse": "ABD hissesi (TL)"}

def sinav_hukmu(ileri, aofm, simdi_aofm, bant):
    """ileri: varlık − net para piyasası (puan, tarih indeksli). Dönüş: ölçüler + hüküm. Saf hesap."""
    d = ileri.dropna()
    d = d[(aofm.reindex(d.index) - simdi_aofm).abs() <= bant]
    bagimsiz, son = 0, None
    for t in d.index:
        if son is None or (t - son).days >= 90:
            bagimsiz, son = bagimsiz + 1, t
    if bagimsiz < SINAV_MIN_BAGIMSIZ:
        return {"bant": bant, "hukum": "VERİ AZ", "bagimsiz_dilim": bagimsiz}
    ort, kaz = float(d.mean()), float((d > 0).mean() * 100)
    iyi = (ort >= SINAV_GECER["ort"], kaz >= SINAV_GECER["kazanma"])
    return {"bant": bant, "hukum": "GEÇTİ" if all(iyi) else ("KALDI" if not any(iyi) else "SINIRDA"),
            "kazanma_pct": round(kaz, 0), "ort_fark_puan": round(ort, 1),
            "kotu_onda_bir_puan": round(float(d.quantile(0.1)), 1), "bagimsiz_dilim": bagimsiz}

def sinav_yap(seriler, aofm, simdi_aofm):
    """seriler: {"ref": para piyasası fonu, "borsa": …} (fiyat serileri). Dönüş: {varlık: sonuç}."""
    df = pd.DataFrame(seriler).sort_index().ffill().dropna(subset=["ref"])
    a = aofm.reindex(aofm.index.union(df.index)).ffill().reindex(df.index)
    ileri = df.shift(-SINAV_UFUK) / df - 1
    net = ileri["ref"] * 0.825                                    # stopaj %17,5
    out = {}
    for ad in seriler:
        if ad == "ref":
            continue
        kazanc = ileri[ad]
        if ad == "abd_hisse":
            kazanc = kazanc.where(kazanc <= 0, kazanc * 0.825)    # yabancı hisse fonu da stopajlı
        fark = (kazanc - net) * 100
        bantlar = [sinav_hukmu(fark, a, simdi_aofm, b) for b in SINAV_BANTLAR]
        hukumler = {b["hukum"] for b in bantlar if b["hukum"] != "VERİ AZ"}
        orta = bantlar[1]
        out[ad] = {"ad": SINAV_VARLIK.get(ad, ad), "hukum": hukumler.pop() if len(hukumler) == 1 else ("SINIRDA" if hukumler else "VERİ AZ"),
                   **{k: v for k, v in orta.items() if k not in ("hukum", "bant")}, "bantlar": bantlar}
    return out

def sinav_durum(sonuc, onceki, bugun, teyit_gun=SINAV_TEYIT_GUN):
    """Hüküm değişikliğini teyit süresiyle kesinleştirir. İlk kayıt sessizdir. Saf hesap."""
    durum = {}
    for ad, x in sonuc.items():
        h, o = x["hukum"], dict((onceki or {}).get(ad) or {})
        if not o.get("hukum"):
            durum[ad] = {"hukum": h, "tarih": bugun}
            continue
        if h == o["hukum"] or h == "VERİ AZ":
            durum[ad] = {k: v for k, v in o.items() if k not in ("aday", "aday_ilk")}
            continue
        if o.get("aday") != h:
            o["aday"], o["aday_ilk"] = h, bugun
        gun = (datetime.strptime(bugun, "%Y-%m-%d") - datetime.strptime(o["aday_ilk"], "%Y-%m-%d")).days
        durum[ad] = ({"hukum": h, "tarih": bugun, "onceki_hukum": o["hukum"], "degisti": bugun} if gun >= teyit_gun else o)
    return durum

def _sinav_seri(ad, kolon=None):
    df = pd.read_csv(os.path.join("veri", ad + ".csv"))
    df.columns = [str(c).lower() for c in df.columns]
    k = kolon or ("close" if "close" in df.columns else df.columns[1])
    s = pd.Series(pd.to_numeric(df[k], errors="coerce").values, index=pd.to_datetime(df[df.columns[0]])).dropna().sort_index()
    return s[~s.index.duplicated(keep="last")]

def kural_sinavi(R):
    if not os.path.exists(os.path.join("veri", "fon_YLB.csv")):
        HEALTH["kural_sinavi_veri"] = "NOT: kural sınavı için veri/ arşivi yok — bu turda yapılmadı"
        return None
    ref, aofm = _sinav_seri("fon_YLB"), _sinav_seri("aofm")
    kur = _sinav_seri("usdtry_yahoo")
    orta = kur.rolling(5, center=True, min_periods=3).median()
    kur = kur[(kur / orta - 1).abs() <= 0.08]
    hiz = lambda s: s.reindex(s.index.union(ref.index)).ffill().reindex(ref.index)
    kur = hiz(kur)
    seriler = {"ref": ref, "borsa": hiz(_sinav_seri("fon_AKU")), "altin": hiz(_sinav_seri("ons_altin_usd")) * kur / 31.1034768,
               "dolar": kur, "abd_hisse": hiz(_sinav_seri("sp500")) * kur}
    simdi = ((R.get("tcmb") or {}).get("aofm") or {}).get("oran")
    simdi = float(simdi) if simdi is not None else float(aofm.iloc[-1])
    sonuc = sinav_yap(seriler, aofm, simdi)
    bugun = NOW.strftime("%Y-%m-%d")
    try:
        onceki = json.load(open(SINAV_DOSYA, encoding="utf-8")) if os.path.exists(SINAV_DOSYA) else {}
    except Exception:
        onceki = {}
    durum = sinav_durum(sonuc, onceki, bugun)
    os.makedirs("output", exist_ok=True)
    json.dump(durum, open(SINAV_DOSYA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    son_veri = ref.index[-1].strftime("%Y-%m-%d")
    if (NOW.replace(tzinfo=None) - ref.index[-1].to_pydatetime()).days > 45:
        HEALTH["kural_sinavi_veri"] = f"NOT: kural sınavının verisi {son_veri} tarihli — aylık veri çalışması gecikmiş olabilir"
    roller = set((AYAR.get("fonlar") or {}).values())
    for ad, x in sonuc.items():
        x.update({"elde": (ad == "altin" and (AYAR.get("bildirim_kapilari") or {}).get("altin_elde", True)) or (ad == "borsa" and "borsa" in roller), "kesin_hukum": durum[ad]["hukum"],
                  "degisti": durum[ad].get("degisti")})
        if x["elde"] and x["kesin_hukum"] == "KALDI":
            HEALTH[f"kural_sinavi_{ad}"] = (f"NOT: {x['ad']} sınavdan KALDI — bugünkü faiz düzeyinde para piyasasını geçme "
                                           f"%{x.get('kazanma_pct')}, ortalama fark {x.get('ort_fark_puan')} puan → tutmayı yeniden değerlendir")
    return {"tarih": bugun, "veri_sonu": son_veri, "aofm": simdi, "varliklar": sonuc}

def kural_yasi(kurallar, simdi_aofm, bugun):
    """Uzun süredir sınanmamış ya da faiz düzeyi değiştikten sonra sınanmamış kurallar. Saf hesap."""
    out = []
    for ad, x in (kurallar or {}).items():
        gun = (datetime.strptime(bugun, "%Y-%m-%d") - datetime.strptime(x["tarih"], "%Y-%m-%d")).days
        fark = abs(simdi_aofm - x["aofm"]) if simdi_aofm is not None else 0
        if gun > SINAV_KURAL_GUN or fark >= SINAV_KURAL_FAIZ:
            out.append(f"{ad} ({gun} gün" + (f", faiz {fark:.1f} puan değişti)" if fark >= SINAV_KURAL_FAIZ else ")"))
    return out

# ---- 15 Ara: ALIM-SATIM BİLDİRİMİ (telefona; kullanıcı kararı A). Arızalar ayrı: ariza.py (22 Ara'dan beri onlar da telefona) ----
# Yalnız kullanıcıyla anlaşılmış kapılar. Her kapı bir kez bildirilir; koşul kapanıp en az tekrar_gun gün sonra
# yeniden açılırsa tekrar bildirilir. Metinler herkese açık issue'ya gider: tutar/adet YOK.
BILDIRIM_FILE = "output/bildirim_durum.json"
BILDIRIM_VARSAYILAN = {"nasdaq_zirveden_alt": -20.0, "rotasyon_min_buyukluk": 1e9, "rotasyon_hafta": 4, "tekrar_gun": 3}
BILDIRIM_FIRSAT = ("doviz_gecis", "altin_zirve", "altin_stres_sonrasi", "mevduat_teklif")   # + tahvil_gir_/tahvil_cik_

def alim_satim_mi(anahtar, deger):
    """Sağlık listesindeki bir kayıt veri arızası değil de alım-satım olayı mı? (arıza kaydından ayrılır)"""
    v = str(deger)
    return (anahtar.startswith(("firsat_", "ozel_tahvil_"))
            or (anahtar.startswith("borsa_plani_") and "BORSA PLANI" in v)
            or (anahtar.startswith("pozisyon_") and "POZİSYON KURALI" in v))

# 22 Ara (kullanıcı: "tüm edge case ve standart durumları kapsasın"): her kapı ayrı işlev. Biri hata verirse diğerleri çalışır.
# Yeni koruma kapıları "incele" der, "sat" demez. Senaryolar: tests/test_senaryo.py
KORUMA_FILE = "output/koruma_durum.json"
GIDEN_FILE = "bildirim_giden.json"      # iş akışı, betikten önce GitHub'daki alim-satim kayıtlarını buraya yazar

def _gecerli(x, alt=-1e15, ust=1e15):
    """Sayı değilse, sonsuz/boşsa ya da makul aralık dışındaysa None (bozuk veri ne alarm üretir ne alarmı susturur)."""
    if isinstance(x, bool) or x is None or x == "":
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) and alt <= x <= ust else None

def _gun_fark(a, b):
    return (datetime.strptime(b[:10], "%Y-%m-%d") - datetime.strptime(a[:10], "%Y-%m-%d")).days

def is_gunu_farki(a, b):
    """a tarihinden b tarihine kadar geçen iş günü sayısı (a hariç, b dahil)."""
    d, son, n = datetime.strptime(a[:10], "%Y-%m-%d").date(), datetime.strptime(b[:10], "%Y-%m-%d").date(), 0
    while d < son:
        d += timedelta(days=1)
        n += is_gunu(d)
    return n

def arsiv_satirlari():
    """Günlük arşivin bugünden önceki satırları (eskiden yeniye). Dosya yoksa ya da bozuksa boş."""
    try:
        with open(ARSIV_FILE, encoding="utf-8") as f:
            r = [x for x in csv.DictReader(f) if len(x.get("tarih") or "") == 10]
        return sorted((x for x in r if x["tarih"] < NOW.strftime("%Y-%m-%d")), key=lambda x: x["tarih"])
    except Exception:
        return []

def _ars(rows, n, *kolonlar):
    """Sondan n. arşiv satırındaki ilk dolu kolon."""
    if len(rows) < n:
        return None
    return next((v for v in (_gecerli(rows[-n].get(k)) for k in kolonlar) if v is not None), None)

def _yuzde(yeni, eski):
    return round((yeni / eski - 1) * 100, 2) if yeni and eski and eski > 0 else None

def gram_simdi(R, rows):
    """Canlı gram, yoksa borsapy gram. Son arşive göre yarı/iki kat dışında kalan okuma bozuk sayılır."""
    ref = _ars(rows, 1, "gram_altin_canli", "gram_altin")
    alt, ust = (ref * 0.5, ref * 2) if ref else (100, 1e6)
    for v in ((R.get("gram_altin_canli") or {}).get("canli"), (R.get("tetikler") or {}).get("gram_altin")):
        v = _gecerli(v, alt, ust)
        if v is not None:
            return v
    return None

def kur_simdi(R, rows):
    ref = _ars(rows, 1, "usd")
    alt, ust = (ref * 0.5, ref * 2) if ref else (1, 1e5)
    for v in (((R.get("kuresel") or {}).get("usdtry_yahoo") or {}).get("son_fiyat"), ((R.get("doviz_altin") or {}).get("USD") or {}).get("last")):
        v = _gecerli(v, alt, ust)
        if v is not None:
            return v
    return None

def _nasdaq(R):
    return _gecerli((R.get("tetikler") or {}).get("nasdaq_zirveden_pct"), -95, 0.01)

def _kademe(acik, ad, baslik, metin, n):
    """n kademeyi birden açar; aynı anda yeni açılanlardan yalnız en üstteki gönderilir (bildirim_sec)."""
    for i in range(1, n + 1):
        acik[f"{ad}_k{i}"] = (baslik, metin)

INCELE = " Bu 'sat' demek değil; sebebine birlikte bakalım."

def kapi_plan(C, acik):
    for k, v in C["saglik"].items():
        v = str(v)
        if not v.startswith("UYARI"):
            continue
        if k.startswith("borsa_plani_") and "BORSA PLANI" in v:
            acik[k] = ("Borsa planı: " + k[len("borsa_plani_"):], v[len("UYARI: "):])
        elif k.startswith("pozisyon_") and "POZİSYON KURALI" in v:
            acik[k] = (f"Pozisyon kuralı: {k[len('pozisyon_'):]}", v[len("UYARI: "):])
        elif k.startswith("ozel_tahvil_"):
            acik[k] = (f"{k[len('ozel_tahvil_'):]}: şirket borcu eşiği aşıldı", v[len("UYARI: "):])

def kapi_firsat(C, acik):
    R, kapi = C["R"], C["kapi"]
    V = (((R.get("tetikler") or {}).get("firsat_radari") or {}).get("varliklar") or {})
    for sinif, x in V.items():
        for s in (x or {}).get("sinyaller") or []:
            a = (s.get("anahtar") or "") if isinstance(s, dict) else ""
            # 16 Ara: radarın yurt dışı "AL/ARTIR"ı ABD 10 yıllık faizin 1 ayda %6 düşmesine dayanıyor (piyasa vekili);
            # kullanıcının kapısı "Fed artırmayı bırakır / indirim işareti verir" — o yüzden telefona GİTMEZ.
            # Yurt dışı için telefona yalnız Nasdaq tetiği (yurtdisi_nasdaq); Fed kararını Claude toplantı sonrası elle izler.
            if a in BILDIRIM_FIRSAT or a.startswith(("tahvil_gir_", "tahvil_cik_")):
                acik[f"firsat_{a}"] = (f"{s.get('yon')}: {sinif}", f"{s.get('sinyal')} → {s.get('oneri')}")
            if a.startswith("rotasyon_"):
                aday = ((s.get("kosullar") or {}).get("adaylar") or [{}])[0]
                kod = aday.get("kod")
                sira = ((R.get("rakip_tarama") or {}).get("para_piyasasi") or {}).get("siralama") or []
                g = next((y.get("g") or [] for y in sira if y.get("kod") == kod), [])
                n, alt = int(kapi["rotasyon_hafta"]), float(kapi["rotasyon_min_buyukluk"])
                son = [b for _, b in g[-n:]]
                if kod and len(son) >= n and all((b or 0) >= alt for b in son):
                    acik[f"rotasyon_{a[len('rotasyon_'):]}_{kod}"] = (
                        f"Fon geçişi: {a[len('rotasyon_'):]} → {kod}",
                        f"{s.get('sinyal')}; {kod} {n} haftadır {alt / 1e9:g} milyar TL'nin üstünde → geçişi değerlendir")

def kapi_sinav(C, acik):
    """Kesinleşen hükme bakar (değişiklik gününe değil): o günün çalışması düşse de uyarı kaybolmaz; bildirim_sec bir kez çalar."""
    for ad, x in ((C["R"].get("kural_sinavi") or {}).get("varliklar") or {}).items():
        olcu = f"3 ayda para piyasasını geçme %{x.get('kazanma_pct')}, ortalama fark {x.get('ort_fark_puan')} puan"
        # hafif çalışmada sonuç önbellekten gelir → "elde" bugünkü ayardan okunur (22 Ara: satılan borsa için gereksiz uyarı)
        elde = C["kapi"].get("altin_elde", True) if ad == "altin" else (bool(BORSA) if ad == "borsa" else bool(x.get("elde")))
        if elde and x.get("kesin_hukum") == "KALDI":
            acik[f"sinav_{ad}_KALDI"] = (f"Sınavdan kaldı: {x.get('ad', ad)}", f"{olcu} → tutmayı yeniden değerlendir")
        elif not elde and x.get("kesin_hukum") == "GEÇTİ":
            acik[f"sinav_{ad}_GECTI"] = (f"Sınavı geçti: {x.get('ad', ad)}", f"{olcu} → girişi değerlendir")

def kapi_altin_alt(C, acik):
    g_alt, gram = _gecerli(C["kapi"].get("gram_altin_alt"), 1), C["gram"]
    if not g_alt or not gram:
        return
    C["askida"] += [k for k, x in (("altin_alt", 1), ("altin_alt_k2", 0.95), ("altin_alt_k3", 0.90)) if gram <= g_alt * x * 1.02]
    if gram > g_alt:
        return
    metin = f"Gram altın {gram:,.0f} TL ≤ {g_alt:,.0f} → altın payını tamamlamayı değerlendir"
    fark = _gecerli((C["R"].get("gram_altin_canli") or {}).get("fark_pct"))
    if fark is not None and abs(fark) > 7:
        metin += f" (dikkat: iki kaynak %{abs(fark):g} farklı, önce fiyatı doğrula)"
    acik["altin_alt"] = ("Altın: tamamlama seviyesi", metin)
    for n in (2, 3):                      # seviye güncellenmeden her %5 daha düşüşte yeniden haber ver
        if gram <= g_alt * (1 - 0.05 * (n - 1)):
            acik[f"altin_alt_k{n}"] = ("Altın: düşüş sürüyor", metin)

def kapi_nasdaq(C, acik):
    nz, e = _nasdaq(C["R"]), C["kapi"]["nasdaq_zirveden_alt"]
    if nz is not None and nz <= e + 3:
        C["askida"].append("yurtdisi_nasdaq")
    if nz is not None and nz <= e:
        acik["yurtdisi_nasdaq"] = ("Yurt dışı hisse: giriş tetiği", f"Nasdaq zirveden %{nz:g} (tetik %{e:g}) → yurt dışı hisse fonu girişini değerlendir")

def kapi_hatirlatma(C, acik):
    """Tarih tatile/hafta sonuna denk gelirse önceki iş gününe çekilir (2 Oca 2027 cumartesi → 31 Ara): vade kaçmasın."""
    for h in C["kapi"].get("hatirlatmalar") or []:
        try:
            t = datetime.strptime(h["tarih"], "%Y-%m-%d").date()
        except Exception:
            continue
        ilk = t if is_gunu(t) else onceki_is_gunu(t)
        if ilk <= NOW.date() <= t + timedelta(days=3):
            acik[f"hatirlatma_{h['tarih']}"] = ("Hatırlatma", h["metin"])

def _elde_fonlar():
    return list(CEPHANE) + list(BORSA) + list(TAHVIL)

def _fon(C, c):
    return (C["R"].get("fonlar") or {}).get(c) or {}

def kapi_fon_kayip(C, acik):
    """Para piyasası fonu bir günde değer kaybederse (olağan: her gün küçük artı)."""
    e = C["e"]["fon_gun_kayip"]
    kayip = {}
    for c in CEPHANE:
        fb = _fon(C, c)
        sp = fb.get("supheli_son") or {}
        g = min([x for x in (_gecerli(fb.get("gunluk_getiri_pct"), -100, 1000), _gecerli(sp.get("degisim_pct"), -100, 1000)) if x is not None], default=None)
        if g is not None and g <= e:
            kayip[c] = g
    if not kayip:
        return
    # aynı gün birden çok fon düşerse tek bildirim (27 Mar 2025'te üç fon birlikte düşmüştü)
    ad, g = ("hepsi" if len(kayip) > 1 else next(iter(kayip))), min(kayip.values())
    celiski = any(abs(_gecerli(((C["R"].get("fon_capraz") or {}).get(c) or {}).get("fark_pct")) or 0) > 0.05 or _fon(C, c).get("supheli_son") for c in kayip)
    _kademe(acik, f"fon_kayip_{ad}", f"{', '.join(sorted(kayip))}: para piyasası fonu değer kaybetti",
            ", ".join(f"{c} %{x:g}" for c, x in sorted(kayip.items())) + " (bir günde; olağanı her gün yaklaşık +%0,1). "
            + ("İki kaynağın fiyatı farklı, veri hatası olabilir. " if celiski else "") + INCELE.strip(), 2 if g <= -1 else 1)

def kapi_fon_geri(C, acik):
    """Para piyasası fonu benzerlerinin belirgin gerisinde kalırsa (içinde sorunlu kâğıt işareti)."""
    e = C["e"]["fon_ay_geri"]
    pp = (C["R"].get("rakip_tarama") or {}).get("para_piyasasi") or {}
    sira = {x.get("kod"): _gecerli(x.get("1a"), -100, 1000) for x in pp.get("siralama") or [] if isinstance(x, dict)}
    med = _gecerli(pp.get("medyan_1m"), -100, 1000)
    g30 = {c: _gecerli(_fon(C, c).get("getiri_30g_pct"), -100, 1000) for c in CEPHANE}
    v = [x for x in g30.values() if x is not None]
    for c in CEPHANE:
        f = [sira[c] - med] if sira.get(c) is not None and med is not None else []
        if g30[c] is not None and len(v) >= 3:
            f.append(g30[c] - float(np.median(v)))
        if f and min(f) <= e:
            acik[f"fon_geri_{c}"] = (f"{c}: benzerlerinin gerisinde",
                                     f"{c} son 1 ayda benzer para piyasası fonlarından {abs(min(f)):.2f} puan az kazandırdı (olağan fark en çok 0,1)." + INCELE)

def kapi_fon_donuk(C, acik):
    """Diğer fonların fiyatı güncelken bir fonun fiyatı günlerdir yayınlanmıyorsa (işleme kapanma işareti)."""
    bugun, t = C["bugun"], {}
    for c, fb in (C["R"].get("fonlar") or {}).items():
        try:
            t[c] = is_gunu_farki(fb["fiyat_tarihi"], bugun)
        except Exception:
            continue
    for c in _elde_fonlar():
        if c in t and t[c] >= C["e"]["fon_donuk_is_gunu"] and min(t.values()) <= t[c] - 2:
            acik[f"fon_donuk_{c}"] = (f"{c}: fiyatı yayınlanmıyor",
                                      f"{c} fiyatı {t[c]} iş günüdür yenilenmedi, diğer fonlar güncel. Fonun alım-satıma açık olduğunu bankandan kontrol et.")

def kapi_fon_erime(C, acik):
    """Fonun büyüklüğü/yatırımcısı son 60 kaydın ortancasına göre eridiyse (Tera/Pusula dersi)."""
    try:
        hist = json.load(open(FON_HIST, encoding="utf-8"))
    except Exception:
        return
    for c in _elde_fonlar():
        r = [(_gecerli(v[c].get("b"), 1), _gecerli(v[c].get("y"), 1)) for t, v in sorted(hist.items())
             if isinstance(v, dict) and isinstance(v.get(c), dict)]
        for i, (ad, e) in enumerate((("büyüklüğü", C["e"]["fon_erime"]), ("yatırımcı sayısı", C["e"]["fon_yatirimci"]))):
            x = [y[i] for y in r if y[i] is not None]
            if len(x) >= 20 and r[-1][i] is not None:
                f = _yuzde(r[-1][i], float(np.median(x[-60:])))
                if f is not None and f <= e:
                    acik[f"fon_erime_{c}"] = (f"{c}: fondan çıkış var", f"{c} {ad} son aylardaki olağan düzeyinin %{abs(f):.0f} altında." + INCELE)

def kapi_fon_durum(C, acik):
    """Fonun alım-satım durumu (AKTİF / işlem görmüyor …) değiştiyse. İlk kayıt sessiz."""
    eski = C["koruma"].setdefault("fon_durum", {})
    for c in _elde_fonlar():
        d = (_fon(C, c).get("bilgi") or {}).get("trading_status")
        if not d or not isinstance(d, str):
            continue
        o = eski.get(c)
        if not o or o.get("durum") == d:
            eski[c] = {"durum": d}
        elif _gun_fark(o.setdefault("degisti", C["bugun"]), C["bugun"]) <= 7:      # 7 gün açık kalır, sonra yeni durum olağan olur
            acik[f"fon_durum_{c}"] = (f"{c}: alım-satım durumu değişti", f"{c} durumu '{o['durum']}' → '{d}'. Bankandan kontrol et.")
        else:
            eski[c] = {"durum": d}

def kapi_reel(C, acik):
    k = {c: v for c, v in ((C["R"].get("tetikler") or {}).get("reel_getiri") or {}).items()
         if c in CEPHANE and isinstance(v, dict) and v.get("durum") == "ACIL"}
    if k:
        acik["reel_getiri"] = ("Para piyasası enflasyonun gerisinde", f"{', '.join(sorted(k))}: vergi sonrası getiri son dönemde enflasyonu geçemiyor → güvenli paranın yerini yeniden değerlendir")

def gecmis_gram(gun_once, rows):
    """gun_once takvim günü önceki gram altın: önce veri/ (ons × kur), yoksa günlük arşiv. En çok 10 gün eski değer."""
    hedef = (NOW - timedelta(days=gun_once)).strftime("%Y-%m-%d")
    try:
        def bul(ad):
            x = _sinav_seri(ad)
            x = x[x.index <= pd.Timestamp(hedef)]
            return float(x.iloc[-1]) if (pd.Timestamp(hedef) - x.index[-1]).days <= 10 else None
        o, k = bul("ons_altin_usd"), bul("usdtry_yahoo")
        if o and k:
            return o * k / 31.1034768
    except Exception:
        pass
    onceki = [x for x in rows if x["tarih"] <= hedef]
    return _ars(onceki, 1, "gram_altin_canli", "gram_altin") if onceki and _gun_fark(onceki[-1]["tarih"], hedef) <= 10 else None

def yavas_farklar(C):
    """Elde tutulan, para piyasası dışındaki varlıkların 90 günde net para piyasası getirisine farkı (puan)."""
    v = [x for x in (_gecerli(_fon(C, c).get("getiri_90g_pct"), -100, 1000) for c in CEPHANE) if x is not None]
    if not v:
        return {}
    net, out = float(np.median(v)) * (1 - STOPAJ_PP), {}
    if C["kapi"].get("altin_elde", True) and C["gram"]:
        g = _yuzde(C["gram"], gecmis_gram(90, C["ars"]))
        if g is not None:
            out["altin"] = ("Gram altın", g, round(g - net, 1), round(net, 1))
    for c in list(BORSA) + list(TAHVIL):
        g = _gecerli(_fon(C, c).get("getiri_90g_pct"), -100, 1000)
        if g is not None:
            out[c] = (c, g, round(g - net, 1), round(net, 1))
    return out

def kapi_yavas(C, acik):
    """Kural sınavının geç gördüğü yavaş ve uzun düşüş: 3 ayda para piyasasının belirgin gerisi."""
    for ad, (isim, g, fark, net) in C["yavas"].items():
        # sınırda gidip gelirken yeniden çalmasın: kademe ancak sınırın 5 puan üstüne çıkınca kapanır
        C["askida"] += [f"yavas_{ad}_k{i}" for i in range(1, 7) if fark <= C["e"]["yavas_puan"] - (i - 1) * C["e"]["yavas_adim"] + 5]
        if fark <= C["e"]["yavas_puan"]:
            n = 1 + int((C["e"]["yavas_puan"] - fark) // C["e"]["yavas_adim"])
            _kademe(acik, f"yavas_{ad}", f"Yavaş düşüş: {isim}",
                    f"{isim} son 3 ayda %{g:g}, para piyasası fonu net %{net:g}: {abs(fark):g} puan geride." + INCELE, min(n, 6))

def _degisim(simdi, rows, *kolon):
    return _yuzde(simdi, _ars(rows, 1, *kolon)), _yuzde(simdi, _ars(rows, 5, *kolon))

def _olcu(g1, g5):
    return ", ".join([f"{ad} %{g:+g}" for ad, g in (("1 günde", g1), ("5 iş gününde", g5)) if g is not None])

def kapi_altin_ani(C, acik):
    if not C["kapi"].get("altin_elde", True):
        return
    g1, g5 = _degisim(C["gram"], C["ars"], "gram_altin_canli", "gram_altin")
    e1, e5 = C["e"]["altin_gun"], C["e"]["altin_5g"]
    n = 2 if (g1 is not None and g1 <= 2 * e1) or (g5 is not None and g5 <= 1.75 * e5) else (
        1 if (g1 is not None and g1 <= e1) or (g5 is not None and g5 <= e5) else 0)
    if n:
        _kademe(acik, "altin_ani", "Ani düşüş: altın", "Gram altın " + _olcu(g1, g5) + "." + INCELE, n)

def kapi_kur(C, acik):
    k1, k5 = _degisim(C["kur"], C["ars"], "usd")
    d2 = _yuzde(C["kur"], _gecerli(((C["R"].get("doviz_altin") or {}).get("USD") or {}).get("last"), 1))
    celiski = d2 is not None and abs(d2) > 1.5
    e1, e5 = C["e"]["kur_gun"], C["e"]["kur_5g"]
    n = 2 if (k1 is not None and k1 >= 2.5 * e1) or (k5 is not None and k5 >= 2.5 * e5) else (
        1 if (k1 is not None and k1 >= e1) or (k5 is not None and k5 >= e5) else 0)
    if n:
        _kademe(acik, "kur_soku", "Dolar hızla yükseliyor", "Dolar " + _olcu(k1, k5) + (" (iki kaynak farklı, önce kuru doğrula)" if celiski else "") + ". TL'deki paranın ve altın payının dengesine birlikte bakalım.", n)

def kapi_faiz(C, acik):
    """Merkez Bankası'nın toplantı takvimi dışındaki hamlesi: kuralların ve mevduat/fon kıyasının dayanağı değişir."""
    R, bugun = C["R"], C["bugun"]
    ppk = set(PPK_TAKVIMI) | {POLITIKA_MANUEL.get("karar_tarihi"), POLITIKA_FAIZI.get("karar_tarihi")}
    toplanti = any(d and 0 <= _gun_fark(d, bugun) <= 14 for d in ppk)
    a, o = _gecerli(((R.get("tcmb") or {}).get("aofm") or {}).get("oran"), 0, 200), _ars(C["ars"], 5, "aofm")
    if a is not None and o is not None and abs(a - o) >= C["e"]["faiz_5g"] * (2.5 if toplanti else 1):
        acik["faiz_ara_hamle"] = ("Merkez Bankası fonlama faizini değiştirdi", f"Fonlama faizi 5 iş gününde %{o:g} → %{a:g}. Mevduat ve fon dengesine yeniden bakalım.")
    sec = (R.get("politika_faizi_oto") or {}).get("secilen") or {}     # elle girilmiş (eski olabilen) değer ara karar sayılmaz
    p = _gecerli(sec.get("oran"), 0, 200) if str(sec.get("kaynak") or "").startswith("OTOMAT") else None
    po = _ars(C["ars"], 5, "politika_faizi")
    if p is not None and po is not None and p != po and not toplanti:
        acik["faiz_ara_karar"] = ("Merkez Bankası ara karar aldı", f"Politika faizi takvim dışında %{po:g} → %{p:g} oldu. Bütün dağılıma yeniden bakalım.")

def kor_girdiler(C):
    """Alarmların dayandığı, şu an okunamayan veriler: {ad: etkilenen kapı ön ekleri}."""
    R, T, out = C["R"], C["R"].get("tetikler") or {}, {}
    if C["gram"] is None:
        out["altın fiyatı"] = ("altin_", "yavas_altin")
    if C["kur"] is None:
        out["dolar kuru"] = ("kur_soku",)
    if _nasdaq(R) is None:
        out["Nasdaq"] = ("yurtdisi_nasdaq",)
    if _gecerli(((R.get("tcmb") or {}).get("aofm") or {}).get("oran"), 0, 200) is None:
        out["fonlama faizi"] = ("faiz_", "firsat_mevduat")
    if _gecerli(T.get("brut_rezerv_4hafta_pct")) is None:
        out["Merkez Bankası rezervi"] = ("firsat_doviz_gecis",)
    if not T.get("firsat_radari"):
        out["fırsat kuralları"] = ("firsat_", "rotasyon_")
    if not R.get("kural_sinavi"):
        out["kural sınavı"] = ("sinav_",)
    if not C["ars"]:
        out["günlük arşiv"] = ("altin_ani", "kur_soku", "faiz_")
    if not C["yavas"] and (C["kapi"].get("altin_elde", True) or BORSA or TAHVIL):
        out["3 aylık karşılaştırma"] = ("yavas_",)
    oz, yaslar = ((T.get("ozel_tahvil") or {}).get("fonlar") or {}), []
    for c in _elde_fonlar():
        try:
            yaslar.append(is_gunu_farki(_fon(C, c)["fiyat_tarihi"], C["bugun"]))
        except Exception:
            out[f"{c} fiyatı"] = tuple(f"{a}_{c}" for a in ("fon_kayip", "fon_geri", "fon_donuk", "yavas"))
        if c not in BORSA and c not in oz:
            out[f"{c} içeriği"] = (f"ozel_tahvil_{c}",)
    if yaslar and min(yaslar) >= 3:
        out["fon fiyatları"] = ("fon_",)
    for k in C["hatali"]:
        out[f"'{k}' uyarısı"] = (k,)
    return out

def kapi_kor(C, acik):
    """Bir alarmın verisi üst üste iş günlerince alınamıyorsa o alarm çalışmıyor demektir. (İlk arıza bildirimi: ariza.py)"""
    d, bugun = C["koruma"].setdefault("kor", {}), C["bugun"]
    C["kor"] = kor_girdiler(C)
    for ad in list(d):
        if ad not in C["kor"]:
            d.pop(ad)
    uzun = {}
    for ad in C["kor"]:
        n = is_gunu_farki(d.setdefault(ad, bugun), bugun)
        if n >= C["e"]["kor_is_gunu"]:
            uzun[ad] = n
    if uzun:
        acik["kor_veri"] = ("Bazı uyarılar çalışmıyor", f"{', '.join(sorted(uzun))} {min(uzun.values())}+ iş günüdür okunamıyor; buna bağlı uyarılar çalmaz. Claude düzeltsin.")
    if str(C["saglik"].get("ayarlar", "OK")).startswith("UYARI"):
        acik["kor_ayar"] = ("Ayar dosyası bozuk", "Uyarı ayarları okunamadı, bazı uyarılar çalışmıyor olabilir. Claude düzeltsin.")

KAPILAR = {"plan": kapi_plan, "firsat": kapi_firsat, "sinav": kapi_sinav, "altin_alt": kapi_altin_alt, "nasdaq": kapi_nasdaq,
           "hatirlatma": kapi_hatirlatma, "fon_kayip": kapi_fon_kayip, "fon_geri": kapi_fon_geri, "fon_donuk": kapi_fon_donuk,
           "fon_erime": kapi_fon_erime, "fon_durum": kapi_fon_durum, "reel": kapi_reel, "yavas": kapi_yavas,
           "altin_ani": kapi_altin_ani, "kur_soku": kapi_kur, "faiz": kapi_faiz, "kor": kapi_kor}

def kapi_baglami(R, saglik, kapi, koruma=None, ars=None):
    ars = arsiv_satirlari() if ars is None else ars
    C = {"R": R, "saglik": dict(saglik or {}), "kapi": {**BILDIRIM_VARSAYILAN, **(kapi or {})}, "ars": ars, "hatali": [], "kor": {}, "askida": [],
         "e": {**KORUMA_ESIK, **((kapi or {}).get("koruma") or {})}, "bugun": NOW.strftime("%Y-%m-%d"),
         "koruma": koruma if isinstance(koruma, dict) else {}}
    for ad, f, bos in (("gram", lambda: gram_simdi(R, ars), None), ("kur", lambda: kur_simdi(R, ars), None), ("yavas", lambda: yavas_farklar(C), {})):
        try:
            C[ad] = f()
        except Exception as ex:
            C[ad] = bos
            HEALTH[f"kapi_{ad}_hazirlik"] = f"HATA: {type(ex).__name__}: {str(ex)[:80]}"
    return C

def kapilari_calistir(C):
    acik = {}
    for ad, f in KAPILAR.items():
        ek = {}
        try:
            f(C, ek)
        except Exception as ex:
            C["hatali"].append(ad)
            HEALTH[f"kapi_{ad}"] = f"HATA: {type(ex).__name__}: {str(ex)[:80]}"
        acik.update(ek)                   # hata öncesi bulunan kapılar da korunur
    return acik

def bildirim_kapilari(R, saglik, kapi, koruma=None, ars=None):
    """Şu an açık olan kapılar: {anahtar: (başlık, metin)}."""
    return kapilari_calistir(kapi_baglami(R, saglik, kapi, koruma, ars))

TEKRAR_YAVAS = 30                         # 3 aylık ölçü ağır hareket eder: aynı kademe 30 günden önce yeniden çalmaz (derinleşirse çalar)
TEYITSIZ = ("hatirlatma_",)               # takvim olayı: ikinci çalışmayı beklemez

def teyit_sec(acik, bekleyen, durum, simdi, dk=20):
    """Bir kapı ancak üst üste iki çalışmada açık görülürse çalar: tek seferlik bozuk okuma telefonu çaldırmaz.
    Zaten bildirilmiş ve hâlâ açık olanlar beklemez. Dönüş: (teyitli kapılar, yeni bekleyenler). Saf hesap."""
    t, yeni = {}, {}
    for k, v in acik.items():
        d = durum.get(k)
        if k.startswith(TEYITSIZ) or (isinstance(d, dict) and not d.get("kapali_ilk")):
            t[k] = v
            continue
        try:
            ilk = (bekleyen or {}).get(k)
            gecen = (datetime.strptime(simdi, "%Y-%m-%d %H:%M") - datetime.strptime(ilk, "%Y-%m-%d %H:%M")).total_seconds() / 60 if ilk else None
        except Exception:
            ilk, gecen = None, None
        if gecen is not None and gecen >= dk:
            t[k] = v
        else:
            yeni[k] = ilk or simdi
    return t, yeni

def _aile(k):
    m = re.match(r"(.+)_k(\d+)$", k)
    return (m.group(1), int(m.group(2))) if m else (k, 1)

def bildirim_sec(acik, durum, simdi, tekrar_gun=3, kor=(), askida=()):
    """Hangi açık kapı şimdi bildirilecek? Bir kapı açık kaldıkça yeniden çalmaz (hafta sonu, tatil ve radarın durduğu günler
    'kapandı' sayılmaz); kapandığı görülüp tekrar_gun gün geçtikten sonra yeniden açılırsa çalar. Verisi okunamayan kapı (kor)
    kapanmış sayılmaz. Aynı ailede birden çok kademe birden açılırsa yalnız en üstteki gönderilir. Saf hesap."""
    durum = {k: dict(v) for k, v in (durum or {}).items() if isinstance(v, dict)}
    bugun, yeni = simdi[:10], []
    def fark(t):
        try:
            return _gun_fark(t, bugun)
        except Exception:
            return None
    for k in sorted(acik):
        d = durum.get(k)
        kapali = fark(d.get("kapali_ilk")) if d and d.get("kapali_ilk") else None
        son = fark(d.get("son_acik")) if d and d.get("son_acik") else None
        if not d or son is None or son >= 30 or (kapali is not None and kapali >= (max(tekrar_gun, TEKRAR_YAVAS) if k.startswith("yavas_") else tekrar_gun)):
            yeni.append(k)
            durum[k] = {"bildirildi": simdi, "son_acik": bugun}
        else:
            d["son_acik"] = bugun
            d.pop("kapali_ilk", None)
    for k in list(durum):
        if k not in acik and k not in askida and not (kor and k.startswith(tuple(kor))):
            durum[k].setdefault("kapali_ilk", bugun)
            if (fark(durum[k]["kapali_ilk"]) or 0) > 180:
                durum.pop(k)
    ust = {}
    for k in yeni:
        a, n = _aile(k)
        ust[a] = max(ust.get(a, 0), n)
    return [k for k in yeni if _aile(k)[1] == ust[_aile(k)[0]]], durum

def gonderim_denetle(durum, giden, simdi, azami=3):
    """Son 5 günde bildirilen ama GitHub'da kaydı görülmeyen bildirimler (gönderim düşmüş) → yeniden gönder. giden=None: denetlenemedi."""
    tekrar = []
    if giden is None:
        return tekrar
    metin = "\n".join(str((x or {}).get("body") or "") for x in giden if isinstance(x, dict))
    for k, d in durum.items():
        if not d.get("kimlik"):
            continue
        if d["kimlik"] in metin or d.get("deneme", 1) >= azami or _gun_fark(d["bildirildi"], simdi) > 5:
            for a in ("kimlik", "baslik", "metin", "deneme"):
                d.pop(a, None)
        elif d["bildirildi"] != simdi:
            d["deneme"] = d.get("deneme", 1) + 1
            tekrar.append(k)
    return tekrar

def _json_oku(yol, varsayilan):
    try:
        with open(yol, encoding="utf-8") as f:
            x = json.load(f)
        return x if isinstance(x, type(varsayilan)) else varsayilan
    except Exception:
        return varsayilan

def _json_yaz(yol, veri):
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    with open(yol + ".tmp", "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=1)
    os.replace(yol + ".tmp", yol)

def alim_satim_bildirim(R):
    kapi = {**BILDIRIM_VARSAYILAN, **(AYAR.get("bildirim_kapilari") or {})}
    simdi = NOW.strftime("%Y-%m-%d %H:%M")
    d0, kor0 = _json_oku(BILDIRIM_FILE, {}), _json_oku(KORUMA_FILE, {})
    C = kapi_baglami(R, HEALTH, kapi, kor0)
    acik = kapilari_calistir(C)
    teyitli, bekleyen = teyit_sec(acik, kor0.get("bekleyen"), d0, simdi)
    yeni, d1 = bildirim_sec(teyitli, d0, simdi, int(kapi["tekrar_gun"]), kor=[o for v in C["kor"].values() for o in v], askida=[*bekleyen, *C["askida"]])
    for k in yeni:
        d1[k].update({"kimlik": f"{k}@{simdi}", "baslik": acik[k][0], "metin": acik[k][1], "deneme": 1})
    giden = _json_oku(GIDEN_FILE, {"okunamadi": []}) if os.path.exists(GIDEN_FILE) else None     # beklenen biçim: {"kayitlar": [...]}
    giden = giden.get("kayitlar") if isinstance(giden, dict) else None          # dosya yok/bozuk → denetleme, tekrar gönderme
    tekrar = gonderim_denetle(d1, giden, simdi)
    liste = [{"anahtar": k, "kimlik": d1[k]["kimlik"], "baslik": d1[k]["baslik"], "metin": d1[k]["metin"]} for k in yeni + tekrar]
    C["koruma"]["bekleyen"] = bekleyen
    _json_yaz(BILDIRIM_FILE, d1)
    _json_yaz(KORUMA_FILE, C["koruma"])
    if tekrar:
        HEALTH["bildirim_tekrar"] = f"NOT: GitHub'da kaydı görülmeyen bildirim yeniden gönderildi: {', '.join(tekrar)}"
    if str(os.environ.get("RADAR_BILDIRIM_TEST", "")).lower() == "true":
        liste.append({"anahtar": "deneme", "kimlik": f"deneme@{simdi}", "baslik": "Deneme bildirimi",
                      "metin": "Telefon bildirimi denemesi. Bu bildirim geldiyse alım-satım uyarıları da gelecek. Bu kaydı kapatabilirsin."})
    return {"yeni": liste, "acik": sorted(acik), "teyit_bekleyen": sorted(bekleyen), "calisma": os.environ.get("GITHUB_RUN_ID"),
            "okunamayan": sorted(C["kor"]), "yavas_fark_puan": {k: v[2] for k, v in C["yavas"].items()},
            "kapilar": {k: v for k, v in kapi.items() if k != "hatirlatmalar"},
            "hatirlatma_sayisi": len(kapi.get("hatirlatmalar") or [])}


def borsa_plani_kontrol(R, T):
    """17 Eki (kullanıcı kararı B): borsa pozisyonu satış/koruma kuralları + panik dibi alarmı.
    Tetiklenen ve 'gerceklesti' işaretlenmemiş her kural UYARI üretir → bildirim (Issue) gelir."""
    b = R.get("bist100") or {}
    barlar = [x for x in (b.get("son_5_bar") or []) if not x.get("kismi")]
    if not barlar:
        return {"not": "tamamlanmış günlük kapanış yok"}
    son = barlar[-1]; kap = son.get("k")
    hk = T.get("tez_cizgisi_referans_kapanis")
    out = {"son_kapanis": kap, "son_kapanis_tarihi": son.get("t"), "haftalik_kapanis": hk, "kurallar": []}
    plan = AYAR.get("borsa_plani") or {}
    e = {**PANIK_VARSAYILAN, **(AYAR.get("panik_dibi") or {})}
    taban_arsiv = {}
    if os.path.exists(ARSIV_FILE):
        try:
            import csv as _csv
            for row in _csv.DictReader(open(ARSIV_FILE, encoding="utf-8")):
                if row.get("tarih") and row.get("tum_taban") not in (None, ""):
                    taban_arsiv[row["tarih"]] = float(row["tum_taban"])
        except Exception as ex:
            out["arsiv_hata"] = f"{type(ex).__name__}: {str(ex)[:60]}"

    def _panik(x):
        tb = taban_arsiv.get(x.get("t"))
        return ((x.get("degisim_pct") or 0) <= e["dusus_pct"] and (x.get("hacim_orani") or 0) >= e["hacim_kat"]
                and (tb is None or tb >= e["taban_min"]))
    sbh = ((b.get("haftalik_kapanis") or {}).get("son_biten_hafta")) or {}
    # 5 Ara: refleks (hedef zamanla iner + iz süren koruma); durum dosyada, ayarlar.json'daki ilk seviyeler değişmez
    kurallar = plan.get("kurallar") or []
    if (plan.get("refleks") or {}).get("aktif"):
        durum0 = None
        if os.path.exists(BORSA_REFLEKS_FILE):
            try:
                durum0 = json.load(open(BORSA_REFLEKS_FILE, encoding="utf-8"))
            except Exception as ex:
                HEALTH["borsa_refleks_dosya"] = f"NOT: refleks durum dosyası okunamadı ({type(ex).__name__}) → sıfırdan"
        kurallar, durum1, notlar = borsa_refleks(plan, durum0, kap, son.get("t"), hk, sbh.get("hafta_sonu"),
                                                 NOW.strftime("%Y-%m-%d"))
        if durum1 != durum0:
            os.makedirs("output", exist_ok=True)
            with open(BORSA_REFLEKS_FILE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(durum1, f, ensure_ascii=False, indent=1)
            os.replace(BORSA_REFLEKS_FILE + ".tmp", BORSA_REFLEKS_FILE)
        for n in notlar:
            HEALTH[f"borsa_refleks_adim_{n.split('.')[0]}"] = f"NOT: BORSA PLANI refleksi — {n}"
        out["refleks"] = {"durum": durum1, "notlar": notlar}
    for k in kurallar:
        ertele = None
        if k.get("gerceklesti"):
            durum = "YAPILDI"
        else:
            ref = kap if k["tip"] == "gunluk_kapanis_ustu" else hk
            tetik = ref is not None and ((ref >= k["seviye"]) if k["tip"] == "gunluk_kapanis_ustu" else (ref < k["seviye"]))
            # 24 Eki (kullanıcı kararı A): haftalık koruma, seviyenin altına İLK kez inilen hafta bir PANİK GÜNÜ
            # içeriyorsa 1 hafta ertelenir (panikte dipte satmamak için). Ertesi hafta da altındaysa satış.
            if tetik and k["tip"] == "haftalik_kapanis_alti" and sbh.get("hafta_sonu"):
                bas = (datetime.strptime(sbh["hafta_sonu"], "%Y-%m-%d") - timedelta(days=6)).strftime("%Y-%m-%d")
                pg = [x for x in (b.get("son_10_bar") or [])
                      if not x.get("kismi") and bas <= x["t"] <= sbh["hafta_sonu"] and _panik(x)]
                ilk_hafta = sbh.get("onceki_k") is None or sbh["onceki_k"] >= k["seviye"]
                if pg and ilk_hafta:
                    tetik = False
                    ertele = {"panik_gunleri": [x["t"] for x in pg], "hafta_sonu": sbh["hafta_sonu"]}
                    HEALTH[f"borsa_plani_{k['ad']}_ertelendi"] = (
                        f"UYARI: BORSA PLANI — haftalık kapanış {ref} < {k['seviye']} AMA hafta içinde panik günü var "
                        f"({', '.join(ertele['panik_gunleri'])}) → '{k['islem']}' 1 HAFTA ERTELENDİ. Gelecek cuma da "
                        f"{k['seviye']} altında kapanırsa satış yapılır; üstünde kapanırsa iptal")
            durum = "ERTELENDİ (panik haftası)" if ertele else ("TETİKLENDİ" if tetik else "BEKLİYOR")
            if tetik:
                ne = "günlük kapanış" if k["tip"] == "gunluk_kapanis_ustu" else "haftalık kapanış"
                HEALTH[f"borsa_plani_{k['ad']}"] = (f"UYARI: BORSA PLANI — {ne} {ref} {'≥' if k['tip'] == 'gunluk_kapanis_ustu' else '<'} "
                                                    f"{k['seviye']} → {k['islem']}. Emri ilk iş günü 13:30'dan önce ver; "
                                                    + ("yapınca ayarlar.json'da borsa_plani → refleks → iz_koruma altına \"gerceklesti\": true yaz"
                                                       if k["ad"] == "iz_koruma" else
                                                       "yapınca ayarlar.json'da bu kurala \"gerceklesti\": true yaz"))
        ref = kap if k["tip"] == "gunluk_kapanis_ustu" else hk
        out["kurallar"].append({"ad": k["ad"], "tip": k["tip"], "seviye": k["seviye"], "islem": k["islem"], "durum": durum,
                                "uzaklik_pct": pct(k["seviye"], ref) if ref else None, **({"erteleme": ertele} if ertele else {}),
                                **({"seviye_ilk": k["seviye_ilk"]} if "seviye_ilk" in k else {}),
                                **({"dayanak": k["dayanak"]} if "dayanak" in k else {})})
    zd = plan.get("zaman_duragi") or {}
    if zd.get("tarih") and not zd.get("gerceklesti") and NOW.strftime("%Y-%m-%d") >= zd["tarih"]:
        HEALTH["borsa_plani_zaman_duragi"] = f"UYARI: BORSA PLANI — zaman durağı ({zd['tarih']}) geldi → {zd.get('islem', 'değerlendir')}"
    out["zaman_duragi"] = zd or None
    # panik dibi: önceki tamamlanmış gün panik (sert düşüş + yüksek hacim [+ taban sayısı]), son gün güçlü dönüş
    pnk = {"esikler": e, "durum": "YOK"}
    if len(barlar) >= 2:
        p_, d_ = barlar[-2], barlar[-1]
        taban = None
        if os.path.exists(ARSIV_FILE):
            try:
                import csv as _csv
                for row in _csv.DictReader(open(ARSIV_FILE, encoding="utf-8")):
                    if row.get("tarih") == p_["t"] and row.get("tum_taban") not in (None, ""):
                        taban = float(row["tum_taban"])
            except Exception as ex:
                pnk["arsiv_hata"] = f"{type(ex).__name__}: {str(ex)[:60]}"
        panik_gunu = ((p_.get("degisim_pct") or 0) <= e["dusus_pct"] and (p_.get("hacim_orani") or 0) >= e["hacim_kat"]
                      and (taban is None or taban >= e["taban_min"]))
        pnk.update({"panik_aday_gun": p_, "donus_gun": d_, "panik_gunu_taban": taban})
        if panik_gunu and (d_.get("degisim_pct") or 0) >= e["donus_pct"]:
            pnk["durum"] = "ALARM"
            HEALTH["panik_dibi"] = (f"UYARI: PANİK DİBİ ALARMI — {p_['t']} %{p_['degisim_pct']} düşüş, hacim {p_['hacim_orani']}× "
                                    f"(taban {taban if taban is not None else '?'}), ardından {d_['t']} %{d_['degisim_pct']} dönüş. "
                                    f"Küçük ve kurala bağlı alım KONUŞULACAK (otomatik alım değil)")
        elif (d_.get("degisim_pct") or 0) <= e["dusus_pct"] and (d_.get("hacim_orani") or 0) >= e["hacim_kat"]:
            pnk["durum"] = "PANİK GÜNÜ — ertesi gün dönüş bekleniyor"
    out["panik_dibi"] = pnk
    return out

def _yedek_siniflandir(fono):
    """6/12 Eki: birincil (Fonoloji) çalıştıysa yedek TEFAS fon/bilgi/ücret hataları bildirim üretmez."""
    for c in FUNDS:
        for _on in ("fon", "fon_bilgi", "fon_ucret"):
            if (fono or {}).get(c) and str(HEALTH.get(f"{_on}_{c}", "")).startswith("HATA"):
                HEALTH[f"yedek_borsapy_{_on}_{c}"] = HEALTH.pop(f"{_on}_{c}") + " (birincil Fonoloji çalıştı)"

def main():
    print(f"BIST RADAR başladı {NOW:%Y-%m-%d %H:%M} | bütçe {SURE_BUTCE_DK:.0f} dk, sert sınır {SURE_SERT_DK:.0f} dk", flush=True)
    if os.environ.get("RADAR_TEST_YAVAS"):                 # test: sert süre sınırı senaryosu (asılı kalan istek)
        time.sleep(float(os.environ["RADAR_TEST_YAVAS"]))
    if os.environ.get("RADAR_TEST_COKME"):
        raise RuntimeError("test amaçlı kontrollü çökme")
    R = {"ayarlar": {"kaynak": AYAR_KAYNAK, "fonlar": _FONLAR, "seviyeler": LEVELS, "politika_faizi": dict(POLITIKA_MANUEL)},
         "surum": "v3", "uretim_zamani_tr": NOW.strftime("%Y-%m-%d %H:%M:%S"),
         "not": "Kişisel veri yok. BIST verisi ~15 dk gecikmeli. Günlük göstergeler tamamlanmış barlarla."}
    R["politika_faizi_oto"] = politika_guncelle()     # 6 Ara (a): her hesaptan önce — TCMB tablosu, yoksa ayarlar.json

    R["bist100"] = index_block("XU100")
    R["bist30"] = index_block("XU030")
    R["sektor"] = {s: index_block(s, with_ma=False) for s in SEKTOR}

    prev = {}
    if os.path.exists(OUT):
        try:
            prev = json.load(open(OUT, encoding="utf-8"))
        except Exception:
            prev = {}
    # 3 Eki: ağır işler (fonlar, rakip/künye, EVDS, yabancı oranı) günde İKİ kez: sabah ilk çalışma ve
    # kesin kapanış fiyatlarının geldiği 18:40 sonrası. Eskiden 08,09,18,19 saatlerinin hepsinde çalışıyordu
    # (kota ve süre iki katı, TEFAS engelleme riski).
    slot = agir_slot()
    gunluk_saat = bool(slot) and prev.get("agir_slot") != slot
    R["agir_slot"] = slot if gunluk_saat else prev.get("agir_slot")
    zorla = str(os.environ.get("RADAR_AGIR", "")).lower() == "true"   # 5 Eki: Run workflow → "ağır çalıştır" kutusu
    if zorla:
        gunluk_saat = True   # slot kaydı değişmez: planlı sabah/akşam ağır çalışmaları etkilenmez
    R["agir_calisma"] = gunluk_saat
    R["agir_zorla"] = zorla
    agir_basarisiz = []

    R["genislik"] = (safe("genislik_tum_piyasa", lambda: breadth_scan("XUTUM", 100)) if bp else None) or {"hata": "alınamadı"}
    g30 = safe("genislik_bist30", lambda: breadth_scan("XU030", 25)) if bp else None
    if g30 is None and yf and os.path.exists(TICKERS_FILE):
        g30 = safe("yahoo_yedek_genislik", breadth_yahoo)
    R["genislik_bist30"] = g30 or {"hata": "alınamadı"}

    onceki_yab = prev.get("yabanci") or {}
    if bp and (gunluk_saat or not onceki_yab or "hata" in onceki_yab):
        fr = safe("yabanci_orani_toplu", foreign_ratios_toplu)        # 15 Eki: önce tek istek
        R["yabanci_kaynak"] = "İş Yatırım tarama (toplu)" if fr else None
        if not fr:
            fr = safe("yabanci_orani", foreign_ratios)                     # yedek: hisse hisse (150 sn sınırlı)
            if fr:
                R["yabanci_kaynak"] = "hisse hisse (yedek)"
                if str(HEALTH.get("yabanci_orani_toplu", "")).startswith("HATA"):
                    HEALTH["yabanci_orani_toplu"] = "NOT: " + HEALTH["yabanci_orani_toplu"][6:] + " (yedek yöntem çalıştı)"
        if fr:
            R["yabanci"] = safe("yabanci_trend", lambda: foreign_trend(fr))
        elif onceki_yab and "hata" not in onceki_yab:     # 12 Eki: kaynak yavaş/kapalı → önceki veri, bildirim yok
            R["yabanci"] = {**onceki_yab, "not_onbellek": "yabancı oranı bu turda alınamadı — önceki veri"}
            HEALTH["yabanci_orani"] = "NOT: " + str(HEALTH.get("yabanci_orani", ""))[:150] + " → önceki veri kullanıldı"
        else:
            R["yabanci"] = {"hata": "yabancı oranı alınamadı"}
    else:
        R["yabanci"] = onceki_yab
        if isinstance(R["yabanci"], dict):
            R["yabanci"] = {**R["yabanci"], "not_onbellek": "yabancı oranı günde 2 kez güncellenir"}

    fon_saati = gunluk_saat or not prev.get("fonlar")
    if fon_saati:
        fono = {c: safe(f"fonoloji_{c}", lambda c=c: fonoloji_fund(c)) for c in FUNDS} if os.environ.get("FONOLOJI_KEY") else {}
        bors = {c: safe(f"fon_{c}", lambda c=c: fund_block(c)) for c in FUNDS} if bp else {}
        R["fonlar_borsapy"], R["fonlar_fonoloji"] = bors, fono
        R["fonlar"] = {c: (fono.get(c) or bors.get(c)) for c in FUNDS}          # birincil: fonoloji
        R["fonlar_kaynak"] = {c: ("fonoloji" if fono.get(c) else ("borsapy" if bors.get(c) else "yok")) for c in FUNDS}
        R["fon_capraz"] = fon_capraz(fono, bors)
        if POZISYON_KURALLARI and bp:
            R["pozisyon_takip"] = pozisyon_takip()
        _yedek_siniflandir(fono)
        for c in FUNDS:   # 15 Eki: birincil Fonoloji başarısız ama TEFAS yedeği veriyi getirdiyse bildirim değil not
            if not fono.get(c) and bors.get(c) and str(HEALTH.get(f"fonoloji_{c}", "")).startswith("HATA"):
                HEALTH[f"fonoloji_{c}"] = "NOT: " + HEALTH[f"fonoloji_{c}"][6:] + " (yedek TEFAS verisi kullanıldı)"
        if bp and any(fono.values()) and not any(bors.values()):
            R["tefas_yedek_tekrar"] = 1        # 12 Eki: TEFAS yedek verisi alınamadı → alınana kadar her saat denenir
        if not any(R["fonlar"].values()):
            agir_basarisiz.append("fonlar")
        R["fonlar_zamani"] = NOW.strftime("%Y-%m-%d %H:%M")
        R["fon_akis"] = safe("fon_akis", lambda: fon_akis_trend(R["fonlar"]))
        R["fon_tutarlilik"] = safe("fon_tutarlilik", lambda: fon_tutarlilik(R))

    elif prev.get("fonlar"):
        R["fonlar"] = prev["fonlar"]
        onceki = str(prev.get("fonlar_zamani", "önceki çalışma")).split(" (önbellek")[0]
        R["fonlar_zamani"] = onceki + " (önbellek — TEFAS günde 1 fiyat)"
        R["fon_akis"] = prev.get("fon_akis", {})
        R["pozisyon_takip"] = prev.get("pozisyon_takip") or (pozisyon_takip() if (POZISYON_KURALLARI and bp) else {})
        for k in ("fonlar_borsapy", "fonlar_fonoloji", "fonlar_kaynak", "fon_capraz"):
            R[k] = prev.get(k)
        _yt = int(prev.get("tefas_yedek_tekrar") or 0)
        if _yt and bp:      # 12 Eki: sabah alınamayan TEFAS yedek verisi alınana kadar her saat tekrar denenir
            fono_p = prev.get("fonlar_fonoloji") or {}
            bors = {c: safe(f"fon_{c}", lambda c=c: fund_block(c)) for c in FUNDS}
            _yedek_siniflandir(fono_p)
            if any(bors.values()):
                R["fonlar_borsapy"], R["fon_capraz"] = bors, fon_capraz(fono_p, bors)
                R["tefas_yedek_zamani"] = NOW.strftime("%Y-%m-%d %H:%M")
            else:
                R["tefas_yedek_tekrar"] = _yt + 1
    _prt = prev.get("rakip_tarama") or {}
    _prt_surum = ((_prt.get("para_piyasasi") or {}).get("surum")) if isinstance(_prt, dict) else None
    # 12 Eki (kullanıcı kararı): tarama başarısızsa ağır pencere tüketilir; alınana kadar HER saatlik çalışmada
    # SADECE tarama yeniden denenir (tek deneme, devre kesicili) → veri alınabilen en erken saatte gelir.
    _rk_once = 0 if gunluk_saat else int(prev.get("rakip_tekrar") or 0)
    if bp and (gunluk_saat or not _prt or _prt_surum != RAKIP_SURUM or _rk_once > 0):
        TEFAS_DURUM["tek_deneme"] = not gunluk_saat and _rk_once > 0
        yeni = safe("rakip_tarama", rakip_tarama)
        if yeni is None and _prt:
            # 6 Eki: tarama başarısızsa bir önceki sonuç (tahvil adayları dahil) korunur
            R["rakip_tarama"] = _prt
            R["rakip_tarama_onbellek"] = str(_prt.get("zaman", "önceki"))
            HEALTH["rakip_tarama"] = HEALTH.get("rakip_tarama", "HATA") + " → önceki tarama korundu"
        else:
            R["rakip_tarama"] = yeni
        if yeni is None and not str(HEALTH.get("rakip_tarama", "")).startswith("NOT: süre"):
            R["rakip_tekrar"] = _rk_once + 1            # başarıya ya da bir sonraki ağır pencereye kadar her saat denenir
    else:
        R["rakip_tarama"] = prev.get("rakip_tarama")
    if bp:
        R["tcmb"] = tcmb_block()
        # 17 Ara: AOFM alınamazsa önceki çalışmanın değeri (≤7 gün) — yoksa mevduat/fon kıyası eksik kalır
        R["tcmb"]["aofm"], _aofm_eski = aofm_yedek(R["tcmb"].get("aofm"), (prev.get("tcmb") or {}).get("aofm"),
                                                   NOW.strftime("%Y-%m-%d"))
        if _aofm_eski:
            HEALTH["aofm_onceki_veri"] = f"NOT: fonlama faizi (AOFM) alınamadı → önceki değer kullanıldı (%{R['tcmb']['aofm'].get('oran')}, {R['tcmb']['aofm'].get('tarih')})"
        if os.environ.get("EVDS_API_KEY"):
            # 22 Ara: eksik kalan seri bir sonraki ağır çalışmayı (yarım gün) beklemez; ağır çalışmalar arasında en çok 5 kez yeniden denenir
            _evds_t = 0 if gunluk_saat else int(prev.get("evds_tekrar") or 0)
            _evds_eksik = [a for a, v in (prev.get("evds_resmi") or {}).items() if a not in EVDS_DENEME and isinstance(v, dict)
                           and (v.get("onceki_veri") or v.get("hata"))]
            _evds_yeniden = bool(_evds_eksik) and _evds_t < 5 and not gunluk_saat
            R["evds_tekrar"] = _evds_t + 1 if _evds_yeniden else _evds_t
            if gunluk_saat or _evds_yeniden or not prev.get("evds_resmi"):
                # 14 Ara: alınamayan seri önceki iyi verinin üstüne yazılmaz (14 Ara 08:17 bağlantı kopukluğu
                # tüm EVDS'yi boşalttı → rezerv koşulu düştü → yanlış "TL stresi YOK")
                R["evds_resmi"], _korunan = evds_birlestir(evds_resmi(), prev.get("evds_resmi"))
                R["evds_resmi_zamani"] = NOW.strftime("%Y-%m-%d %H:%M") + (" (kısmen önceki veri)" if _korunan else "")
                if _korunan:
                    HEALTH["evds_onceki_veri"] = (f"NOT: EVDS'den {len(_korunan)} seri alınamadı → önceki veri korundu: "
                                                  + ", ".join(_korunan))
            else:
                R["evds_resmi"] = prev["evds_resmi"]
                R["evds_resmi_zamani"] = str(prev.get("evds_resmi_zamani", "")).split(" (önbellek")[0] + " (önbellek)"
                # 5 Eki: enflasyon günü — sabah çalışması 10:00'daki veriyi kaçırdıysa sadece TÜFE'yi tazele
                tu = (R["evds_resmi"] or {}).get("tufe_endeks") or {}
                if tufe_yenile_gerekli(tu.get("tarih"), NOW):
                    ser = safe("evds_tufe_ek_cekim", lambda: _evds_frame("TP.TUKFIY2025.GENEL", freq="monthly"))
                    if ser is not None and len(ser) >= 13:
                        R["evds_resmi"] = {**R["evds_resmi"], "tufe_endeks": {"kod": "TP.TUKFIY2025.GENEL", **_ozet(ser),
                                           "aylik_pct": pct(ser.iloc[-1], ser.iloc[-2]), "yillik_pct": pct(ser.iloc[-1], ser.iloc[-13])}}
                        R["tufe_ek_cekim"] = NOW.strftime("%Y-%m-%d %H:%M")
        if gunluk_saat or "rezerv_rt" not in prev:      # 6 Ara (e): haftalık tablo → günde 2 kez yeter
            R["rezerv_rt"] = safe_not("rezerv_rt", rezerv_rt, "swap hariç rezerv göstergesi bu turda güncellenmedi") or prev.get("rezerv_rt")
        else:
            R["rezerv_rt"] = prev.get("rezerv_rt")
        R["enflasyon"] = safe("enflasyon", lambda: J(bp.Inflation().latest()))
        # 24 Ara: bu yalnız YEDEK (asıl kaynak EVDS'deki TÜİK endeksi). Asıl kaynak güncelken yedeğin düşmesi arıza değildir:
        # TCMB sitesinin sertifikası bozulunca telefon boş yere çaldı. Asıl kaynak yoksa ya da eskiyse HATA olarak kalır.
        _tu = (R.get("evds_resmi") or {}).get("tufe_endeks") or {}
        if R["enflasyon"] is None and _tu.get("aylik_pct") is not None and _tu.get("tarih") and _gun_fark(_tu["tarih"], NOW.strftime("%Y-%m-%d")) <= 75:
            HEALTH["enflasyon"] = "NOT: yedek kaynak okunamadı, enflasyon EVDS'den (TÜİK) geliyor — " + str(HEALTH.get("enflasyon", ""))[:120]
        R["tahvil"] = safe("tahvil", lambda: J(bp.bonds()))
        _v2 = next((x.get("yield") for x in (R["tahvil"] or []) if isinstance(x, dict) and str(x.get("maturity")) == "2Y"), None)
        if R["tahvil"] and not _makul_verim("2Y", _v2):   # 15 Eki: "çalıştı" ama yanlış veri → başarısız say, yedeğe geç
            HEALTH["tahvil"] = f"HATA: borsapy tahvil verisi makul değil (2Y={_v2}) — sayfa düzeni değişmiş olabilir"
            if KARNE_SAYAC.get("tahvil_faizi"):
                KARNE_SAYAC["tahvil_faizi"][1] -= 1
            R["tahvil"] = None
        if not R["tahvil"]:                   # 15 Eki: yedek okuyucular (doviz.com kendi okuma → TradingView)
            _birincil = str(HEALTH.get("tahvil", ""))[:100]
            _yedek = None
            for _ad, _fn in (("tahvil_doviz_kendi", tahvil_doviz_kendi), ("tahvil_tradingview", tahvil_tradingview)):
                _yedek = safe(_ad, _fn)
                if _yedek:
                    break
            if _yedek:
                R["tahvil"], R["tahvil_kaynak"] = _yedek, _yedek[0].get("kaynak")
                HEALTH["tahvil"] = f"NOT: borsapy (doviz.com) okunamadı ({_birincil}) → yedek kaynak: {R['tahvil_kaynak']}"
                if str(HEALTH.get("tahvil_doviz_kendi", "")).startswith("HATA"):
                    HEALTH["tahvil_doviz_kendi"] = "NOT: " + HEALTH["tahvil_doviz_kendi"][6:] + " (TradingView yedeği çalıştı)"
        else:
            R["tahvil_kaynak"] = "borsapy (doviz.com)"
        R["verim_arsivi"] = safe("verim_arsivi", lambda: verim_arsivi_guncelle(R.get("tahvil")))
        if gunluk_saat:                       # 15 Eki: TradingView 2 yıllık geçmiş (arşivle doğrulanır)
            R["verim_tv"] = safe("verim_gecmisi_tv", verim_gecmisi_tv)
        if gunluk_saat:                       # 9 Eki: dosya yoksa her saat aramıyordu → sadece ağır çalışmada
            if os.environ.get("EVDS_API_KEY"):
                R["verim_evds"] = safe("verim_evds", lambda: {k: v for k, v in verim_gecmisi_evds().items() if k != "seri"})
        R["doviz_altin"] = {k: safe(f"fx_{k}", lambda k=k: J(bp.FX(k).current)) for k in FX_LIST}
        _du = safe_not("fx_usd_gecmis", lambda: norm_ohlc(bp.FX("USD").history(period="3mo")),
                       "kur çapraz kontrolü yalnız Yahoo ile")            # 6 Ara (c): kurun ikinci kaynağı
        if _du is not None:
            _SERI["doviz_usd"] = _du
        R["takvim_tr"] = safe("takvim_tr", lambda: J(bp.economic_calendar(period="1w", country="TR").head(25)))
        R["takvim_abd_onemli"] = safe("takvim_abd", lambda: J(
            bp.EconomicCalendar().events(period="1w", country="US", importance="high").head(15)))

    if bp:
        gdf = safe("gram_altin_gecmis", lambda: bp.FX("gram-altin").history(period="1y"))
        if gdf is not None:
            try:
                gdf = norm_ohlc(gdf)
                R["gram_altin_1y"] = {"son": J(gdf["Close"].iloc[-1]), "zirve_1y": J(gdf["Close"].max()),
                                      "zirveden_pct": pct(gdf["Close"].iloc[-1], gdf["Close"].max()),
                                      "son_tarih": gdf.index[-1].strftime("%Y-%m-%d")}
                _SERI["gram"] = gdf                                   # 5 Kas: canlı gram kalibrasyonu için
            except Exception as e:
                HEALTH["gram_altin_gecmis"] = f"HATA: {e}"

    if yf:
        R["kuresel"] = {}
        for k, t in KURESEL.items():
            df = safe(f"yahoo_{k}", lambda t=t: norm_ohlc(
                yf.download(t, period="300d", interval="1d", auto_adjust=False, progress=False)))
            R["kuresel"][k] = (summarize(df, "yahoo", with_ma=False, bist=False, abd=(k in ABD_SEANS))
                               if df is not None else {"hata": "yok"})
            if df is not None:
                _SERI[f"Y:{k}"] = df
            sb = R["kuresel"][k].get("son_bar_tarihi")
            if sb:
                yas = (NOW.date() - datetime.strptime(sb, "%Y-%m-%d").date()).days
                if yas > 4:
                    HEALTH[f"yahoo_{k}_bayat"] = f"UYARI: {k} son verisi {sb} ({yas} gün önce) — Yahoo güncellemiyor olabilir"

    # 25 Ara: dünya turu — yalnız bilgi. Ölçümler ağır çalışmada (günde iki kez) okunur, takvim her çalışmada
    _olcum = prev["dunya_turu"].get("olcumler") if isinstance(prev.get("dunya_turu"), dict) else None
    if yf and (gunluk_saat or not _olcum):
        _olcum = safe("dunya_olcum", lambda: dunya_olcum(_olcum)) or _olcum
    R["dunya_turu"] = safe("dunya_turu", lambda: dunya_turu(_olcum))

    R["usdt_prim"] = safe("usdt_prim_hesap", lambda: usdt_prim(R))      # 30 Eki
    R["gram_altin_canli"] = safe("gram_altin_canli", lambda: gram_altin_canli(R))   # 5 Kas (hata #29)
    if is_gunu(NOW.date()):
        R["risk_primi"] = safe("risk_primi", lambda: risk_primi_guvenli(R))            # 1 Ara (CDS yerine)

    # ---- TETİKLER ----
    T = {}
    try:
        b = R["bist100"]; f = b["son_fiyat"]
        T["korunan_taban_mesafe_pct"] = pct(f, LEVELS["korunan_taban"])
        T["tez_cizgisi_mesafe_pct"] = pct(f, LEVELS["tez_cizgisi_haftalik"])
        T["k3_tetik_13000_alti_kapanis"] = bool(f < LEVELS["korunan_taban"] and not b["son_bar_kismi_mi"])
        T["k3_yaklasiyor_anlik"] = bool(f < LEVELS["korunan_taban"] and b["son_bar_kismi_mi"])
        wkc = b.get("haftalik_kapanis", {})
        hafta_tamam = (datetime.strptime(b["son_bar_tarihi"], "%Y-%m-%d").weekday() == 4
                       and not b["son_bar_kismi_mi"])
        hk = wkc.get("bu_hafta_son") if hafta_tamam else wkc.get("son_tamamlanan_hafta")
        if (wkc.get("son_biten_hafta") or {}).get("k") is not None:      # 24 Eki: doğru (son bitmiş) hafta
            hk = wkc["son_biten_hafta"]["k"]
        T["tez_cizgisi_referans_kapanis"] = hk
        T["tez_cizgisi_haftalik_kirildi"] = bool(hk and hk < LEVELS["tez_cizgisi_haftalik"])
        T["korunan_taban_3gun"] = all(12900 <= x["k"] <= 13500 for x in b["son_5_kapanis"][-3:])
        ma200 = b.get("hareketli_ortalamalar", {}).get("sma200")
        T["ma200_ustu"] = bool(ma200 and f > ma200)
        bk = R["sektor"]["XBANK"].get("gunluk_degisim_pct"); ix = b.get("gunluk_degisim_pct")
        if bk is not None and ix is not None:
            T["banka_minus_endeks_pct"] = round(bk - ix, 2)
            T["kamu_alim_proxy"] = "GÜÇLÜ" if bk - ix > 2 else ("VAR" if bk - ix > 0.7 else "YOK")
            T["kamu_alim_proxy_not"] = "ZAYIF PROXY: banka primi faiz indirimi beklentisinden de gelebilir; haberle teyit şart"
    except Exception as e:
        T["bist_tetik_hata"] = str(e)[:150]
    try:
        g = R.get("genislik", {}); g30 = R.get("genislik_bist30", {})
        T["genislik_tabana_kilitli_tum"] = g.get("tabana_kilitli")
        T["genislik_yukselen_orani_tum"] = g.get("yukselen_orani_pct")
        T["genislik_yukselen_orani_bist30"] = g30.get("yukselen_orani_pct")
        if g.get("yukselen_orani_pct") is not None and g30.get("yukselen_orani_pct") is not None:
            fark = round(g30["yukselen_orani_pct"] - g["yukselen_orani_pct"], 1)
            T["generaller_eksi_ordu_puan"] = fark
            taban = g.get("tabana_kilitli") or 0
            medyan = g.get("medyan_degisim_pct")
            genel_zayif = medyan is not None and medyan < -1.0
            T["yapay_taban_sinyali"] = bool(fark > 30 or (taban >= 15 and genel_zayif))
            T["yapay_taban_gerekce"] = ("generaller-ordu farkı >30 puan" if fark > 30 else
                                        ("çok hisse tabanda VE medyan hisse < -%1" if (taban >= 15 and genel_zayif) else
                                         ("tabanda çok hisse var ama genel piyasa zayıf değil — muhtemelen tasfiye hisseleri"
                                          if taban >= 15 else "yok")))
        T["yabanci_1hafta_puan"] = R.get("yabanci", {}).get("1hafta_degisim_puan")
        k = R.get("kuresel", {})
        T["nasdaq_zirveden_pct"] = k.get("nasdaq", {}).get("zirveden_pct")
        T["nasdaq_duzeltme_tetik"] = bool(T["nasdaq_zirveden_pct"] is not None and T["nasdaq_zirveden_pct"] <= NASDAQ_ESIK)
        T["altin_zirveden_pct"] = k.get("ons_altin", {}).get("zirveden_pct")
        T["altin_duzeltme_tetik"] = bool(T["altin_zirveden_pct"] is not None and T["altin_zirveden_pct"] <= ALTIN_ESIK)
        T["vix"] = k.get("vix", {}).get("son_fiyat")
        br = (R.get("doviz_altin") or {}).get("BRENT") or {}
        T["brent"] = br.get("last") if isinstance(br, dict) else None
        T["brent_kaynak"] = "borsapy"
        by = (k.get("brent_yahoo") or {}).get("son_fiyat")
        if T["brent"] and by:
            # 9 Kas (hata #29'un Brent ayağı): borsapy Brent ÖNCEKİ günün kapanışı (update_time D−1). Canlı Yahoo ile
            # kıyaslanınca gün içi %3+ petrol hareketi sahte "kaynak çelişkisi" bildirimi açıyordu (8 günde 30 çalışma).
            # Artık AYNI GÜNÜN kapanışları karşılaştırılır: borsapy'nin tarihindeki (ya da öncesindeki son) Yahoo kapanışı.
            bt = str(br.get("update_time") or "")[:10] if isinstance(br, dict) else ""
            ky, kt, lo, hi = by, "son (tarih bilinmiyor)", None, None
            ys = _SERI.get("Y:brent_yahoo")
            if bt and ys is not None:
                # 24 Kas: doviz.com'un "gün" değeri vadeli piyasanın gün sonu fiyatı değil, gün içinde bir anın fiyatı
                # (23 Kas: borsapy 86,66 = Yahoo'nun 18:52'deki fiyatı; Yahoo kapanışı ABD seansında %3 yükselip 89,37).
                # Bu yüzden kapanışla değil, Yahoo'nun AYNI GÜNKÜ gün içi aralığıyla (düşük–yüksek, ±%1) kıyaslanır.
                yd = ys.copy()
                ix = pd.to_datetime(yd.index)
                yd.index = (ix.tz_localize(None) if getattr(ix, "tz", None) is not None else ix).normalize()
                yd = yd[~yd.index.duplicated(keep="last")]
                yd = yd[yd.index.strftime("%Y-%m-%d") <= bt].dropna(subset=["Close"])
                if len(yd):
                    son = yd.iloc[-1]
                    ky, kt = float(son["Close"]), yd.index[-1].strftime("%Y-%m-%d")
                    if "Low" in yd and "High" in yd and pd.notna(son["Low"]) and pd.notna(son["High"]):
                        lo, hi = float(son["Low"]), float(son["High"])
            fark = round((T["brent"] / ky - 1) * 100, 2)
            if lo is not None and hi is not None:      # aralığın dışındaki uzaklık (içindeyse 0)
                b_ = T["brent"]
                aralik_fark = 0.0 if lo * 0.99 <= b_ <= hi * 1.01 else round(
                    ((b_ / (lo * 0.99) - 1) if b_ < lo * 0.99 else (b_ / (hi * 1.01) - 1)) * 100, 2)
            else:
                aralik_fark = fark
            T["brent_tarih"] = bt or None
            T["brent_capraz"] = {"borsapy": T["brent"], "borsapy_tarih": bt or None, "yahoo_ayni_gun": J(round(ky, 2)),
                                 "yahoo_gun_ici": [J(round(lo, 2)), J(round(hi, 2))] if lo is not None else None,
                                 "yahoo_tarih": kt, "yahoo_canli": by, "fark_pct": fark, "aralik_disi_pct": aralik_fark}
            # 30 Kas: Brent hiçbir karar kuralına girmiyor (yalnızca bilgi/arşiv). Yahoo BZ=F günlük barları ABD tatili ve
            # vade geçişlerinde güvenilmez (28 Kas cumartesi tarihli borsapy değeri, Yahoo'nun 27 Kas barı 93,5–98 iken canlı ~91).
            # Bir ayda 3 sahte bildirim, 0 gerçek sorun → çelişki artık NOT (bildirim açmaz), raporda görünür.
            if abs(aralik_fark) > 2:
                HEALTH["brent_kaynak_celiskisi"] = (f"NOT: Brent borsapy {T['brent']} ({bt or '?'}) Yahoo'nun aynı gün aralığının "
                                                   f"({round(lo, 2) if lo else '?'}–{round(hi, 2) if hi else '?'}, {kt}) %{aralik_fark} dışında — "
                                                   "vade geçişi ya da hatalı veri; haberle teyit et")
        # 5 Kas (hata #29): borsapy gram altın önceki günün kapanışı → canlı (ons × kur) değer birincil
        T["gram_altin_zirveden_pct_borsapy"] = (R.get("gram_altin_1y") or {}).get("zirveden_pct")
        gc = R.get("gram_altin_canli") or {}
        if gc.get("durum") == "OK":
            T["gram_altin"], T["gram_altin_zirveden_pct"] = gc["canli"], gc["zirveden_pct"]
            T["gram_altin_kaynak"] = "canlı (ons × USD/TRY, kalibre)"
        else:
            T["gram_altin"] = (R.get("gram_altin_1y") or {}).get("son")
            T["gram_altin_zirveden_pct"] = T["gram_altin_zirveden_pct_borsapy"]
            T["gram_altin_kaynak"] = "borsapy (önceki günün kapanışı)"
    except Exception as e:
        T["kuresel_tetik_hata"] = str(e)[:150]
    try:
        tc = R.get("tcmb") or {}
        a = (tc.get("aofm") or {}).get("oran"); pf = tc["politika_faizi"]["oran"]
        T["politika_faizi"] = pf
        T["ppk_kalan_gun"] = tc.get("ppk_kalan_gun")
        if a is not None:
            T["aofm"] = a
            T["aofm_eksi_politika"] = round(a - pf, 2)
            T["ortulu_para_politikasi"] = ("SIKILAŞMA" if a - pf > 1 else ("GEVŞEME" if a - pf < -1 else "NÖTR"))
            T["politika_faizi_kaynak"] = POLITIKA_FAIZI.get("kaynak")
            if abs(a - pf) > 5:       # 6 Ara (a): kaçırılmış bir faiz kararının izi olabilir
                HEALTH["politika_aofm_fark"] = (f"NOT: fonlama maliyeti %{a} politika faizinden (%{pf:g}) {a - pf:+.1f} puan farklı — "
                                                f"politika faizi güncel olmayabilir (kaynak: {POLITIKA_FAIZI.get('kaynak')})")
            a30 = (tc.get("aofm") or {}).get("30g_once")
            if a30 is not None:
                d30 = round(a - a30, 2)
                T["aofm_30g_degisim_puan"] = d30
                T["aofm_30g_yon"] = ("GEVŞEME — fon getirileri önümüzdeki haftalarda düşer" if d30 <= -1 else
                                     ("SIKILAŞMA — fon getirileri önümüzdeki haftalarda artar" if d30 >= 1 else "SABİT"))
    except Exception as e:
        T["tcmb_tetik_hata"] = str(e)[:120]

    akis_alarm = {}
    fa = R.get("fon_akis") or {}
    T["fon_akis_pencere_gun"] = fa.get("gun")
    sa = (R.get("rakip_tarama") or {}).get("sektor_akis") or {}
    T["fon_akis_sektor"] = sa
    akis_detay = {}
    for c in FUNDS:
        if c not in CEPHANE and c not in BORSA:
            continue   # 6 Eki: 'izleme' fonları (elimizde olmayan) alarm üretmez
        a = fa.get(c) or {}
        fk = ((R.get("fonlar") or {}).get(c) or {}).get("akis") or {}
        b_ = fk["buyukluk_30g_degisim_pct"] if fk.get("buyukluk_30g_degisim_pct") is not None else a.get("buyukluk_degisim_pct")
        y_ = fk["yatirimci_30g_degisim_pct"] if fk.get("yatirimci_30g_degisim_pct") is not None else a.get("yatirimci_degisim_pct")
        grup = "para_piyasasi" if c in CEPHANE else "bist30_endeks"
        ref = sa.get(grup) or {}
        mb, my = ref.get("medyan_buyukluk_30g"), ref.get("medyan_yatirimci_30g")
        gb = round(b_ - mb, 2) if (b_ is not None and mb is not None) else None
        gy = round(y_ - my, 2) if (y_ is not None and my is not None) else None
        akis_detay[c] = {"buyukluk_30g": b_, "yatirimci_30g": y_, "sektor_buyukluk_30g": mb,
                         "sektor_yatirimci_30g": my, "goreli_buyukluk": gb, "goreli_yatirimci": gy}
        if gb is not None or gy is not None:
            # sektör referansı varsa: fona ÖZGÜ çıkış (Tera/Pusula'yı ayırt eden buydu)
            if (gb is not None and gb <= -GORELI_ESIK_BUYUKLUK) or (gy is not None and gy <= -GORELI_ESIK_YATIRIMCI):
                akis_alarm[c] = {**akis_detay[c], "tur": "fona özgü (sektörden belirgin kötü)"}
        elif (b_ is not None and b_ <= -20) or (y_ is not None and y_ <= -15):
            akis_alarm[c] = {**akis_detay[c], "tur": "mutlak (sektör referansı yok)"}
        if b_ is not None and b_ <= MUTLAK_ACIL_ESIK and c not in akis_alarm:
            akis_alarm[c] = {**akis_detay[c], "tur": "mutlak acil (%50+ erime)"}
    T["fon_akis_detay"] = akis_detay
    T["fon_kitlesel_cikis_alarm"] = akis_alarm   # Tera/Pusula dersi: erken uyarı


    try:
        rt = R.get("rakip_tarama") or {}
        ozet = {}
        for grup in ("para_piyasasi", "bist30_endeks"):
            for kod, v in ((rt.get(grup) or {}).get("bizim") or {}).items():
                ad = [a["kod"] for a in (v.get("buyuk_adaylar") or [])]
                if ad:
                    ozet[kod] = ad
        T["rakip_gecis_adaylari"] = ozet
        olgun = {}
        for kod, adaylar in (rt.get("aday_izleme") or {}).items():
            grup = "para_piyasasi" if kod in RAKIP_GRUPLARI["para_piyasasi"]["bizim"] else "bist30_endeks"
            guncel = {a["kod"]: a for a in (((rt.get(grup) or {}).get("bizim") or {}).get(kod) or {}).get("buyuk_adaylar") or []}
            o = []
            for ak, v in adaylar.items():
                bb = (guncel.get(ak) or {}).get("basabas_gun")
                if v.get("olgun") and (bb is None or bb <= BASABAS_MAX_GUN):
                    o.append({"kod": ak, "aday_gun": v["aday_gun_sayisi"], "basabas_gun": bb,
                              "fark_1y": v.get("son_fark_1y")})
            if o:
                olgun[kod] = o
        # kalıcılık (≥20 iş günü, ≥28 gün) + başabaş (≤30 gün) şartlarını geçmiş adaylar → kullanıcıyla değerlendirilir
        T["rakip_olgun_adaylar"] = olgun
        vs = (rt.get("varlik_siniflari") or {})
        T["varlik_sinifi_ppf_ustu"] = vs.get("para_piyasasi_ustu") or {}
        T["varlik_sinifi_olgun"] = [k for k, v in (vs.get("para_piyasasi_ustu") or {}).items() if v.get("olgun")]
        # tahvil zamanlaması: piyasa ne bekliyor, kim alıyor, tahvil fonları nerede
        tz = {}
        verim = {str(x.get("maturity")): x.get("yield") for x in (R.get("tahvil") or []) if isinstance(x, dict)}
        pf_ = POLITIKA_FAIZI["oran"]
        if verim.get("2Y") is not None:
            tz["iki_yil_verim"] = verim["2Y"]
            tz["iki_yil_eksi_politika"] = round(verim["2Y"] - pf_, 2)   # >0: piyasa güçlü indirim FİYATLAMIYOR
        if verim.get("2Y") is not None and verim.get("10Y") is not None:
            tz["egri_egimi_10y_2y"] = round(verim["10Y"] - verim["2Y"], 2)  # <0: ters eğri
        pkaf = ((R.get("evds_resmi") or {}).get("pka_faiz_beklentisi") or {}).get("son")
        tz["pka_politika_faizi_beklentisi"] = pkaf
        if pkaf is not None:
            tz["beklenen_indirim_puan"] = round(pf_ - pkaf, 2)
        tz["yabanci_dibs_net_4hafta"] = T.get("yabanci_dibs_net_4hafta")
        kb = (vs.get("siniflar") or {}).get("Kamu borçlanma (devlet tahvili)") or {}
        tz["kamu_borclanma_ppf_farki_1a"] = kb.get("ppf_farki_1a")
        tz["kamu_borclanma_ppf_farki_3a"] = kb.get("ppf_farki_3a")
        tz["aofm_30g_yon"] = T.get("aofm_30g_yon")
        T["tahvil_zamanlama"] = tz
        T["rakip_supheli"] = {g: (rt.get(g) or {}).get("supheli_yuksek") for g in ("para_piyasasi", "bist30_endeks")}
    except Exception as e:
        T["rakip_hata"] = str(e)[:120]

    # Reel getiri (Blok 5)
    ev = R.get("evds_resmi") or {}
    tu = ev.get("tufe_endeks") or {}
    if tu.get("aylik_pct") is not None:
        T["tufe_aylik"], T["tufe_kaynak"] = tu["aylik_pct"], f"TÜİK resmi (EVDS, {tu.get('tarih')})"
        T["tufe_yillik"] = tu.get("yillik_pct")
        T["tufe_3ay"] = tu.get("uc_aylik_pct")
    else:
        tufe = find_monthly_cpi(R.get("enflasyon"))
        T["tufe_aylik"] = tufe if tufe is not None else TUFE_AYLIK_MANUEL
        T["tufe_kaynak"] = "borsapy enflasyon" if tufe is not None else "MANUEL (betikteki sabit)"
    try:
        yh = ev.get("yabanci_hisse_net_haftalik") or {}
        yd = ev.get("yabanci_dibs_net_haftalik") or {}
        T["yabanci_hisse_net_son_hafta"] = yh.get("son"); T["yabanci_hisse_net_4hafta"] = yh.get("son_4_hafta_toplam")
        T["yabanci_dibs_net_4hafta"] = yd.get("son_4_hafta_toplam"); T["yabanci_veri_tarihi"] = yh.get("tarih")
        T["pka_12ay_enflasyon_beklentisi"] = (ev.get("pka_12ay_enflasyon") or {}).get("son")
        T["brut_rezerv_4hafta_pct"] = (ev.get("brut_doviz_rezerv") or {}).get("4hafta_degisim_pct")
        T["mevduat_tl_1ay_brut"] = (ev.get("mevduat_tl_1ay") or {}).get("son")
        T["mevduat_tl_3ay_brut"] = (ev.get("mevduat_tl_3ay") or {}).get("son")
        kb = (ev.get("pka_kur_beklentisi") or {}).get("son")
        usd = ((R.get("doviz_altin") or {}).get("USD") or {}).get("last")
        if kb is not None and usd:
            artis = pct(kb, usd) if kb > 5 else kb          # seviye (TL) ise spota göre %, değilse zaten %
            T["beklenen_kur_artisi_12ay_pct"] = artis
            pf = POLITIKA_FAIZI["oran"]
            T["dolar_makasi_puan"] = round(pf - artis, 2)
            T["dolar_gecis_tetik"] = bool(pf - artis < 8)
    except Exception as e:
        T["evds_tetik_hata"] = str(e)[:150]
    try:
        b = R["bist100"]
        kap = [x["k"] for x in b["son_5_kapanis"]]
        if b["son_bar_kismi_mi"]:
            kap = kap[:-1]
        ma200 = (b.get("hareketli_ortalamalar") or {}).get("sma200")
        iki_gun = bool(ma200 and len(kap) >= 2 and all(x > ma200 for x in kap[-2:]))
        gen_ok = ((R.get("genislik") or {}).get("yukselen_orani_pct") or 0) >= 55
        yab_ok = (T.get("yabanci_hisse_net_son_hafta") or 0) > 0
        T["k3_donus_kapisi"] = {"ma200": ma200, "ma200_ustu_2gun": iki_gun, "genislik_katilim": gen_ok,
                                "yabanci_net_alici": yab_ok, "TETIK": bool(iki_gun and gen_ok and yab_ok)}
        T["k3_dusus_kapisi_TETIK"] = T.get("k3_tetik_13000_alti_kapanis")
    except Exception as e:
        T["k3_kapi_hata"] = str(e)[:120]
    reel = {}
    for c, fb in (R.get("fonlar") or {}).items():
        if c in CEPHANE and fb and fb.get("getiri_30g_pct") is not None:
            reel[c] = reel_durum(fb["getiri_30g_pct"], fb.get("getiri_90g_pct"), T["tufe_aylik"], T.get("tufe_3ay"))
    T["reel_getiri"] = reel
    reel_t = {}
    for c, fb in (R.get("fonlar") or {}).items():
        if c in TAHVIL and fb and fb.get("getiri_30g_pct") is not None:
            brut = fb["getiri_30g_pct"]; net_g = brut * (1 - STOPAJ_PP)
            reel_t[c] = {"brut_30g_pct": brut, "net_30g_pct": round(net_g, 2),
                         "reel_net_pct": round(net_g - T["tufe_aylik"], 2), "durum": "BİLGİ (tahvil: kurallar pozisyon takibinde)"}
    T["reel_getiri_tahvil"] = reel_t
    T["pozisyon_takip"] = R.get("pozisyon_takip") or {}
    T["reel_getiri_yontem"] = (f"NET: getiri×(1-{STOPAJ_PP}) − TÜFE. 6 Ara: karar 90 günlük fon getirisi − son 3 ay TÜFE "
                               f"(aylık ortalama; Ocak/Nisan zam ayları tek başına alarm üretmesin), yoksa 30 gün − aylık TÜFE; "
                               f"ALARM <{REEL_ALARM}, ACİL ≤{REEL_ACIL} (aylık %)")
    # 6 Ara (c, e): ikinci kaynak kontrolleri ve TL stresi göstergeleri (DTH, swap hariç net rezerv)
    T["kur_capraz"] = safe("kur_capraz_hesap", lambda: kur_capraz(R))
    T["bist_capraz"] = safe_not("yahoo_bist_capraz", lambda: bist_capraz(R), "BIST çapraz kontrolü bu turda yapılamadı") if yf else None
    def _gosterge():
        try:
            g0 = json.load(open(REZERV_GECMIS_FILE, encoding="utf-8")) if os.path.exists(REZERV_GECMIS_FILE) else {}
        except Exception:
            g0 = {}
        o, g1 = tl_stres_gosterge(R, g0)
        if g1 != g0:
            os.makedirs("output", exist_ok=True)
            with open(REZERV_GECMIS_FILE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(dict(sorted(g1.items())[-120:]), f, ensure_ascii=False, indent=1)
            os.replace(REZERV_GECMIS_FILE + ".tmp", REZERV_GECMIS_FILE)
        return o
    T["tl_stres_gosterge"] = safe("tl_stres_gosterge_hesap", _gosterge)
    T["borsa_plani"] = safe("borsa_plani_hesap", lambda: borsa_plani_kontrol(R, T))
    # 30 Eki: piyasa takvimi, küresel para akışı, BIST dolar bazı, USDT primi, kalibrasyon
    T["piyasa_takvimi"] = safe("piyasa_takvimi_hesap", piyasa_takvimi)
    T["kuresel_akis"] = safe("kuresel_akis_hesap", lambda: kuresel_akis(R))
    T["bist_dolar"] = safe("bist_dolar_hesap", bist_dolar)
    T["usdt_prim"] = R.get("usdt_prim")
    T["ozel_tahvil"] = safe("ozel_tahvil_hesap", lambda: ozel_tahvil_kontrol(R))     # 20 Eki
    R["tetikler"] = T
    # 7 Eki: tahvil analizi (etkin süre + senaryo) — ağır çalışmada; diğerlerinde önceki sonuç
    if bp and (gunluk_saat or not prev.get("tahvil_analiz")):
        R["tahvil_analiz"] = safe("tahvil_analiz", lambda: tahvil_analiz(R)) or prev.get("tahvil_analiz")
    else:
        R["tahvil_analiz"] = prev.get("tahvil_analiz")
    R["tetikler"]["kalibrasyon"] = safe("kalibrasyon_hesap", lambda: kalibrasyon_ozet(R))    # 30 Eki
    R["tetikler"]["firsat_radari"] = safe("firsat_radari_hesap", lambda: firsat_radari(R))  # 31 Eki
    R["arsiv"] = safe("gunluk_arsiv", lambda: gunluk_arsiv(R))
    # 22 Ara: kural sınavı ağır çalışmada yapılır, hafif çalışmada önceki sonuç taşınır
    R["kural_sinavi"] = (safe("kural_sinavi_hesap", lambda: kural_sinavi(R)) if gunluk_saat or not prev.get("kural_sinavi")
                         else prev.get("kural_sinavi"))
    _eski_kural = safe("kural_yasi_hesap", lambda: kural_yasi(AYAR.get("kural_sinavlari"),
                       ((R.get("tcmb") or {}).get("aofm") or {}).get("oran"), NOW.strftime("%Y-%m-%d")))
    if _eski_kural:
        HEALTH["kural_sinavi_gecikti"] = "NOT: yeniden sınanması gereken kurallar: " + ", ".join(_eski_kural)
    R["bildirim"] = safe("bildirim_hesap", lambda: alim_satim_bildirim(R))     # 15 Ara: telefona alım-satım anı

    # ---- SAĞLIK ----
    R["fonoloji_cagri"] = dict(FONOLOJI_SAYAC)
    R["kaynak_karnesi"] = safe("kaynak_karnesi_hesap", kaynak_karnesi)
    # 6 Eki: ağır çalışmanın kritik parçası başarısızsa pencere "kullanılmış" sayılmaz → sonraki çalışma yeniden dener
    if agir_basarisiz and not zorla:
        R["agir_slot"] = prev.get("agir_slot")
        R["agir_tekrar_denenecek"] = agir_basarisiz
    for _k in list(HEALTH):
        HEALTH[_k] = _gizle(HEALTH[_k])
    bad = {k: v for k, v in HEALTH.items() if v != "OK"}
    # 6 Eki: kendi kendini onaran durumlar ("NOT:") ve yedek kaynak hataları bildirim (Issue) üretmez
    bp_bad = {k: v for k, v in bad.items()
              if not k.startswith(("yahoo_yedek", "yedek_")) and not str(v).startswith("NOT:")}
    R["calisma_suresi_dk"] = round(gecen_dk(), 1)
    # 15 Ara: alım-satım olayları (fırsat, borsa planı, pozisyon, özel tahvil) arıza sayılmaz — onlar telefona
    # ayrı bildirimle gider (R["bildirim"]); arıza kaydını ariza.py yönetir (22 Ara: iki çalışma sürerse telefona gider)
    ariza = sorted(k for k, v in bp_bad.items() if not alim_satim_mi(k, v))
    R["saglik"] = {"ozet": "TAMAM" if not bp_bad else "SORUN VAR", "issue_tetikleyen": sorted(bp_bad),
                   "ariza_ozet": "TAMAM" if not ariza else "SORUN VAR", "ariza_tetikleyen": ariza,
                   "sure_dk": round(gecen_dk(), 1), "en_yavas_moduller_sn": en_yavaslar(),
                   "hatali_moduller": bad, "tum_moduller": HEALTH,
                   "aciklama": "SORUN VAR ise bir veya daha fazla modül kırıldı; yedekler devrede olabilir. GitHub Issue açılır."}

    if hasattr(signal, "SIGALRM"):
        signal.alarm(0)                       # 12 Eki: yazım sırasında kesilip yarım JSON kalmasın
    os.makedirs("output", exist_ok=True)
    R["son_basarili"] = R.get("uretim_zamani_tr")
    json.dump(R, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"SAGLIK: {R['saglik']['ozet']} | süre {R['calisma_suresi_dk']} dk | en yavaş: {en_yavaslar(5)}", flush=True)
    for k, v in bad.items():
        print(" -", k, v)

def _alarm(signum, frame):
    raise SureAsimi(f"{SURE_SERT_DK:g} dk sert süre sınırı aşıldı (o an çalışan modül: {CALISAN[0] or 'ana akış'})")

if __name__ == "__main__":
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(max(1, int(SURE_SERT_DK * 60 - (time.time() - BASLANGIC))))
    try:
        main()
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
    except (Exception, SureAsimi) as e:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
        # 3 Eki: çökmede bir önceki çalışmanın verisi (önbellekler) korunur, sadece sağlık güncellenir
        os.makedirs("output", exist_ok=True)
        onceki = {}
        try:
            if os.path.exists(OUT):
                onceki = json.load(open(OUT, encoding="utf-8"))
        except Exception:
            onceki = {}
        onceki.update({"uretim_zamani_tr": NOW.strftime("%Y-%m-%d %H:%M:%S"),
                       "cokme": _gizle(f"{type(e).__name__}: {e}"),
                       "saglik": {"ozet": "SORUN VAR",
                                  "hatali_moduller": {"ana_akis": _gizle(f"{type(e).__name__}: {e}")},
                                  "tum_moduller": {k: _gizle(v) for k, v in HEALTH.items()},
                                  "issue_tetikleyen": ["ana_akis"],
                                  "sure_dk": round(gecen_dk(), 1), "en_yavas_moduller_sn": en_yavaslar(),
                                  "aciklama": "Ana akış çöktü; aşağıdaki veriler BİR ÖNCEKİ başarılı çalışmaya aittir."}})
        if isinstance(e, SureAsimi):
            # 12 Eki: süre aşımında ağır pencere "kullanılmış" sayılır → her saat 35 dk'lık deneme zinciri olmaz
            try:
                if agir_slot():
                    onceki["agir_slot"] = agir_slot()
            except Exception as e2:
                onceki["agir_slot_hata"] = f"{type(e2).__name__}: {e2}"
        json.dump(onceki, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("ANA AKIŞ ÇÖKTÜ:", _gizle(e), flush=True)
        print("EN YAVAŞ MODÜLLER (sn):", en_yavaslar(), flush=True)
