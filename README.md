# Beat İndirici

YouTube'da beat arayan, indirmeden dinleten ve FL Studio'ya hazır WAV/MP3 olarak indiren kişisel Windows uygulaması ve onu FL Studio içinde açan VST3 eklentisi.

- `Baslat.bat`: uygulamayı kurar ve açar (Python ve diğer parçaları kendisi indirir).
- `sunucu.py`: eklentinin kullandığı penceresiz sürüm.
- `vst/`: JUCE ile yazılmış eklenti. `.github/workflows/windows.yml` derler ve test eder.
- `kurulum/`: uygulamayı ve eklentiyi kuran setup.exe (Inno Setup).
- Yeni sürüm: `SURUM` ve `SURUM-NOTLARI.md` dosyalarını değiştirip `main` dalına gönder; testler geçince release kendiliğinden yayınlanır.
- `tests/`: `pytest tests`
