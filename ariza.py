"""ARIZA KAYDI (22 Ara, kullanıcı kararı: "arızalar sessiz kalmasın, sen düzelt; sorman gereken olursa konuşup düzeltirsin").
Arıza, kaynağına göre gruplanır; üst üste iki çalışmada sürerse telefona gider (kayıt kullanıcıya atanır), düzelince kayıt kapanır.
  python ariza.py durum     → output/radar.json + output/ariza_durum.json → yeni durum (depoya yazılmadan önce çalışır)
  python ariza.py uzlastir  → durum + GitHub kayıtları (ariza_kayit.json) → açılacak/kapatılacak kayıtlar (ariza_is.json)
İkinci adım "olması gereken" ile "olan"ı karşılaştırır: gönderim düşerse sonraki çalışma tamamlar, aynı arıza iki kez açılmaz."""
import json, os, re, sys
from datetime import datetime, timedelta, timezone

DURUM, KAYIT, IS = "output/ariza_durum.json", "ariza_kayit.json", "ariza_is.json"
GRUPLAR = (("Radarın kendisi", ("ana_akis", "betik")), ("Merkez Bankası verileri", ("evds", "enflasyon", "politika", "aofm", "tcmb", "kaynak_evds", "kaynak_tcmb", "rezerv")),
           ("Telefon uyarıları", ("kapi_", "bildirim")), ("Ayar dosyası", ("ayarlar",)),
           ("Fon verileri", ("fon", "kaynak_fon", "kaynak_tefas", "rakip", "kunye", "ozel_tahvil")), ("Altın fiyatı", ("gram", "ons", "altin", "yahoo_ons", "fx_gram")),
           ("Döviz kuru", ("fx_", "kur_", "usd", "yahoo_usd", "doviz", "kaynak_kur")), ("Tahvil faizi", ("tahvil", "verim", "kaynak_tahvil")),
           ("Yabancı yatırımcı verisi", ("yabanci", "kaynak_yabanci")), ("Dünya piyasaları", ("yahoo", "kuresel", "nasdaq", "brent", "fred", "risk", "dunya")),
           ("Borsa verileri", ("genislik", "bist", "endeks", "borsa", "panik")))

def grup(k):
    return next((ad for ad, on in GRUPLAR if k.startswith(on)), "Diğer: " + k)

def hesapla(rapor, durum, simdi, betik="success"):
    """Yeni arıza durumu: {grup: {ilk, son, sayi, moduller: {ad: ileti}}}. Saf hesap."""
    eski = {k: v for k, v in durum.items() if isinstance(v, dict)} if isinstance(durum, dict) else {}
    s = (rapor or {}).get("saglik") if isinstance(rapor, dict) else None
    m = {}
    if betik != "success" or not isinstance(s, dict):
        m["betik"] = "radar betiği çalışmadı ya da rapor okunamadı"
        tum, hafif = {}, True
    else:
        tum, hatali = s.get("tum_moduller") or {}, s.get("hatali_moduller") or {}
        hafif = bool(rapor.get("cokme")) or not rapor.get("agir_calisma")
        for k in s.get("ariza_tetikleyen", s.get("issue_tetikleyen", [])):
            m[k] = str(hatali.get(k, tum.get(k, "?")))[:200]
    # Yalnız ağır (sabah/akşam) çalışmada okunan bir veri bozulduysa, yeniden denenmediği saatlerde "düzeldi" sayılmaz
    agir = set(m) if not hafif else set()
    for g in eski.values():
        for k, v in (g.get("moduller") or {}).items():
            if k not in m and hafif and k not in tum and k in (g.get("agir") or []) and str(v).startswith("HATA"):
                m[k] = v
                agir.add(k)
    yeni = {}
    for k, v in sorted(m.items()):
        g = yeni.setdefault(grup(k), {"ilk": simdi, "son": simdi, "sayi": 1, "moduller": {}})
        g["moduller"][k] = v
        if k in agir:
            g.setdefault("agir", []).append(k)
    for ad, g in yeni.items():
        o = eski.get(ad)
        if isinstance(o, dict) and o.get("ilk"):
            g["ilk"], g["sayi"] = o["ilk"], int(o.get("sayi") or 1) + 1
        if "betik" in g["moduller"]:                  # betik hiç çalışmadıysa durum saklanamayabilir: beklemeden, günde bir kayıt
            g["ilk"], g["sayi"] = simdi[:10], max(2, g["sayi"])
    return yeni

def uzlastir(durum, kayitlar):
    """Açılacak ve kapatılacak kayıtlar. kayitlar=None: liste okunamadı → hiçbir şey yapma (sonraki çalışma tamamlar)."""
    if kayitlar is None:
        return {"ac": [], "kapat": []}
    durum = {k: v for k, v in (durum or {}).items() if isinstance(v, dict) and v.get("ilk")}
    metin = "\n".join(str(x.get("body") or "") for x in kayitlar)
    im = lambda ad: f"ariza:{ad}@{durum[ad]['ilk']}"
    yeni = [ad for ad in sorted(durum) if int(durum[ad].get("sayi") or 0) >= 2 and im(ad) not in metin]
    ac = []
    if yeni:
        ayr = "\n".join(f"- `{k}`: {v}" for ad in yeni for k, v in durum[ad]["moduller"].items())
        ac.append({"baslik": "Radar arızası: " + ", ".join(yeni),
                   "govde": f"{', '.join(yeni)} en az iki çalışmadır alınamıyor (başlangıç: {min(durum[a]['ilk'] for a in yeni)}). "
                            "Bu sürede ona bağlı uyarılar eksik ya da eski veriyle çalışabilir.\n\n"
                            "Radar her saat yeniden dener; düzelince bu kayıt kendiliğinden kapanır. Birkaç saat içinde kapanmazsa Claude'a **gündem** yaz: "
                            "nedenini bulup düzeltir, yalnız bir karar gerekirse sana sorar.\n\n"
                            f"Teknik ayrıntı:\n{ayr}\n\n" + "\n".join(f"<!-- {im(a)} -->" for a in yeni)})
    aktif = [im(ad) for ad in durum]
    kapat = []
    for x in kayitlar:
        if str(x.get("state", "")).upper() == "OPEN":
            isaret = re.findall(r"<!-- (ariza:.+?) -->", str(x.get("body") or ""))
            if (isaret and not any(i in aktif for i in isaret)) or (not isaret and not durum):
                kapat.append(x["number"])
    return {"ac": ac, "kapat": kapat}

def _oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

if __name__ == "__main__":
    if sys.argv[1:] == ["durum"]:
        simdi = datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%d %H:%M")
        d = hesapla(_oku("output/radar.json"), _oku(DURUM), simdi, os.environ.get("BETIK_SONUC", "success"))
        os.makedirs("output", exist_ok=True)
        json.dump(d, open(DURUM, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("Arıza:", {k: v["sayi"] for k, v in d.items()} or "yok")
    else:
        k = _oku(KAYIT)
        i = uzlastir(_oku(DURUM), k if isinstance(k, list) else None)
        json.dump(i, open(IS, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"açılacak {len(i['ac'])}, kapatılacak {i['kapat']}")
