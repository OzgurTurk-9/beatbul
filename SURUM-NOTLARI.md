**0.9.2**

- FL Studio eklentisi: "Projede çal" kaldırıldı.
- FL Studio eklentisi: ton değiştirip sürüklemek için İndirilenler'de "Tonu değiştir" düğmesi var.

**0.9.1**

- Uygulama güncelleme kontrolünü beklemeden açılır. Güncelleme arka planda iner ve bir sonraki açılışta geçerli olur.
- Aynı beat bir kez iner: döngü, WAV ve MP3 aynı sesi kullanır.
- Son 10 dakikadaki aramalar yeniden sorulmadan gelir.
- FL Studio eklentisi: eklentide inen beat, "Projede çal"a basmadan önce projenin temposuna hazırlanır.

**0.9.0**

- FL Studio eklentisi: İndirilenler'deki "Projede çal" ile beat, projenin temposunda ve mikserden geçerek FL Studio'yla birlikte çalar.
- FL Studio eklentisi: çalan beat'in tonunu yarım ton yarım ton değiştir, o hâliyle Playlist'e sürükle.
- Bölüm döngüsü artık boşluksuz: ses indirilip oradan çalınır. Döngü tam 4, 8 veya 16 ölçüdür.

**0.8.0**

- Aramada sıralama (önerilen, en yeni, en çok izlenen) ve yüklenme tarihi seçimi.
- Kanallarım'da en yeni ve en çok izlenen sıralaması.

**0.7.0**

- Beat çalarken bölümleri (giriş, nakarat, çıkış...) otomatik bulunur. Çubuktaki bir bölüme basınca o kısım döner, yeniden basınca döngü kapanır.
- FL Studio eklentisinin penceresi kapanıp açılınca sayfa yenilenmez, kaldığın yerde durur.
- İndirilenler, önceki açılışlarda indirdiklerini ve klasörde duran beat'leri de gösterir.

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
