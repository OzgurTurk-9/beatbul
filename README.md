# Beat İndirici

YouTube'da beat arayan, indirmeden dinleten ve FL Studio'ya hazır WAV/MP3 olarak indiren kişisel Windows uygulaması ve onu FL Studio içinde açan VST3 eklentisi.

- `Baslat.bat`: uygulamayı kurar ve açar (Python ve diğer parçaları kendisi indirir).
- `sunucu.py`: eklentinin kullandığı penceresiz sürüm.
- `vst/`: JUCE ile yazılmış eklenti. `.github/workflows/windows.yml` derler ve test eder.
- `kurulum/`: uygulamayı ve eklentiyi kuran setup.exe (Inno Setup).
- Yeni sürüm: `SURUM` ve `SURUM-NOTLARI.md` dosyalarını değiştirip önce `hizli-derleme` dalına gönder. Testler geçince aynı commit'i `main` dalına gönder: yeniden derlenmez, denenmiş setup yayınlanır. JUCE'nin derlenmiş hâli dal başına saklanır, bu yüzden hep aynı deneme dalını kullan.
- `tests/`: `pytest tests`
