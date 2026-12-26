import pytest
from beats import is_beat


@pytest.mark.parametrize("title", [
    '[FREE] Dark Type Trap Beat "VICTORY" (136 BPM D#m)', "[FREE FOR PROFIT] HARD BOUNCY TRAP TYPE BEAT \"HOW TO COOK\"", "Hidra - Jurnal (Enstrumantal)",
    "Sagopa Kajmer - Serbest (Beat)", "Arabesk rap beatz (84)", "Raw Boom Bap | Dusty 90s Beats", "ARABESK DUYGUSAL RAP BEAT \"GÜZELİM\" | AvDan Music",
    "[SATILIK] ERA7CAPONE TYPE DRILL BEAT ''EKSTRA''", "Chill Lofi Beats Mix [Study & Relax Music]", "Money Making Mitch Type Beat"])
def test_beats(title):
    assert is_beat(title)


@pytest.mark.parametrize("title", [
    "How To Make A Drake RnB Type Beat On FL Studio!", "MOTIVE Tarzı Beat Nasıl Yapılır? | FL Studio Türkçe", "Making a beat for FUTURE | Producer Vlog 145",
    "Motive Tarzı Beat Yapıyorum", "(FREE) Soul Sample Pack \"CB4 Kit\" - Loop Kit", "Murda - HOT (prod. Spanker)", "Can You Beat Castle Of Illusion On Hard Mode?",
    "Speedrunning Until I Beat Krillion", "Rapper reacts to The Beatles", "nate band, Inéz - Heartbeat", "WING - Aventador (Official Video) (BEATBOX)",
    "Chelsea beat Arsenal 2-1", "Quit BeatStars: Build Your Own Beat Website With AI Free", "SPOTEMGOTTEM - Power Freestyle (Official Video)", "Daily vlog"])
def test_not_beats(title):
    assert not is_beat(title, "140 BPM")


def test_description():
    assert is_beat("POLICY | BOOM BAP 90s", "Buy this beat: ... #typebeat")
    assert not is_beat("Murda - HOT (prod. X)", "#typebeat") and not is_beat("POLICY", "")
