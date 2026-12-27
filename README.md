# Disk Analiz ve Temizlik Scriptleri

Bu klasörde bilgisayarınızdaki büyük dosyaları, videoları, tekrar eden (duplicate) kopyaları ve önbellekleri bulup temizlemek için kullanılan 4 adet Python scripti yer almaktadır.

## Scriptler ve Kullanımları

### 1. Genel Disk, Video ve Kopya Dosya Taraması
Ana dizindeki büyük klasörleri, `node_modules` boyutlarını, **5 MB üzeri tüm videoları**, **50 MB üzeri büyük dosyaları** ve **birebir aynı (MD5 eşleşmeli) tekrar eden dosyaları** listeler:
```bash
python3 "1_disk_ve_video_tarama.py"
```
Sonucu bir metin dosyasına kaydetmek için:
```bash
python3 "1_disk_ve_video_tarama.py" > tarama_raporu.txt
```

### 2. Detaylı Kopya ve Önbellek (Cache / Worktree) Analizi
`Library/Caches`, `Application Support`, `CapCut` ve `.claude/worktrees` boyutlarını inceler; geçici klasörleri hariç tutarak doğrudan kullanıcı klasörlerinizdeki (`Documents`, `Downloads`, `Desktop`, `Movies`) kopya videoları ve dosyaları bulur:
```bash
python3 "2_detayli_kopya_ve_cache_analizi.py"
```

### 3. Güvenli Önbellek (Cache) Temizleyici
Kişisel dosyalarınıza ve proje kodlarınıza dokunmadan tarayıcı/uygulama önbelleklerini (`Library/Caches`), `Xcode DerivedData`, `npm`, `pnpm`, `Gradle`, `CapCut Cache` ve `.claude/worktrees/*/node_modules` klasörlerini temizler.

* **Silmeden önce ne kadar yer açılacağını görmek için (`--dry-run`):**
  ```bash
  python3 "3_guvenli_onbellek_temizleyici.py" --dry-run
  ```
* **Temizliği başlatmak için:**
  ```bash
  python3 "3_guvenli_onbellek_temizleyici.py"
  ```

### 4. Downloads Medya Toplayıcı (Google Drive İçin)
Yalnızca `~/Downloads` içindeki görselleri, videoları ve saf medya albümlerini (`~/.disk_temizleyici.json` içinde adını verdiğiniz klasörler) Google Drive'a yükleyebilmeniz için `~/Downloads/Drive_Yuklenecek_Medya/` (`Gorseller/` ve `Videolar/`) altında toplar. Çok dosyalı proje klasörlerine ve `.app` paketlerine dokunmaz.

* **Önizleme yapmak için (`--dry-run`):**
  ```bash
  python3 "4_downloads_medya_toplayici.py" --dry-run
  ```
* **Taşımayı başlatmak için:**
  ```bash
  python3 "4_downloads_medya_toplayici.py"
  ```

### 5. Masaüstü Uygulaması (`Disk Temizleyici.app`)
Yukarıdaki tüm analiz ve temizlik işlemlerini görsel arayüz üzerinden seçerek yapabilmeniz için Masaüstünde `Disk Temizleyici.app` uygulaması oluşturulabilir. Kaynak kodları `desktop_app/` klasöründedir (`main.swift`, `server.py`, `index.html`, `build_app.sh`).

**RAM** sekmesi belleği en çok harcayan uygulamaları gösterir. Bir uygulamanın bütün süreçleri tek satırda toplanır; değerler Etkinlik Monitörü ile aynı ölçüdür (`top`).

Derlemek için (Xcode Command Line Tools gerekir). Uygulama masaüstüne, klasör verirseniz oraya yazılır; aynı yerdeki eski `Disk Temizleyici.app` silinip yenisi konur:
```bash
bash "desktop_app/build_app.sh"
bash "desktop_app/build_app.sh" /Applications
```

## Kişisel ayarlar (isteğe bağlı)
`~/.disk_temizleyici.json`:
```json
{
  "album_hepsi": ["tatil"],
  "album_gorsel": ["fotograflar"],
  "album_video": ["klipler"],
  "tek_videolar": [["proje", "son.mp4"]],
  "kopya_puani": {"/Documents/eski/": -300},
  "onbellek_kok": "Documents/animasyon"
}
```
`kopya_puani`: yolunda bu parça geçen kopyanın korunma puanı; eksi değer, o kopyanın silinmesini önerir.
