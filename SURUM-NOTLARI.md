**0.6.0**

- Beat'ler artık YouTube'un kendi oynatıcısıyla çalıyor. 403 hatası veren eski dinleme yöntemi kaldırıldı.
- Kanallarım bölümünde doğrudan Google hesabınla oturum açabilirsin. JSON dosyası gerekmiyor.
- 0.5.0'da kurulumdan sonra çıkan "güvenilmeyen bir bağlama noktası" (448) hatası düzeltildi.

Tek setup hem Windows uygulamasını hem FL Studio eklentisini (VST3) kurar.

**Kurulum**

1. FL Studio'yu kapat, `BeatIndirici-Setup` dosyasını indirip aç. İnternet gerekir, gerekli parçalar kurulumda iner.
2. Windows imzasız dosya uyarısı verirse "Ek bilgi" ve "Yine de çalıştır" seçeneklerini kullan.
3. FL Studio'da Options > Manage plugins > Find installed plugins ile tara ve "Beat Indirici"yi ekle.

**Neler var**

- YouTube'da beat arama, indirmeden dinleme ve ileri sarma
- Takip edilen kanalların yeni beat'leri
- WAV (44,1 kHz, 24 bit) ve MP3 (320 kbps) indirme, BPM ve ton tahmini
- WAV içine FL Studio'nun okuduğu tempo bilgisi (Options > General settings > Advanced > Read sample tempo information açık olmalı)
- FL Studio eklentisinden Playlist'e sürükleme
