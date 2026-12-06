# vendor/ — depoda tutulan paket kopyaları

**borsapy-0.11.0-py3-none-any.whl** (6 Ara 2026, veri kaynakları kademe 1-d)

Radarın kullandığı borsapy sürümünün değiştirilmemiş kopyası (PyPI'dan indirildi).
2 Ara'da borsapy'nin bağımlı olduğu bir paket PyPI'dan kaldırılınca radar kurulamamıştı;
bu kopya sayesinde PyPI'da ne olursa olsun aynı sürüm kurulur.

- İş akışları önce dosyanın özetini (SHA-256) kontrol eder:
  `e54ee46c115dd2dd865e60e854e8d0e2920db00d0c39255b714d16a512876f44`
- Özet tutmazsa ya da dosya yoksa PyPI'dan `borsapy==0.11.0` kurulur (eski yol).
- Sürüm yükseltmek: yeni sürüm testlerden geçirilir, dosya ve özet birlikte değiştirilir.
