"""Tells from a video's title, and its description if known, whether it is a beat, and not a video about beats or a finished song."""
from __future__ import annotations

import re


def _words(*patterns: str) -> re.Pattern:
    return re.compile(rf"(?<!\w)(?:{'|'.join(patterns)})(?!\w)", re.I)


_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|''.*?''|(?<!\w)'[^']*'(?!\w)|(?<!\w)‘[^’]*’(?!\w)")
_TYPE_BEAT = _words(r"type ?beat[sz]?")
_FREE = re.compile(r"[\[(*]\s*f\s?r\s?e\s?e\s*(?:[\])*]|\+|/|-|\||for\b|(?:non|un)|dl\b|use\b|beat)|\bfree (?:for )?(?:non[- ]?)?profit\b|\bfree (?:(?!if |you |to )\w+ ){0,3}beat\b", re.I)
_BPM = re.compile(r"(?<!\d)\d{2,3}(?:[.,]\d+)?\s?bpm\b|\bbpm\s?:?\s?\d{2,3}(?!\d)", re.I)
_INSTRUMENTAL = _words(r"instrumentals?", r"enstr[uü]man?tal\w*", r"enstr[uü]mental\w*",
                       r"(?:rap|trap|drill|arabesk|hip ?hop|slow|duygusal|freestyle|beat)\W+(?:\w+\W+){0,2}altyap[ıi]\w*")
# "Beat" as the thing in the video, not in the middle of a sentence ("on my beat", "beat the game").
_BEAT = re.compile("".join(rf"(?<!\b{word} )" for word in "the a my your this that his her our one to i we can first swizz murda".split())
                   + r"(?<!\w)beat[sz]?(?!\w)(?! (?:out|the|you|me|him|her|it|them|my|your|this|a|an|up|down|by|switch|block|business|website|store|saber|battle|drop)\b)", re.I)

# "Beat" alone is also a verb ("Chelsea beat Arsenal"), so it has to end a part of the title or stand with music.
_BEAT_ENDS = re.compile(r"(?<!\w)beat[sz]?\s*(?:[\])|/\-–—:•~\[(#]|$)", re.I)
_MUSIC = _words(r"rap", r"trap", r"drill", r"hip ?-?hop", r"boom ?-?bap", r"r ?& ?b", r"rnb", r"lo-?fi", r"arabesk\w*", r"afro\w*", r"reggaeton", r"dancehall", r"dembow",
                r"house", r"jersey", r"club", r"phonk", r"soul\w*", r"jazz\w*", r"old ?school", r"[89]0'?s", r"melodic", r"melodik", r"chill\w*", r"piano", r"guitar", r"gitar",
                r"sad", r"dark", r"hard", r"emotional", r"duygusal", r"h[üu]z[üu]nl[üu]", r"freestyle", r"rage", r"plugg\w*", r"detroit", r"oriental", r"turkish", r"t[üu]rk[çc]e",
                r"underground", r"gangsta", r"cypher", r"diss", r"study", r"relax\w*", r"smooth", r"sample[ds]?", r"prod", r"bass", r"garage", r"grime", r"cloud", r"hood\w*")

# Never a beat, whatever else the title says.
_ABOUT = _words(
    r"how (?:to|i|we|he|she|they|you|do|does|pro|a)", r"tutorials?", r"step by step", r"from scratch", r"lessons?", r"(?:full|free|master|crash) ?(?:course|class)",
    r"react(?:s|ed|ing|ion|ions)?", r"vlogs?", r"podcasts?", r"interviews?", r"behind the scenes", r"beat ?mak(?:er|ers|ing)",
    r"beat ?box\w*", r"beat ?saber", r"karaoke(?!.*\bbeat)", r"workout", r"running", r"cardio", r"treadmill", r"aerobic\w*", r"headphones?", r"loop ?station", r"(?:loop|drum|sample|midi|melody|preset|one ?shot|stem|sound|vocal) ?(?:pack|bank)s?", r"kits?", r"free melodies",
   
    r"nas[ıi]l", r"yap[ıi](?:m[ıi]|l[ıi]r|ld[ıi]|yorum|yoruz)", r"yapt[ıi](?:m|k)", r"dersi?(?:leri)?", r"e[ğg]itimi?", r"[öo][ğg]retici", r"reaksiyon\w*",
    r"r[öo]portaj\w*", r"s[öo]yle[şs]i", r"beat sat[ıi][şs]\w*", r"telif")
