"""NÖBETÇİ (22 Ara): radarın kendisi durursa uyarılar da susar — bunu ayrı bir iş akışı denetler (.github/workflows/nobetci.yml).
Karar: TAMAM | TETIKLE (radarı yedek olarak başlat) | UYAR (telefona haber ver + yeniden başlatmayı dene)."""
import json, sys
from datetime import datetime, timedelta, timezone

ILK = (8, 17)               # radarın günlük ilk çalışması (TR)
TETIK_SAAT, UYAR_SAAT = 2.5, 5.0

def karar(rapor, simdi):
    """simdi: TR saati (dilimsiz). Yalnız hafta içi 09–19 arası karar verir (GitHub zamanlayıcısı saatlerce gecikebilir)."""
    if simdi.weekday() >= 5 or not 9 <= simdi.hour < 19:
        return "TAMAM", "mesai dışı"
    r = rapor if isinstance(rapor, dict) else {}
    try:
        son = datetime.strptime(str(r.get("son_basarili") or r.get("uretim_zamani_tr"))[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        son = None
    bas = simdi.replace(hour=ILK[0], minute=ILK[1], second=0, microsecond=0)
    gecen = (simdi - (max(son, bas) if son else bas)).total_seconds() / 3600
    ne = f"son başarılı çalışma: {son:%Y-%m-%d %H:%M}" if son else "başarılı çalışma kaydı yok"
    if r.get("cokme"):
        ne += f"; son deneme çöktü ({' '.join(str(r['cokme']).split())[:100]})"
    if gecen >= UYAR_SAAT:
        return "UYAR", f"Radar {gecen:.0f} saattir çalışmıyor, uyarılar gelmez. {ne}"
    if gecen >= TETIK_SAAT:
        return "TETIKLE", ne
    if son and "bildirim" in r and r["bildirim"] is None and not r.get("cokme"):
        return "UYAR", f"Radar çalışıyor ama telefon uyarısı bölümü hata veriyor. {ne}"
    return "TAMAM", ne

if __name__ == "__main__":
    try:
        rapor = json.load(open("output/radar.json", encoding="utf-8"))
    except Exception:
        rapor = None
    k, ne = karar(rapor, datetime.now(timezone(timedelta(hours=3))).replace(tzinfo=None))
    print(f"karar={k}\nneden={ne}")
