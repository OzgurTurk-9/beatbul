import pytest
from beats import is_beat, is_music_channel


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
    "Chelsea beat Arsenal 2-1", "Quit BeatStars: Build Your Own Beat Website With AI Free", "SPOTEMGOTTEM - Power Freestyle (Official Video)", "Daily vlog",
    "Khontkar - GÜCÜNE GİTTİ (Prod. by Byte Beatz) #PLA4", "Barb - 999BPM | Leapraze Performance", 'GTA5 "wasted" GREEN SCREEN EFFECT + SOUND [free]',
    '[FREE] Analog Lab V Bank "Soundlab SE" (Travis Scott, Dark)', "SLOW DRILL VS FAST DRILL: which type beats are better?", "I HOSTED A SONG WARS WITH TYPE BEATS ...",
    "These New Underground Beats Are About To Take Over!?", "3/4 Time Signature for Trap Beats?", "[Breaking] New Drill Beat Plugin", "Monte Booker Plays Beats from His Vault"])
def test_not_beats(title):
    assert not is_beat(title, "140 BPM")


def test_description():
    assert is_beat("POLICY | BOOM BAP 90s", "Buy this beat: ... #typebeat")
    assert not is_beat("TroyBoi - KINJABANG", "download this beat")
    assert not is_beat("Murda - HOT (prod. X)", "#typebeat") and not is_beat("POLICY", "")


def test_music_channels():
    assert is_music_channel("X", ["Vlog"] * 14 + ["Dark Type Beat"]) and is_music_channel("X", ["Murda - HOT (prod. Spanker)"])
    assert is_music_channel("AvDan Music", ["Gece"]) and is_music_channel("X", ["FL Studio Tutorial", "Mixing vocals"] + ["Vlog"] * 13)
    assert not is_music_channel("A Spor", ["Maç özeti"] * 14 + ["Yeni şarkı"]) and not is_music_channel("AvDan Music", [])