# Not a beat, unless the title offers one ("[FREE]").
_MAKING = _words(
    r"fl studio", r"ableton", r"mak(?:e|es|ing) (?:songs?|boom ?bap|a|an|the|my|your|this|these|some|more|better|\d+|beat[sz]?)", r"mak(?:e|es|ing)\b.{0,40}\bbeats",
    r"made (?:a|an|the|my|this|these|\d[\d.]*|beat[sz]?)", r"made\b.{0,40}\bbeats", r"ever made", r"cook(?:ing)? ?ups?", r"cooking", r"sell(?:ing)? beats",
    r"producers? (?:makes?|shows?|reacts?|explains?)", r"in the studio", r"studio sessions?", r"pov", r"reviews?", r"tips?", r"hacks?", r"tricks?", r"explained",
    r"mistakes?", r"flipping", r"secrets?", r"breakdown", r"overview", r"walkthrough", r"unboxing", r"why", r"analiz\w*", r"prod[üu]kt[öo]r\w*", r"rehberi?", r"ep(?:isode)?\.? ?\d+")
# A finished song or a talk, unless the title says "type beat", "instrumental", [FREE] or a BPM.
_SONG = _words(
    r"official (?:music |lyrics? )?(?:video|audio|visuali[sz]er|clip)", r"(?:lyrics?|music) video", r"lyrics", r"resmi (?:video|klip)\w*", r"video ?klip",
    r"i|i'm|i’m|i'll|you|we|he|she|they|my|your|our|me|producers?|beatmakers?|freestyle series|cover|live|canl[ıi]")

_CREDIT = _words(r"prod(?:uced)?\.?(?: ?by)?", r"feat", r"ft")
# What producers write under a beat whose title is only its name.
_OFFERED = re.compile(r"#\w*type_?beats?\b|#(?:free|rap|trap|drill)beats?\b|#\w*instrumentals?\b|\btype beats?\b|\b(?:buy|purchase|lease|download) (?:this |the )?(?:beat|instrumental|leases?|licen[sc]e)\b"
                      r"|\bfree (?:for )?non[- ]?profit\b|\bbeat(?:stars|i sat[ıi]n al)", re.I)

# Words that hardly occur in titles without a relation to music.
_ABOUT_MUSIC = _words(
    r"rap(?:per|pers|ping)?", r"trap", r"drill", r"hip ?-?hop", r"boom ?-?bap", r"r ?& ?b", r"rnb", r"lo-?fi", r"arabesk\w*", r"afrobeats?", r"reggaeton", r"dancehall", r"phonk", r"techno",
    r"jazz\w*", r"beat ?mak\w*", r"beat ?box\w*", r"beatz", r"type ?beats?", r"instrumentals?", r"enstr[uü]man?tal\w*", r"remix(?:es)?", r"mashup", r"mixtape", r"freestyles?", r"cypher",
    r"prod(?:uced)?\.? ?by", r"prod\.?", r"feat\.?", r"ft\.?", r"official (?:music |lyrics? )?(?:video|audio|visuali[sz]er)", r"lyrics?", r"music(?:al)?", r"m[üu]zik\w*", r"songs?", r"[şs]ark[ıi]\w*",
    r"albums?", r"alb[üu]m\w*", r"acoustic", r"akustik", r"karaoke", r"piano", r"piyano", r"guitar", r"gitar", r"vocals?", r"vokal\w*", r"melod(?:y|ies|i)", r"samples?", r"sampling", r"808s?",
    r"fl studio", r"ableton", r"logic pro", r"mpc", r"vst\w*", r"synths?", r"(?:loop|drum|sample|midi) ?(?:kit|pack)s?", r"mixing", r"mastering", r"dj", r"concert", r"konser\w*", r"bpm", r"mak(?:e|es|ing)\b.{0,40}\bbeats?", r"producers?",
    r"beatmakers?", r"beat yap\w*", r"edm", r"reggae", r"rock (?:songs?|music)")
MUSIC_SHARE = 0.13  # of a channel's titles


def is_music_channel(name: str, titles: list[str]) -> bool:
    """Whether a channel has to do with music, by its newest titles. One beat is enough."""
    if any(map(is_beat, titles)):
        return True
    about = sum(bool(_ABOUT_MUSIC.search(t)) for t in titles)
    return about >= max(1, MUSIC_SHARE * len(titles)) or bool(titles) and bool(_words(r"\w*beat[sz]", r"\w*music", r"m[üu]zik", r"records", r"vevo", r"\w*prod(?:ucer)?", r"prod\w*").search(name))


RULES = 1  # raise this when the rules change, so that stored answers are made again


def is_beat(title: str, description: str = "") -> bool:
    plain = " ".join(_QUOTED.sub(" ", title).split())  # the name of a beat can be any word
    if _ABOUT.search(plain):
        return False
    free = _FREE.search(plain)
    if not free and _MAKING.search(plain):
        return False
    if free or _TYPE_BEAT.search(plain) or _INSTRUMENTAL.search(plain) or _BPM.search(title):
        return True
    if _SONG.search(plain):
        return False
    if _BEAT.search(plain) and (_BEAT_ENDS.search(plain) or _MUSIC.search(plain)):
        return True
    return bool(_OFFERED.search(description)) and not _CREDIT.search(plain)
