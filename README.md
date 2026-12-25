# Postacı Güvercin

![Postacı Güvercin Kapak](assets/cover.png)

Her gün gelen onlarca kampanya, bülten ve bildirim arasında beklediğin kritik e-postaları (staj/iş cevabı, mülakat daveti, okul duyurusu vb.) kaçırmamak için hazırlanmış, yalnızca belirlediğin kurallara uyan mailleri yakalayan hafif Windows masaüstü uygulaması.

## Neden Yaptım?

Gmail bildirimlerini açınca günde 50 tane gereksiz bildirim geldiği için bir süre sonra insan hepsini kapatıyor; sonra da beklediği önemli bir mail saatlerce görülmeyebiliyor. **Postacı Güvercin**, tüm gelen kutusunu değil **yalnızca senin beyaz listendeki** gönderenleri ve anahtar kelimeleri dinler.

---

## Öne Çıkan Özellikler

- **Editoryal Parşömen & Gece Telgrafı Arayüzü:** Zarf ve posta damgası (postmark) kartları, dairesel geri sayım halkası ve kanat çırpan SVG güvercin ikonu.
- **Beyaz Liste & "Beklenen Mail" Nöbeti:** Gönderen/alan adı (`@subu.edu.tr`), konu kelimesi (`staj`, `mülakat`, `İME`), hariç tutma kelimeleri ve süre dolunca/mail gelince otomatik kapanan **tek seferlik nöbet** kuralları.
- **Canlı Kural Simülatörü:** Kuralı kaydetmeden önce örnek bir gönderen ve konu yazarak yakalayıp yakalamadığını anında test et.
- **Sistem Tepsisi (System Tray) & Çift Kanal Bildirim:** Pencereyi kapatsan bile sağ altta sessizce nöbette kalır. Kritik mail gelince Windows bildirimi + zil sesi çalar; istersen **ntfy** üzerinden telefonuna da anlık push atar.
- **Yerel Gizlilik:** Google Uygulama Şifren hiçbir dış sunucuya gönderilmez; Windows **DPAPI (`CryptProtectData`)** ile yalnızca senin oturumuna özel şifrelenerek yerel SQLite veritabanında tutulur.

---

## İndir & Kurulum

### 1. Hazır `.exe` (Kurulumsuz)
`PostaciGuvercin.exe` dosyasını [Releases](../../releases) veya [ardakaya.tr](https://ardakaya.tr/#proje/postaci-guvercin) üzerinden indirip doğrudan çalıştırabilirsin.

*(Not: Bağımsız ve imzasız derleme olduğu için ilk açılışta Windows SmartScreen uyarısı çıkarsa `Ek bilgi → Yine de çalıştır` adımıyla açabilirsin.)*

### 2. Gmail Nasıl Bağlanır?
Google güvenlik gereği normal şifre yerine **16 haneli Uygulama Şifresi** ister:
1. Google hesabında **2 Adımlı Doğrulama** açık olsun.
2. [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) adresinden `Postacı Güvercin` adıyla 16 haneli bir uygulama şifresi üret.
3. Uygulamada **Gmail & Telefon** sekmesine girip mailini ve 16 haneli şifreyi yapıştır → **Gmail Test Et** → **Ayarları Kaydet**.

### 3. Kaynak Koddan Çalıştırma
```bash
git clone https://github.com/arda0009/postaci-guvercin.git
cd postaci-guvercin
python app.py
```

---

## Testler

```bash
python tests/test_core.py -v
```

---

Geliştiren: **Arda Kaya** — [ardakaya.tr](https://ardakaya.tr)
