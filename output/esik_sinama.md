# Eşik sınaması — 2026-12-06 01:07 UTC

Radarın iki TL stresi alarmı yıllar boyunca yeniden oynatıldı. **Sabit eşik** (bugün kullanılan) ile **olağan dışılık eşiği** (son bir/iki yılın olağan hareketine göre kendiliğinden ayarlanan) karşılaştırılıyor.
Bir alarm, stres döneminden en fazla 30 gün önce ya da dönem içinde çaldıysa **yakaladı** sayılır. Dönem dışındaki alarmlar **boşuna alarm**dır. Stres dönemleri elle seçildi: Ağustos 2018 kur krizi (2018-07); 2020 sonbaharı rezerv erimesi ve kur kayması (2020-07); Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü (2021-09); Haziran 2023 seçim sonrası kur ayarlaması (2023-05); Mart 2025 şoku (2025-03).

## Dolar/TL — 20 iş günü değişimi

Veri: 2005-01-31 → 2026-12-04 (5678 gözlem) · bugün: **+1.66%** (2026-12-04)

| Yöntem | Eşik (bugün) | Yakalanan dönem | İlk alarm, dönem başına göre (gün; eksi = önce) | Boşuna alarm (toplam / yılda) | Bugün alarm? |
|---|---|---|---|---|---|
| ≥ +4% | 4.0 | 5/5 | -18.2 | 49 / 2.24 | hayır |
| son 252 gözlemin olağanı + 2 × oynaklık | 1.98 | 5/5 | 21.4 | 31 / 1.42 | hayır |
| son 252 gözlemin olağanı + 2.5 × oynaklık | 2.1 | 4/5 | 21.2 | 20 / 0.92 | hayır |
| son 252 gözlemin olağanı + 3 × oynaklık | 2.22 | 4/5 | 23.2 | 14 / 0.64 | hayır |

Dönem ayrıntısı:

- **≥ +4%**: Ağustos 2018 kur krizi → yakaladı (2018-03-19, başlangıca göre -118 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → yakaladı (2020-08-07, başlangıca göre +23 gün); Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-09-24, başlangıca göre +1 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-31, başlangıca göre +2 gün); Mart 2025 şoku → yakaladı (2025-03-20, başlangıca göre +1 gün) · son boşuna alarmlar: 2022-02-28, 2022-05-11, 2022-07-25, 2023-09-22, 2024-01-15, 2024-03-08
- **son 252 gözlemin olağanı + 2 × oynaklık**: Ağustos 2018 kur krizi → yakaladı (2018-08-06, başlangıca göre +22 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → yakaladı (2020-08-11, başlangıca göre +27 gün); Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-11-18, başlangıca göre +56 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-30, başlangıca göre +1 gün); Mart 2025 şoku → yakaladı (2025-03-20, başlangıca göre +1 gün) · son boşuna alarmlar: 2022-01-21, 2023-09-22, 2026-05-07, 2026-07-14, 2026-07-31, 2026-09-25
- **son 252 gözlemin olağanı + 2.5 × oynaklık**: Ağustos 2018 kur krizi → yakaladı (2018-08-10, başlangıca göre +26 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → kaçırdı; Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-11-18, başlangıca göre +56 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-31, başlangıca göre +2 gün); Mart 2025 şoku → yakaladı (2025-03-20, başlangıca göre +1 gün) · son boşuna alarmlar: 2018-05-17, 2020-04-02, 2022-01-24, 2023-09-22, 2023-10-09, 2026-05-26
- **son 252 gözlemin olağanı + 3 × oynaklık**: Ağustos 2018 kur krizi → yakaladı (2018-08-13, başlangıca göre +29 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → kaçırdı; Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-11-23, başlangıca göre +61 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-31, başlangıca göre +2 gün); Mart 2025 şoku → yakaladı (2025-03-20, başlangıca göre +1 gün) · son boşuna alarmlar: 2015-02-10, 2016-12-02, 2018-05-23, 2022-01-24, 2023-09-22, 2026-05-26

## Brüt döviz rezervi — 4 haftalık değişim

Veri: 2006-02-03 → 2026-11-27 (1087 gözlem) · bugün: **-12.01%** (2026-11-27)

| Yöntem | Eşik (bugün) | Yakalanan dönem | İlk alarm, dönem başına göre (gün; eksi = önce) | Boşuna alarm (toplam / yılda) | Bugün alarm? |
|---|---|---|---|---|---|
| ≤ -5% | -5.0 | 5/5 | 39.2 | 28 / 1.35 | EVET |
| son 104 gözlemin olağanı − 2 × oynaklık | -11.33 | 4/5 | 43.2 | 20 / 0.96 | EVET |
| son 104 gözlemin olağanı − 2.5 × oynaklık | -14.71 | 3/5 | 32.7 | 10 / 0.48 | hayır |
| son 104 gözlemin olağanı − 3 × oynaklık | -18.1 | 1/5 | 92.0 | 5 / 0.24 | hayır |

Dönem ayrıntısı:

- **≤ -5%**: Ağustos 2018 kur krizi → yakaladı (2018-06-29, başlangıca göre -16 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → yakaladı (2020-11-13, başlangıca göre +121 gün); Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-12-24, başlangıca göre +92 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-12, başlangıca göre -17 gün); Mart 2025 şoku → yakaladı (2025-04-04, başlangıca göre +16 gün) · son boşuna alarmlar: 2023-03-03, 2023-04-21, 2026-03-13, 2026-06-05, 2026-09-18, 2026-11-20
- **son 104 gözlemin olağanı − 2 × oynaklık**: Ağustos 2018 kur krizi → yakaladı (2018-09-28, başlangıca göre +75 gün); 2020 sonbaharı rezerv erimesi ve kur kayması → kaçırdı; Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-12-24, başlangıca göre +92 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-12, başlangıca göre -17 gün); Mart 2025 şoku → yakaladı (2025-04-11, başlangıca göre +23 gün) · son boşuna alarmlar: 2017-02-24, 2017-12-22, 2020-03-27, 2026-03-13, 2026-06-12, 2026-11-20
- **son 104 gözlemin olağanı − 2.5 × oynaklık**: Ağustos 2018 kur krizi → kaçırdı; 2020 sonbaharı rezerv erimesi ve kur kayması → kaçırdı; Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-12-24, başlangıca göre +92 gün); Haziran 2023 seçim sonrası kur ayarlaması → yakaladı (2023-05-12, başlangıca göre -17 gün); Mart 2025 şoku → yakaladı (2025-04-11, başlangıca göre +23 gün) · son boşuna alarmlar: 2013-10-04, 2014-02-07, 2014-04-04, 2017-12-22, 2018-10-05, 2026-03-13
- **son 104 gözlemin olağanı − 3 × oynaklık**: Ağustos 2018 kur krizi → kaçırdı; 2020 sonbaharı rezerv erimesi ve kur kayması → kaçırdı; Eylül–Aralık 2021 faiz indirimi sonrası TL çöküşü → yakaladı (2021-12-24, başlangıca göre +92 gün); Haziran 2023 seçim sonrası kur ayarlaması → kaçırdı; Mart 2025 şoku → kaçırdı · son boşuna alarmlar: 2011-10-28, 2012-01-20, 2013-07-19, 2014-04-04, 2026-03-20
