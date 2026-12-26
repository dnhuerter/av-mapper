"""Readable mail text per recording, in English or German (AVMAPPER_MAIL_LANG=en|de)."""
from __future__ import annotations

import html
import re
from datetime import date, datetime

import config
from detection import _track_base, advice, light, track_key

LANG = config.get("AVMAPPER_MAIL_LANG", default="en")

TEXT = {
    "en": {
        "kind": {"studio": "a studio recording", "field_recorder": "a field recording", "voice_memo": "a voice memo",
                 "messenger": "a messenger voice message", "remote": "a remote recording",
                 "camera": "camera audio", "unknown": "a recording of unknown origin"},
        "app": {"whatsapp": "a WhatsApp voice message", "telegram": "a Telegram voice message",
                "signal": "a Signal voice message", "imessage": "an iMessage audio message",
                "iphone_memo": "an iPhone voice memo", "android_recorder": "an Android recording",
                "riverside": "a Riverside remote recording", "zencastr": "a Zencastr remote recording",
                "squadcast": "a SquadCast remote recording", "cleanfeed": "a Cleanfeed remote recording",
                "zoom": "a Zoom call recording", "teams": "a Teams call recording"},
        "place": {"small_room": "a small room or studio", "hall": "a hall or large room", "public_space": "a public indoor space",
                  "outdoors_urban": "outdoors in the city", "outdoors_nature": "outdoors in nature"},
        "reverb": {"dry": "fairly dry", "reverberant": "reverberant", "very_reverberant": "very reverberant"},
        "score": {5: "very good", 4: "good", 3: "usable"}, "score_low": "poor",
        "date": lambda w: f" from {w[:10]}",
        "probably": "Probably {kind}{dev}{date}.",
        "ambience": "Probably ambience without speech{dev}{date}", "audible": ", audible: {sounds}.",
        "session": "Part of {kind}, together with {others}", "session_ambience": "; ambience track: {files}.",
        "interview": "a multitrack interview", "multitrack": "a multitrack session",
        "synced": "Lined up across devices: {items}.", "by_clock": " (by the clocks only)", "drift": ", drift {d} ms/h",
        "quality": "Quality {word}", "sounds_like": "Sounds", "like": " like {place}",
        "cut_off": "May end mid-sentence.", "complete": "The last sentence sounds complete.",
        "script": "Matches the script “{name}”", "literal": " and follows it almost word for word",
        "partly": " and follows it to {pct}", "name_only": " (matched by file name only).",
        "no_script": "No script assigned", "no_match": "no script name matches",
        "story_people": "Here {n} people talk", "story_one": "One person talks",
        "story_voices": " (by pitch {items})", "story_reg": {"high": ("one woman", "{k} women"), "low": ("one man", "{k} men")},
        "story_and": " and ", "story_first": ", first {a}", "story_then": ", then {b}", "story_alone": ", {a}",
        "where": {"small_room": "indoors in a small room", "hall": "in a hall", "public_space": "in a public indoor space",
                  "outdoors_urban": "outside in the street", "outdoors_nature": "outdoors in nature"},
        "tie": "tie between {names}", "new": "New recording “{file}”", "tip": "Heads-up: ",
        "folder": "I created the folder for you: {path}", "folder_added": "Added to the existing episode folder: {path}", "folder_error": "Folder missing: {error}",
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "update": "Update on the recording from {day}: new files have landed.",
        "update_nodate": "New files have landed.",
        "interview_files": "The {device} files belong to an interview: {n} voice tracks are there ({tracks})",
        "planned_interview": "The {device} files belong to the planned interview{place}: {tracks} {are} there",
        "dn": {"content": {"speech": "voice track", "ambience": "ambience"}, "other": "recording",
               "source": {"studio": "studio", "field_recorder": "field recorder", "voice_memo": "voice memo",
                          "messenger": "messenger", "remote": "remote", "camera": "camera"}, "mic": "mic {n}",
               "addition": {"retake": "retake", "part": "part"}},
        "track_of": "{name}'s track ({track})", "are": ["is", "are"], "at": " at {place}",
        "ambience_ok": ", and the ambience runs alongside and is complete ({file}).",
        "ambience_short": ", but the ambience is shorter than the interview ({file}).",
        "no_ambience": ", no ambience track.",
        "track_quality": "Sound: {items}.", "take": "Take {take}, {over} {why}.",
        "light": {"green": "🟢", "yellow": "🟡", "red": "🔴"},
        "light_why": {"very_reverberant": "is very reverberant", "reverberant": "is reverberant", "snr": "is noisy",
                      "noise_floor": "is noisy", "bleed": "picks up the other mics", "dnsmos": "sounds dull",
                      "level_spread": "jumps in level"}, "device_files": "the", "lead": "In front: {items}.",
        "voices": "Voices: {items}.", "voice_n": "voice {n}",
        "unread": ("I could not read one recording and will try again on the next run.",
                   "I could not read {n} recordings and will try again on the next run."),
        "no_text": ("One recording could not be transcribed, so it has no text.",
                    "{n} recordings could not be transcribed, so they have no text."),
        "folder_done": "[takemap · {name}] Your project is transcribed",
        "folder_open": "[takemap · {name}] Not finished yet",
        "folder_empty": "[takemap · {name}] No recordings found",
        "folder_count": "{done} of {total} recordings are transcribed.",
        "folder_again": "{n} are still open. Start the folder again and I go on from there.",
        "folder_unsorted": "All {total} recordings are transcribed, but sorting them stopped with an error. That is why the app "
                           "does not show the transcripts yet. They are saved, nothing has to be transcribed again.",
        "folder_access": "Either the folder is empty or macOS does not let Python read it.",
        "stopped_subject": "[takemap] Run stopped",
        "stopped": "takemap stopped its run because of this problem:\n\n{reason}\n\n"
                   "Your recordings are untouched. The next run tries again. Details are in launchd.err.log.\n",
        "missed_subject": "[takemap] Planned recording missing",
        "missed": "Heads-up: no recording has arrived for {what} on {day}{time}. Was it moved, or is the upload still pending?",
        "missed_kind": {"interview": "the planned interview", "host": "the planned host recording"},
        "missed_any": "the planned recording", "missed_time": " at {time}",
        "drives_subject": "[takemap] External drive not connected",
        "drive_away": "Heads-up: the drive “{name}” has not been connected since {day}. It holds {n} recording(s) from the "
                      "archive; they stay in the index and searchable, plug the drive in to open them.",
        "head_archive": "The archive holds {n} sessions.", "head_archive_one": "The archive holds one session.", "head_who": "{a} recorded {what}{with_}{day}.",
        "head_none": "{what} arrived{day}.", "head_with": " with {b}", "head_day": " on {day}", "head_and": " and ",
        "head_more": "And {n} more sessions.",
        "head_kind": {"interview": "a new interview", "studio_interview": "a new studio interview", "studio": "a new studio recording",
                      "field": "a new field recording", "memo": "a new voice memo", "ambience": "a new ambience recording",
                      "whatsapp": "a new WhatsApp message", "other": "a new recording"},
        "kicker": "takemap · archive update · {when}", "figures": ("sessions", "hours of material", "tracks"),
        "open_timeline": "Open the whole archive as a timeline",
        "status": "Archive: {sessions} sessions, {hours:.1f} h, {tracks} tracks.",
        "status_project": " Project: {scripts} scripts", "status_next": ", next planned recording {day}",
        "subject_one": "[takemap] New recording: {file}", "subject_many": "[takemap] {n} new recordings",
        "tips": {
            "noise_floor": "noise floor {value} dBFS (target ≤ {limit:.0f}): check gain staging, denoise with DeepFilterNet if needed",
            "snr": "little distance between voice and noise: move the mic closer, DeepFilterNet if needed",
            "reverb": "the room is clearly audible: get closer to the mic or treat the room, de-reverb in the edit if needed",
            "disturbance": "outside noise ({sounds}): listen to that passage before editing",
            "level_spread": "voice level varies a lot: keep a constant distance to the mic, clip gain or leveler in the edit",
            "missing_tracks": "the interview was planned with {planned} tracks, only {found} arrived",
            "mobile_long": "phone/messenger audio, {minutes} min long: fine for short inserts, not for long stretches on air",
            "second_script": "a second script is read in this recording: {script}",
            "unclosed": "the file was never closed properly and holds {seconds} s. Check that nothing is missing",
            "remote": "remote interview: check the guest's mic",
            "bleed": "{source} bleeds into {tracks} (only {db} dB apart): check gating or phase in the edit",
            "remote_local": "local recording of the same length found ({files}), use it as double-ender if it sounds better",
            "remote_no_local": "no local recording of the guest found, ask for a double-ender if possible",
            "double_ender": "the local recording {file} lines up with it: place it {offset_s} s in, clocks drift {drift_ms_per_h} ms per hour",
            "voice_bleed": "{source}'s voice is clearly on {tracks} too ({seconds} s): check gating in the edit",
            "second_voice": "a second voice on {source} ({seconds} s): two people on one mic?",
            "parts": "the recorder was stopped in between: the {parts} parts sit one after the other in the rough cut, in recording order",
            "camera_reference": "camera audio: kept as reference and backup for syncing, not as the main track",
            "plan_ambiguous": "the file name fits several planned recordings ({options}): which one is it?",
            "plan_unknown_day": "the file name says {day}, but the plan has no recording that day: was it moved?",
            "memory_guess": "probably {name}{role} ({confidence} %): {why}. Is that right?",
            "script_not_recorded": "{script} is ready to record, no take yet",
            "script_missing_voice": "{script}: the part of {name} is not recorded yet",
            "script_missing_section": "{script}: \"{section}\" is not spoken yet",
            "plan_conflict": "the plan has {name} as {plan}, {source} says {seen}: the plan counts",
        },
        "why": {"zoom": "usual Zoom recorder", "tascam": "usual Tascam", "field_recorder": "usual field recorder",
                "rode": "usual Røde", "lavalier": "usual lavalier", "smartphone": "usual phone", "camera": "usual camera",
                "studio": "usual studio", "voice_memo": "usual voice memo", "outdoors": "outside as usual",
                "indoors": "indoors as usual", "low": "low voice", "high": "high voice"},
        "roles": {"host": ", host", "guest": ", guest", "voice": ", speaker", None: "",
        },
    },
    "de": {
        "kind": {"studio": "eine Studioaufnahme", "field_recorder": "eine Feldaufnahme", "voice_memo": "ein Sprachmemo",
                 "messenger": "eine Messenger-Sprachnachricht", "remote": "eine Remote-Aufnahme",
                 "camera": "Kameraton", "unknown": "eine Aufnahme unbekannter Herkunft"},
        "app": {"whatsapp": "eine WhatsApp-Sprachnachricht", "telegram": "eine Telegram-Sprachnachricht",
                "signal": "eine Signal-Sprachnachricht", "imessage": "eine iMessage-Audionachricht",
                "iphone_memo": "ein iPhone-Sprachmemo", "android_recorder": "eine Android-Aufnahme",
                "riverside": "eine Riverside-Remote-Aufnahme", "zencastr": "eine Zencastr-Remote-Aufnahme",
                "squadcast": "eine SquadCast-Remote-Aufnahme", "cleanfeed": "eine Cleanfeed-Remote-Aufnahme",
                "zoom": "eine Zoom-Call-Aufnahme", "teams": "eine Teams-Call-Aufnahme"},
        "place": {"small_room": "kleinem Raum oder Studio", "hall": "Halle oder großem Raum", "public_space": "öffentlichem Innenraum",
                  "outdoors_urban": "draußen in der Stadt", "outdoors_nature": "draußen in der Natur"},
        "reverb": {"dry": "eher trocken", "reverberant": "verhallt", "very_reverberant": "stark verhallt"},
        "score": {5: "sehr gut", 4: "gut", 3: "brauchbar"}, "score_low": "schwach",
        "date": lambda w: f" vom {w[8:10]}.{w[5:7]}.{w[:4]}",
        "probably": "Vermutlich {kind}{dev}{date}.",
        "ambience": "Vermutlich eine Atmo ohne Sprache{dev}{date}", "audible": ", zu hören: {sounds}.",
        "session": "Teil {kind}, zusammen mit {others}", "session_ambience": "; Atmo-Spur: {files}.",
        "interview": "eines mehrspurigen Interviews", "multitrack": "einer Mehrspur-Session",
        "synced": "Geräteübergreifend angelegt: {items}.", "by_clock": " (nur nach Uhrzeit)", "drift": ", Drift {d} ms/h",
        "quality": "Qualität {word}", "sounds_like": "Klingt", "like": " nach {place}",
        "cut_off": "Endet möglicherweise mitten im Satz.", "complete": "Der letzte Satz klingt vollständig.",
        "script": "Passt zum Skript „{name}“", "literal": " und folgt ihm fast wörtlich",
        "partly": " und folgt ihm zu {pct}", "name_only": " (nur über den Dateinamen zugeordnet).",
        "no_script": "Kein Skript zugeordnet", "no_match": "kein Skriptname passt",
        "story_people": "Hier sprechen {n} Leute", "story_one": "Hier spricht eine Person",
        "story_voices": " (der Stimmlage nach {items})", "story_reg": {"high": ("eine Frau", "{k} Frauen"), "low": ("ein Mann", "{k} Männer")},
        "story_and": " und ", "story_first": ", erst {a}", "story_then": ", dann {b}", "story_alone": ", {a}",
        "where": {"small_room": "drinnen in einem kleinen Raum", "hall": "in einer Halle", "public_space": "in einem öffentlichen Innenraum",
                  "outdoors_urban": "draußen auf der Straße", "outdoors_nature": "draußen im Grünen"},
        "tie": "Gleichstand zwischen {names}", "new": "Neue Aufnahme „{file}“", "tip": "Heads-up: ",
        "folder": "Ich habe dir den Ordner angelegt: {path}", "folder_added": "Liegt im bestehenden Folgenordner: {path}", "folder_error": "Ordner fehlt: {error}",
        "weekdays": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
        "update": "Update zur Aufnahme vom {day}: Neue Files sind gelandet.",
        "update_nodate": "Neue Files sind gelandet.",
        "interview_files": "Die {device}-Dateien gehören zu einem Interview: {n} Sprecherspuren sind da ({tracks})",
        "planned_interview": "Die {device}-Dateien gehören zum geplanten Interview{place}: {tracks} {are} da",
        "dn": {"content": {"speech": "Sprecherspur", "ambience": "Atmo"}, "other": "Aufnahme",
               "source": {"studio": "Studio", "field_recorder": "Feldrekorder", "voice_memo": "Sprachmemo",
                          "messenger": "Messenger", "remote": "Remote", "camera": "Kamera"}, "mic": "Mic {n}",
               "addition": {"retake": "Retake", "part": "Teil"}},
        "track_of": "die Spur von {name} ({track})", "are": ["ist", "sind"], "at": " in {place}",
        "ambience_ok": ", die Atmo läuft mit und ist komplett ({file}).",
        "ambience_short": ", aber die Atmo ist kürzer als das Interview ({file}).",
        "no_ambience": ", keine Atmo-Spur.",
        "track_quality": "Ton: {items}.", "take": "{take} nehmen, {over} {why}.",
        "light": {"green": "🟢", "yellow": "🟡", "red": "🔴"},
        "light_why": {"very_reverberant": "hallt stark", "reverberant": "hallt", "snr": "rauscht", "noise_floor": "rauscht",
                      "bleed": "hat Übersprechen", "dnsmos": "klingt dumpf", "level_spread": "schwankt im Pegel"}, "device_files": "", "lead": "Im Vordergrund: {items}.",
        "voices": "Stimmen: {items}.", "voice_n": "Stimme {n}",
        "unread": ("Eine Aufnahme konnte ich nicht lesen, ich versuche es beim nächsten Lauf wieder.",
                   "{n} Aufnahmen konnte ich nicht lesen, ich versuche es beim nächsten Lauf wieder."),
        "no_text": ("Eine Aufnahme ließ sich nicht transkribieren und hat deshalb keinen Text.",
                    "{n} Aufnahmen ließen sich nicht transkribieren und haben deshalb keinen Text."),
        "folder_done": "[takemap · {name}] Dein Projekt ist transkribiert",
        "folder_open": "[takemap · {name}] Noch nicht fertig",
        "folder_empty": "[takemap · {name}] Keine Aufnahmen gefunden",
        "folder_count": "{done} von {total} Aufnahmen sind transkribiert.",
        "folder_again": "{n} sind noch offen. Starte den Ordner noch einmal, dann mache ich dort weiter.",
        "folder_unsorted": "Alle {total} Aufnahmen sind transkribiert, aber beim Zuordnen gab es einen Fehler. Deshalb zeigt die App "
                           "die Transkripte noch nicht. Sie sind gespeichert, nichts muss neu transkribiert werden.",
        "folder_access": "Entweder ist der Ordner leer, oder macOS lässt Python ihn nicht lesen.",
        "stopped_subject": "[takemap] Lauf angehalten",
        "stopped": "takemap hat den Lauf wegen dieses Problems angehalten:\n\n{reason}\n\n"
                   "Deine Aufnahmen sind unverändert. Der nächste Lauf versucht es wieder. Details stehen in launchd.err.log.\n",
        "missed_subject": "[takemap] Geplante Aufnahme fehlt",
        "missed": "Heads-up: Für {what} am {day}{time} ist noch keine Aufnahme da. Wurde sie verschoben, oder fehlt nur der Upload?",
        "missed_kind": {"interview": "das geplante Interview", "host": "die geplante Moderation"},
        "missed_any": "die geplante Aufnahme", "missed_time": " um {time} Uhr",
        "drives_subject": "[takemap] Externe Platte nicht angeschlossen",
        "drive_away": "Heads-up: Die Platte „{name}“ war seit {day} nicht mehr angeschlossen. Darauf liegen {n} Aufnahme(n) "
                      "aus dem Archiv; sie bleiben im Index und auffindbar, zum Öffnen die Platte anschließen.",
        "head_archive": "Das Archiv umfasst {n} Sessions.", "head_archive_one": "Das Archiv umfasst eine Session.", "head_who": "{a} hat{day} {what}{with_} aufgenommen.",
        "head_none": "Neu{day}: {what}.", "head_with": " mit {b}", "head_day": " am {day}", "head_and": " und ",
        "head_more": "Dazu {n} weitere Sessions.",
        "head_kind": {"interview": "ein neues Interview", "studio_interview": "ein neues Studio-Interview",
                      "studio": "eine neue Studioaufnahme", "field": "eine neue Feldaufnahme", "memo": "ein neues Sprachmemo",
                      "ambience": "eine neue Atmo", "whatsapp": "eine neue WhatsApp-Nachricht", "other": "eine neue Aufnahme"},
        "kicker": "takemap · Archiv-Update · {when}", "figures": ("Sessions", "Stunden Material", "Spuren"),
        "open_timeline": "Das ganze Archiv als Zeitleiste öffnen",
        "status": "Archiv: {sessions} Sessions, {hours:.1f} h, {tracks} Spuren.",
        "status_project": " Projekt: {scripts} Skripte", "status_next": ", nächste geplante Aufnahme {day}",
        "subject_one": "[takemap] Neue Aufnahme: {file}", "subject_many": "[takemap] {n} neue Aufnahmen",
        "tips": {
            "noise_floor": "Grundrauschen {value} dBFS (Ziel ≤ {limit:.0f}): Gain-Staging prüfen, im Schnitt notfalls mit DeepFilterNet entrauschen",
            "snr": "wenig Abstand zwischen Stimme und Rauschen: Mikro näher an die Quelle, ggf. DeepFilterNet",
            "reverb": "Raum ist deutlich hörbar: näher ans Mikro oder Raum dämpfen, im Schnitt ggf. De-Reverb",
            "disturbance": "Störgeräusch von außen ({sounds}): Stelle vor dem Schnitt anhören",
            "level_spread": "Stimme schwankt stark im Pegel: Abstand zum Mikro konstant halten, im Schnitt Clip-Gain/Leveler",
            "missing_tracks": "Interview war mit {planned} Spuren geplant, nur {found} ist da",
            "mobile_long": "Handy-/Messenger-Audio, {minutes} Min. lang: gut für kurze Einspieler, nicht für lange Strecken sendefähig",
            "second_script": "in dieser Aufnahme wird noch ein zweites Skript gelesen: {script}",
            "unclosed": "die Datei wurde nie sauber abgeschlossen und enthält {seconds} s. Bitte prüfen, ob etwas fehlt",
            "remote": "Remote-Interview: Mikro des Gastes prüfen",
            "bleed": "{source} spricht in {tracks} über (nur {db} dB Abstand): im Schnitt Gate oder Phase prüfen",
            "remote_local": "lokale Aufnahme gleicher Länge gefunden ({files}), als Double-Ender nutzen, wenn sie besser klingt",
            "remote_no_local": "keine lokale Aufnahme des Gastes gefunden, wenn möglich Double-Ender anfragen",
            "double_ender": "die lokale Aufnahme {file} passt dazu: bei {offset_s} s anlegen, die Uhren driften {drift_ms_per_h} ms pro Stunde",
            "voice_bleed": "die Stimme von {source} ist deutlich auch auf {tracks} ({seconds} s): im Schnitt Gate prüfen",
            "second_voice": "eine zweite Stimme auf {source} ({seconds} s): zwei Personen an einem Mikro?",
            "parts": "der Recorder wurde zwischendurch gestoppt: die {parts} Teile liegen im Rohschnitt in Aufnahmereihenfolge hintereinander",
            "camera_reference": "Kameraton: dient als Referenz und Backup zum Anlegen, nicht als Hauptspur",
            "plan_ambiguous": "der Dateiname passt zu mehreren geplanten Aufnahmen ({options}): welche ist es?",
            "plan_unknown_day": "im Dateinamen steht {day}, laut Plan gab es an dem Tag keine Aufnahme: wurde sie verschoben?",
            "memory_guess": "vermutlich {name}{role} ({confidence} %): {why}. Stimmt das?",
            "script_not_recorded": "{script} ist aufnahmebereit, aber noch ohne Take",
            "script_missing_voice": "{script}: der Part von {name} ist noch nicht aufgenommen",
            "script_missing_section": "{script}: „{section}“ ist noch nicht eingesprochen",
            "plan_conflict": "laut Plan ist {name} {plan}, {source} sagt {seen}: der Plan gilt",
        },
        "why": {"zoom": "üblicher Zoom-Rekorder", "tascam": "übliches Tascam", "field_recorder": "üblicher Feldrekorder",
                "rode": "übliches Røde", "lavalier": "übliches Ansteckmikro", "smartphone": "übliches Handy",
                "camera": "übliche Kamera", "studio": "übliches Studio", "voice_memo": "übliches Sprachmemo",
                "outdoors": "wie meist draußen", "indoors": "wie meist drinnen", "low": "tiefe Stimme", "high": "hohe Stimme"},
        "roles": {"host": ", Host", "guest": ", Gast", "voice": ", Sprecher:in", None: "",
        },
    },
}


def _fmt(template: str, item: dict) -> str:
    return template.format(**{k: ", ".join(map(str, v)) if isinstance(v, list) else v for k, v in item.items() if k != "code"})


def marks(rep: dict, person: str | None = None, lang: str = LANG) -> list[dict]:
    """What the rough cut shows on a track, in file time: where it was recorded (a region per place),
    who speaks when (turns of 3 s or more, pauses under 3 s bridged) and the heads-ups at the spot where it is
    worst (noise, reverb, disturbance); file-wide ones such as the noise floor at the start."""
    t, dur, out = TEXT[lang], rep.get("duration_s") or 0, []
    changes = rep.get("place_changes") or []
    for i, (start, code) in enumerate(changes):
        end = changes[i + 1][0] if i + 1 < len(changes) else dur
        out.append({"kind": "place", "code": code, "start": start, "end": end, "text": t["where"][code][:1].upper() + t["where"][code][1:]})
    for i, v in enumerate(rep.get("_voices") or []):
        sp = (rep.get("speakers") or [])[i] if i < len(rep.get("speakers") or []) else {}
        label = sp.get("name") or (person if i == 0 else None) or t["voice_n"].format(n=i + 1)
        turns: list[list[float]] = []
        for a, b in v.get("spans") or []:
            if turns and a - turns[-1][1] < 3:
                turns[-1][1] = b
            else:
                turns.append([a, b])
        out += [{"kind": "speaker", "start": a, "end": b, "text": label} for a, b in turns if b - a >= 3]
    out += [{"kind": "note", "start": x.get("at", 0.0), "text": _fmt(t["tips"][x["code"]], x)}
            for x in rep.get("tips") or [] if x.get("code") in t["tips"]]
    if rep.get("cut_off"):
        out.append({"kind": "note", "start": max(0.0, dur - 1), "text": t["cut_off"].rstrip(".")})
    return out


def display_name(rep: dict, person: dict | None = None, lang: str = LANG) -> str:
    """Readable track name for index, mail and folders, e.g. "Person A, voice track, studio, mic 1".
    The original file keeps its name and place; this name only points to it."""
    t = TEXT[lang]["dn"]
    mic = re.fullmatch(r"(?:tr|mic|ch)(\d+)", _track(rep["file"]).lower())
    parts = [(person or {}).get("name"), t["content"].get(rep.get("content"), t["other"]),
             t["source"].get(rep.get("source_type")), t["mic"].format(n=int(mic.group(1))) if mic else None,
             t["addition"].get((rep.get("name_parts") or {}).get("addition"))]
    return ", ".join(p for p in parts if p)


def story(rep: dict, t: dict) -> str | None:
    """Plain words for a recording nobody assigned yet: how many talk, which voices, where it moves.
    E.g. "Here 3 people talk (by pitch one woman and 2 men), first indoors in a small room, then outside in the street." """
    sp, pl = rep.get("speakers") or [], [p for p in rep.get("places") or [] if p in t["where"]]
    if not sp and not pl:
        return None
    line = (t["story_one"] if len(sp) == 1 else t["story_people"].format(n=len(sp))) if sp else ""
    regs = [s.get("register") for s in sp]
    items = [(one if k == 1 else many.format(k=k)) for reg, (one, many) in t["story_reg"].items() if (k := regs.count(reg))]
    if items and len(sp) > 1:
        line += t["story_voices"].format(items=t["story_and"].join(items))
    if pl:
        w = [t["where"][p] for p in pl]
        line += (t["story_first"].format(a=w[0]) + "".join(t["story_then"].format(b=b) for b in w[1:])) if len(w) > 1 \
            else t["story_alone"].format(a=w[0])
    return (line.lstrip(", ")[:1].upper() + line.lstrip(", ")[1:] + ".") if line else None


def headline(sessions: int, new: list[tuple[str, list[str], str | None]], lang: str = LANG) -> str:
    """Top of the update mail as a story: "The archive holds 7 sessions. Person A recorded a new studio interview
    with Person B on Saturday." new = [(kind, people in track order, recorded_at)], kind as on the timeline
    (plus "studio_interview"). The first person is the one who recorded, the others are with them."""
    t = TEXT[lang]
    out = [t["head_archive_one" if sessions == 1 else "head_archive"].format(n=sessions)]
    for kind, people, when in new[:3]:
        what = t["head_kind"].get(kind, t["head_kind"]["other"])
        day = t["head_day"].format(day=t["weekdays"][date.fromisoformat(when[:10]).weekday()]) if when else ""
        if people:
            with_ = t["head_with"].format(b=t["head_and"].join(people[1:])) if people[1:] else ""
            out.append(t["head_who"].format(a=people[0], what=what, with_=with_, day=day))
        else:
            line = t["head_none"].format(what=what, day=day)
            out.append(line[0].upper() + line[1:])
    if len(new) > 3:
        out.append(t["head_more"].format(n=len(new) - 3))
    return " ".join(out)


def subject(files: list[str], lang: str = LANG) -> str:
    t = TEXT[lang]
    return t["subject_one"].format(file=files[0]) if len(files) == 1 else t["subject_many"].format(n=len(files))


def missed_text(entries: list[dict], lang: str = LANG) -> tuple[str, str]:
    """Subject and body for planned appointments without a recording (project_docs.missed_recordings)."""
    t = TEXT[lang]
    lines = [t["missed"].format(what=t["missed_kind"].get(e.get("kind"), t["missed_any"])
                                + (t["at"].format(place=e["location"]) if e.get("location") else ""),
                                day=_day(e["date"], t, lang),
                                time=t["missed_time"].format(time=e["time"]) if e.get("time") else "")
             for e in entries]
    return t["missed_subject"], "\n\n".join(lines) + "\n"


def drives_text(drives: list[dict], lang: str = LANG) -> tuple[str, str]:
    """Subject and body for known external drives that have been unplugged a while (sources.update_memory)."""
    t = TEXT[lang]
    lines = [t["drive_away"].format(name=d["name"], day=_day(d["last_seen"], t, lang), n=d["recordings"]) for d in drives]
    return t["drives_subject"], "\n\n".join(lines) + "\n"


def unread_text(unread: int, no_text: int, lang: str = LANG) -> str:
    """The one line about recordings that gave trouble. Empty if there were none."""
    t = TEXT[lang]
    return " ".join(t[key][n > 1].format(n=n) for key, n in (("unread", unread), ("no_text", no_text)) if n)


def stopped_text(reason: str, lang: str = LANG) -> tuple[str, str]:
    """Subject and body for the operator when an error ended the run (problems.announce_stop)."""
    return TEXT[lang]["stopped_subject"], TEXT[lang]["stopped"].format(reason=reason)


def folder_text(name: str, total: int, done: int, left: int, stopped: bool, lang: str = LANG) -> tuple[str, str]:
    """Subject and body when a background folder ends (background.py). done: with a transcript, left: not indexed."""
    t = TEXT[lang]
    if (left or stopped) and total and done == total:
        key, lines = "folder_open", [t["folder_unsorted"].format(total=total)]
    elif left or stopped:
        key, lines = "folder_open", [t["folder_count"].format(done=done, total=total), t["folder_again"].format(n=left)]
    elif not total:
        key, lines = "folder_empty", [t["folder_access"]]
    else:
        key, lines = "folder_done", [t["folder_count"].format(done=done, total=total), unread_text(0, total - done, lang)]
    return t[key].format(name=name), " ".join(filter(None, lines))


def status_text(archive_status: dict, project: dict, today: date, lang: str = LANG, archive: bool = True) -> str:
    """Archive and project status line for every update mail (archive=False: project part only, the HTML mail shows figures)."""
    t = TEXT[lang]
    out = t["status"].format(**archive_status) if archive else ""
    scripts = sum(d.get("kind") == "script" for d in project.get("documents") or [])
    upcoming = sorted(e["date"] for e in project.get("plan") or [] if e.get("date") and e["date"] >= today.isoformat())
    if scripts or upcoming:
        out = (out + t["status_project"].format(scripts=scripts)).lstrip() + (t["status_next"].format(day=_day(upcoming[0], t, lang))
                                                              if upcoming else "") + "."
    return out


def crumbs(escaped: str) -> str:
    """Local paths in mail text as a calm folder trail ("1. Edit › 2 Edit › Show S01E02") instead of one long string;
    the full path stays in the tooltip. Takes text that is already HTML-escaped."""
    def trail(m: re.Match) -> str:
        parts = [x.strip() for x in m.group(0).rstrip(" .").split("/") if x.strip()]
        shown = parts[-3:-1] + [episode_title(parts[-1])] if parts else []
        chips = ' <span style="color:#b5b0a4">›</span> '.join(shown[:-1] + [f"<b>{shown[-1]}</b>"]) if shown else ""
        return (f'<span title="{m.group(0)}" style="display:inline-block;background:#efece3;border-radius:6px;'
                f'padding:2px 8px;font-size:13px;color:#3d3a33">📁 {chips}</span>')
    escaped = re.sub(r"(?:Link: )?(https?://[^\s<]+)", lambda m: f'<a href="{m.group(1)}" style="color:#141413">'
                     + "Link</a>", escaped)  # a word to click, never a bare URL
    return re.sub(r"/(?:Users|Volumes|home)/[^\n<]+", trail, escaped)  # shortcut: a path runs to the end of its line


def update_summary(kinds: list[str], count: int, lang: str = LANG) -> tuple[str, str]:
    de = lang == "de"
    single = {
        "interview": ("Ein Interview.", "One interview."),
        "studio_interview": ("Ein Studiointerview.", "One studio interview."),
        "studio": ("Eine Studioaufnahme.", "One studio recording."),
        "ambience": ("Eine Atmo.", "One ambience recording."),
        "field": ("Eine Reportage.", "One field recording."),
        "memo": ("Ein Sprachmemo.", "One voice memo."),
        "whatsapp": ("Eine WhatsApp-Nachricht.", "One WhatsApp message."),
        "other": ("Eine Aufnahme.", "One recording."),
    }
    first = (single.get(kinds[0], single["other"])[0 if de else 1] if len(kinds) == 1
             else f"{len(kinds)} Sessions." if de else f"{len(kinds)} sessions.")
    if de:
        second = {1: "Eine neue Datei.", 2: "Zwei neue Dateien.", 3: "Drei neue Dateien."}.get(count, f"{count} neue Dateien.")
    else:
        second = {1: "One new file.", 2: "Two new files.", 3: "Three new files."}.get(count, f"{count} new files.")
    return first, second


def _distribution_html(rows: list[dict], chart: bool, lang: str) -> str:
    if not rows:
        return ""
    from timeline import minutes
    de = lang == "de"
    title, accent = ("Wie viel haben", "wir wirklich?") if de else ("How much do", "we really have?")
    hint = ("Von innen nach außen · Aufnahmeart / Gerät / Datei" if de else "Inside out · Recording type / device / file")
    legend = "".join(
        f'<tr><td style="border-top:1px solid #494944;padding:7px 0">'
        f'<span style="color:{row["colour"]};font-size:16px">■</span>&nbsp; {html.escape(row["label"])}</td>'
        f'<td align="right" style="border-top:1px solid #494944;font:14px Menlo,monospace;white-space:nowrap">'
        f'{html.escape(minutes(row["seconds"]))} min</td></tr>' for row in rows)
    image = (f'<td class="stack" width="50%" align="center" style="padding:0 0 0 12px">'
             f'<img src="cid:distribution" width="340" alt="{hint}" style="display:block;width:100%;max-width:380px;border:0">'
             f'<div style="font:11px/1.5 Menlo,monospace;color:#cccac0;padding-top:8px">{hint}</div></td>') if chart else ""
    caption = "Dateilaufzeit nach Aufnahmeart" if de else "File duration by recording type"
    return f"""<tr><td bgcolor="#161614" class="pad" style="padding:30px 32px;background:#161614;color:#f3f0e7">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td class="stack" style="vertical-align:middle;padding-right:14px;color:#f3f0e7">
<div style="font:32px/1.05 Helvetica,Arial,sans-serif;letter-spacing:-1px">{title}<br>
<i style="font:italic 35px/1.1 Georgia,serif;color:#ff6248">{accent}</i></div>
<div style="margin:22px 0 10px;font:11px/1.4 Menlo,monospace;text-transform:uppercase;color:#cccac0">{caption}</div>
<table width="100%" cellpadding="0" cellspacing="0" style="color:#f3f0e7;font:15px/1.25 Helvetica,Arial,sans-serif">{legend}</table>
</td>{image}</tr></table></td></tr>"""


def mail_html(title: str, body: str, figures: dict, timeline_url: str, picture: bool, lang: str = LANG,
              extra: str = "", *, summary: tuple[str, str] | None = None, rows: list[dict] | None = None,
              chart: bool = False) -> str:
    """Pitch layout with live, selectable text and locally embedded charts."""
    t, e = TEXT[lang], html.escape
    de = lang == "de"
    sans = "Helvetica,Arial,sans-serif"
    mono = "Menlo,Consolas,monospace"
    paras = "".join('<hr style="border:0;border-top:1px solid #c2bfb5;margin:24px 0">' if p.startswith("――") else
                    f'<p style="margin:0 0 16px">{crumbs(e(p)).replace(chr(10), "<br>")}</p>'
                    for p in body.strip().split("\n\n") if p.strip())
    hours = f"{figures['hours']:.1f}"
    nums = (figures["sessions"], hours.replace(".", ",") if de else hours, figures["tracks"])
    cells = "".join(f'<td width="33%" style="padding:16px 8px 0 0;vertical-align:top"><div style="font:30px/1.1 {sans};'
                    f'color:#161614">{n}</div><div style="font-size:13px;color:#6b675e">{e(lab)}</div></td>'
                    for n, lab in zip(nums, t["figures"]))
    heading = "Was ist dazugekommen?" if de else "What’s new in the archive?"
    kicker = "Neue Aufnahmen" if de else "New recordings"
    recall = "Rückfrage ans Archiv" if de else "Ask the archive"
    example = "„Welche Folgen sind gemastert?“" if de else "“Which episodes are mastered?”"
    reply = ("Antworte auf diese Mail, um im Projekt zu suchen." if de else
             "Reply to this email to search the project.")
    alt = "Neue Aufnahmen in Rot auf der Zeitleiste" if de else "New recordings in red on the timeline"
    pic = (f'<img src="cid:timeline" width="348" alt="{alt}" style="display:block;width:100%;max-width:660px;border:0">') if picture else ""
    if pic and timeline_url:
        pic = f'<a href="{e(timeline_url)}">{pic}</a>'
    link = (f'<div style="border-top:1px solid #c2bfb5;margin-top:22px;padding-top:12px">'
            f'<a href="{e(timeline_url)}" style="color:#be2616;text-decoration:none">'
            f'{"In der Zeitleiste öffnen" if de else "Open the timeline"} &nbsp;→</a></div>') if timeline_url else ""
    lead = (f'<div style="font:italic 34px/1.12 Georgia,serif;color:#be2616">{e(summary[0])}</div>'
            f'<div style="font:28px/1.12 {sans};letter-spacing:-.7px;margin:2px 0 16px">{e(summary[1])}</div>') if summary else ""
    return f"""<!DOCTYPE html><html lang="{e(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>@media only screen and (max-width:640px) {{
.stack {{display:block!important;width:100%!important;padding:0 0 20px!important}}
.pad {{padding:22px 19px!important}} .heading {{font-size:32px!important}}
}}</style></head><body style="margin:0;background:#e6e3db">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="760" cellpadding="0" cellspacing="0" bgcolor="#f3f0e7"
style="max-width:760px;width:100%;background:#f3f0e7;color:#161614;font:16px/1.48 {sans};overflow-wrap:anywhere">
<tr><td class="pad" style="padding:26px 32px 32px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-bottom:1px solid #aba89f">
<tr><td style="font:bold 19px {sans};letter-spacing:-.8px;padding-bottom:12px">takemap</td>
<td align="right" style="font:11px {mono};text-transform:uppercase;padding-bottom:12px">{kicker}</td></tr></table>
<h1 class="heading" style="font:400 42px/1.05 {sans};letter-spacing:-1.6px;margin:24px 0 28px">{heading}</h1>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font:16px/1.4 {sans};color:#161614"><tr>
<td class="stack" width="50%" style="vertical-align:top;padding-right:24px">
<div style="font:12px/1.4 {mono};color:#62625b;margin:4px 0 14px">{datetime.now():%d.%m.%Y &nbsp; / &nbsp; %H:%M}</div>
{lead}<div>{e(title)}</div>{link}</td>
<td class="stack" width="50%" style="vertical-align:top;border-top:1px solid #aba89f;padding-top:6px">
{pic}<div style="font:11px {mono};color:#62625b;text-transform:uppercase;margin:16px 0 10px">{recall}</div>
<div style="font:italic 21px/1.18 Georgia,serif">{example}</div>
<div style="font:14px/1.35 {sans};color:#62625b;margin-top:9px">{reply}</div></td></tr></table></td></tr>
<tr><td class="pad" style="border-top:1px solid #c2bfb5;padding:26px 32px 32px;font:16px/1.48 {sans};color:#161614">
{extra}{paras}<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #c2bfb5;margin-top:22px"><tr>{cells}</tr></table>
</td></tr>{_distribution_html(rows or [], chart, lang)}</table></td></tr></table></body></html>"""


def mail_text(rep: dict, ws: dict, link: str, lang: str = LANG) -> str:
    """A short readable paragraph per recording instead of a data dump."""
    t = TEXT[lang]
    when = rep.get("recorded_at")
    date = t["date"](when) if when else ""
    dev = f" ({rep['device']})" if rep.get("device") else ""
    if rep.get("content") == "ambience":
        sounds = ", ".join(lb for lb, _ in rep.get("sounds") or [])
        first = t["ambience"].format(dev=dev, date=date) + (t["audible"].format(sounds=sounds) if sounds else ".")
    else:
        kind = t["app"].get(rep.get("source_app")) or t["kind"].get(rep.get("source_type"), t["kind"]["unknown"])
        first = t["probably"].format(kind=kind, dev=dev, date=date)
    out = [first]
    parts = rep.get("name_parts") or {}
    if parts.get("code"):
        show, season, episode = parts["code"].split()
        label = (f"{show} · Staffel {int(season[1:])}, Folge {int(episode[1:])}" if lang == "de"
                 else f"{show} · Season {int(season[1:])}, episode {int(episode[1:])}")
        if parts.get("part"):
            label += (" · Teil " if lang == "de" else " · Part ") + str(parts["part"])
        out.insert(0, label)

    g = rep.get("session") or {}
    if g.get("kind") and g["kind"] != "single":
        shown = g.get("display_names") or {}
        others = ", ".join(shown.get(f, f) for f in g["files"] if f != track_key(rep))
        kind = t["interview"] if g["kind"] == "multitrack_interview" else t["multitrack"]
        out.append(t["session"].format(kind=kind, others=others) +
                   (t["session_ambience"].format(files=", ".join(shown.get(f, f) for f in g["ambience"])) if g.get("ambience") else "."))

    q, r = rep.get("quality"), rep.get("room")
    if lt := light(rep):
        word = t["score"].get(q["score"], t["score_low"])
        out.append(t["quality"].format(word=f"{t['light'][lt['light']]} {word}") + (f", {t['light_why'][lt['why']]}." if lt["why"] else "."))
    if r and (r.get("place") or r.get("reverb")):
        place = t["place"].get(r.get("place")) if r.get("place") else None
        reverb = t["reverb"].get(r.get("reverb")) if r.get("reverb") else None
        out.append(t["sounds_like"] + (t["like"].format(place=place) if place else "") + ("," if place and reverb else "")
                   + (f" {reverb}" if reverb else "") + ".")
    if len(rep.get("speakers") or []) >= 2:
        out.append(t["voices"].format(items=", ".join(f"{s['name'] or t['voice_n'].format(n=i + 1)} {s['share']:.0%}"
                                                       for i, s in enumerate(rep["speakers"]))))
    if rep.get("content") == "speech":
        out.append({True: t["cut_off"], False: t["complete"]}.get(rep.get("cut_off")))

    fid = rep.get("script_fidelity")
    if rep.get("script"):
        how = t["literal"] if fid and fid >= 0.85 else t["partly"].format(pct=f"{fid:.0%}") if fid else ""
        if parts.get("code") and fid is not None:
            how = f". Textähnlichkeit mit dem Transkript {fid:.0%}" if lang == "de" else f". Transcript similarity {fid:.0%}"
        out.append(t["script"].format(name=rep["script"]) + how +
                   (t["name_only"] if rep.get("stage") == "C" and fid is None else "."))
    else:
        reason = rep.get("reason") or {}
        why = t["tie"].format(names=", ".join(reason["names"])) if reason.get("code") == "tie" else t["no_match"]
        if parts.get("code") and reason.get("code") != "tie":
            out.append("Für diese Folge habe ich kein passendes Skript gefunden." if lang == "de"
                       else "I couldn't find a matching script for this episode.")
        else:
            out.append(f"{t['no_script']}: {why}.")
        out.append(story(rep, t))

    lines = [t["new"].format(file=rep.get("display_name") or rep.get("file")), "", "\n".join(x for x in out if x), ""]
    if rep.get("tips"):  # one sentence per line, no bullets (Denis): skimmable, not a paragraph
        lines += [_heads(t, [_fmt(t["tips"][x["code"]], x) for x in rep["tips"]]), ""]
    if link:
        lines.append(f"Link: {link}")
    if ws:  # empty for shared projects: no paths on this Mac in a customer's mail
        lines.append(t["folder_error"].format(error=ws["error"]) if ws.get("error") else
                     t["folder_added" if ws.get("added") else "folder"].format(path=ws.get("episode_dir")))
    return "\n".join(lines)


def _heads(t: dict, items: list[str]) -> str:
    """Heads-up line, then each point as its own short sentence."""
    return t["tip"].rstrip() + "\n" + "\n".join(i[:1].upper() + i[1:].rstrip(".") + "." for i in items)


def _day(when: str, t: dict, lang: str) -> str:
    d = date.fromisoformat(when[:10])
    return f"{t['weekdays'][d.weekday()]}, " + (t["date"](when).replace(" vom ", "").strip() if lang == "de" else when[:10])


def _track(name: str) -> str:
    """Short track label: ZOOM0001_Tr1.WAV → Tr1 (whole name if there is no track suffix)."""
    stem = name.rsplit(".", 1)[0]
    return stem[len(_track_base(name)):].lstrip("_- ") or name


def session_text(reps: list[dict], ws: dict, links: list[str], lang: str = LANG, plan: dict | None = None) -> str:
    """One update per session. Interviews get no script check: scripts only matter for host/narration takes.
    plan = project_docs.plan_check() result: names per track and what is missing."""
    t, plan = TEXT[lang], plan or {}
    g = reps[0].get("session") or {}
    shown = {track_key(r): r["display_name"] for r in reps if r.get("display_name")}
    filenames = {track_key(r): r["file"] for r in reps}
    lab = lambda f: f"“{shown[f]}”" if f in shown else _track(filenames.get(f, f))  # noqa: E731
    sync = [f"{lab(f)} {s['offset_s']:+.2f} s" + (t["drift"].format(d=s["drift_ms_per_h"]) if s.get("drift_ms_per_h") else "")
            + (t["by_clock"] if s["by"] == "clock" else "") for f, s in (g.get("sync") or {}).items() if s["by"] not in ("reference", "device")]
    sync_line = t["synced"].format(items="; ".join(sync)) if sync else ""
    if g.get("kind") != "multitrack_interview" and plan.get("kind") != "interview":
        return "\n\n".join([mail_text(r, ws, link, lang) for r, link in zip(reps, links)] + ([sync_line] if sync_line else []))
    when = next((r["recorded_at"] for r in reps if r.get("recorded_at")), None)
    voices = [r for r in reps if r.get("content") == "speech"]
    amb = [r for r in reps if r.get("content") == "ambience"]
    dev = next((r["device"] for r in reps if r.get("device")), "") or ""
    out = [t["update"].format(day=_day(when, t, lang)) if when else t["update_nodate"]]
    names = plan.get("names") or {}
    if names:
        place = (plan.get("entry") or {}).get("location")
        tracks = [lab(track_key(r)) if track_key(r) in shown or track_key(r) not in names
                  else t["track_of"].format(name=names[track_key(r)]["name"], track=_track(r["file"])) for r in voices]
        line = t["planned_interview"].format(device=dev or "Zoom", place=t["at"].format(place=place) if place else "",
                                             tracks=" & ".join(tracks), are=t["are"][len(voices) > 1])
    else:
        line = t["interview_files"].format(device=dev or "Zoom", n=len(voices), tracks=", ".join(lab(track_key(r)) for r in voices))
    if amb:
        longest = max(r.get("duration_s") or 0 for r in voices) if voices else 0
        short = (amb[0].get("duration_s") or 0) < longest - 1
        line += t["ambience_short" if short else "ambience_ok"].format(file=lab(track_key(amb[0])))
    else:
        line += t["no_ambience"]
    out.append(line)
    # a traffic light per track and, with two mics on one voice, which to take: advice, not measurements
    items = [f"{lab(track_key(r))} {t['light'][lt['light']]}" + (f" {t['light_why'][lt['why']]}" if lt["why"] else "")
             for r in voices if (lt := light(r, g.get("bleed")))]
    if items:
        out.append(t["track_quality"].format(items=", ".join(items)))
    out += [t["take"].format(take=lab(a["take"]), over=lab(a["over"]), why=t["light_why"][a["why"]])
            for a in advice(voices, g.get("bleed"))]
    if sync_line:
        out.append(sync_line)
    if g.get("lead_share"):
        out.append(t["lead"].format(items=", ".join(f"{lab(f)} {v:.0%}" for f, v in g["lead_share"].items())))
    r0 = next((r.get("room") for r in voices if r.get("room")), None)
    if r0 and (r0.get("place") or r0.get("reverb")):
        place = t["place"].get(r0.get("place")) if r0.get("place") else None
        reverb = t["reverb"].get(r0.get("reverb")) if r0.get("reverb") else None
        out.append(t["sounds_like"] + (t["like"].format(place=place) if place else "") + ("," if place and reverb else "")
                   + (f" {reverb}" if reverb else "") + ".")
    cut = [lab(track_key(r)) for r in voices if r.get("cut_off")]
    if voices and all(r.get("cut_off") is False for r in voices):
        out.append(t["complete"])
    lines = [" ".join(out[:1]), "", "\n".join(out[1:]), ""]
    heads = [_fmt(t["tips"][x["code"]], x) for x in plan.get("missing") or []]
    heads += [_fmt(t["tips"][x["code"]], dict(x, source=lab(x["source"]), tracks=[lab(f) for f in x["tracks"]]))
              for x in g.get("bleed") or []]
    heads += [f"{lab(track_key(r))}: " + _fmt(t["tips"][x["code"]], x) for r in reps for x in r.get("tips") or []]
    if cut:
        heads.insert(0, f"{', '.join(cut)}: " + t["cut_off"].rstrip(".").lower())
    if heads:
        lines += [_heads(t, heads), ""]
    lines += [f"Link: {link}" for link in links if link]
    if ws:  # empty for shared projects: no paths on this Mac in a customer's mail
        lines.append(t["folder_error"].format(error=ws["error"]) if ws.get("error") else t["folder_added" if ws.get("added") else "folder"].format(path=ws.get("episode_dir")))
    return "\n".join(lines)


FEEDBACK_TEXT = {
    "en": {"subject": "[takemap] {n} notes on {episode}", "kicker": "takemap · script feedback · {when}",
           "title": "{n} new notes on {episode}",
           "intro": "{who} commented the script. For you: {parts}. Done and private notes are left out.",
           "more": "All points with timecodes are in Feedback_Marker.txt in the edit folder.",
           "groups": {"sound": "sound", "pronunciation": "pronunciation", "note": "other notes"},
           "headings": {"sound": "Sound", "pronunciation": "Pronunciation", "note": "Notes"}},
    "de": {"subject": "[takemap] {n} Anmerkungen zu {episode}", "kicker": "takemap · Skript-Feedback · {when}",
           "title": "{n} neue Anmerkungen zu {episode}",
           "intro": "{who} hat das Skript kommentiert. Für dich: {parts}. Erledigtes und private Notizen sind raus.",
           "more": "Alle Punkte mit Timecode stehen in Feedback_Marker.txt im Edit-Ordner.",
           "groups": {"sound": "Sound", "pronunciation": "Aussprache", "note": "sonstige Hinweise"},
           "headings": {"sound": "Sound", "pronunciation": "Aussprache", "note": "Hinweise"}},
}
_KINDS = {"sound": "sound", "ton": "sound", "musik": "sound", "music": "sound",
          "aussprache": "pronunciation", "pronunciation": "pronunciation"}


def episode_title(folder: str) -> str:
    """'2026-12-17_Kopie von Kopie von Show__S05E08 _Test_' -> 'Show S05E08 Test'"""
    name = re.sub(r"^\d{4}-\d{2}-\d{2}_", "", folder)
    name = re.sub(r"\b(?:Kopie von|Copy of)\s+", "", name, flags=re.I)
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip()


def feedback_digest(entries: list[dict], receiver: str = "") -> list[dict]:
    """Script comments as the receiver needs them: one per point (the same comment in every script copy counts once),
    without resolved ones and without notes meant for someone else; sorted by kind, then time."""
    norm = lambda s: re.sub(r"\W+", " ", s or "").strip().lower()
    out: list[dict] = []
    for e in entries:
        if e.get("resolved"):
            continue
        content = (e.get("content") or "").strip()
        m = re.match(r"^([^:\n]{1,40}):\s*(.+)$", content, re.S)
        label, text = (m.group(1).strip(), m.group(2).strip()) if m else ("", content)
        to = re.search(r"\b(?:für|for)\s+(\w+)", label, re.I)
        if to and (norm(to.group(1)) == norm((e.get("author") or "").split(" ")[0]) or  # a memo to oneself
                   (receiver and norm(to.group(1)) != norm(receiver.split(" ")[0]))):  # meant for someone else
            continue
        kind = _KINDS.get(norm(label).split(" ")[0] if label else "", "note")
        q, n = norm(e.get("quote"))[:120], norm(text)
        same = next((o for o in out if norm(o.get("quote"))[:120] == q and  # one copy may say a bit more than another
                     (norm(o["text"]).startswith(n) or n.startswith(norm(o["text"])))), None)
        if same is None:
            out.append(dict(e, kind=kind, text=text))
        elif len(text) > len(same["text"]):
            same.update(e, kind=kind, text=text)
    order = list(FEEDBACK_TEXT["en"]["groups"])
    return sorted(out, key=lambda e: (order.index(e["kind"]), float(e.get("sort_sec") or 0)))


def _time(e: dict) -> str:
    w = e.get("window") or ""
    return "" if w.startswith("ca.") else w.strip("[]").split(" - ")[0]  # a guessed window is no help in the DAW


def _short(s: str, n: int = 90) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " …"


def feedback_mail(episode_folder: str, items: list[dict], lang: str = LANG) -> tuple[str, str, str]:
    """Subject, plain text and HTML: a short overview, then one clear list per kind (sound, pronunciation, notes)."""
    t, e = FEEDBACK_TEXT[lang], html.escape
    ep = episode_title(episode_folder)
    authors = list(dict.fromkeys((i.get("author") or "").split(" ")[0] for i in items if i.get("author")))
    counts = {k: sum(i["kind"] == k for i in items) for k in t["groups"]}
    parts = ", ".join(f"{n} × {t['groups'][k]}" for k, n in counts.items() if n)
    title = t["title"].format(n=len(items), episode=ep)
    intro = t["intro"].format(who=" & ".join(authors) or "Someone", parts=parts)
    text, rows = [title, "", intro, ""], ""
    for k in t["groups"]:
        group = [i for i in items if i["kind"] == k]
        if not group:
            continue
        text.append(t["headings"][k].upper())
        rows += (f'<h2 style="font:600 13px/1 -apple-system,Helvetica,Arial,sans-serif;letter-spacing:.06em;'
                 f'text-transform:uppercase;color:#6b675e;margin:28px 0 8px">{e(t["headings"][k])}</h2>')
        for i in group:
            tm, q = _time(i), _short(i.get("quote"), 70).strip("\"“”„ ")
            word = q if k == "pronunciation" and len(q) <= 30 else ""  # the quoted word itself: lead with it
            q = "" if word else q
            text.append(f"- {tm + '  ' if tm else ''}{word + ': ' if word else ''}{i['text']}" + (f"\n  „{q}“" if q else ""))
            rows += (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                     f'style="border-top:1px solid #e3dfd4"><tr>'
                     f'<td width="56" style="padding:10px 0;vertical-align:top;font:13px Menlo,monospace;color:#6b675e">{e(tm)}</td>'
                     f'<td style="padding:10px 0">{f"<b>{e(word)}</b>: " if word else ""}{e(i["text"])}'
                     + (f'<div style="font-size:13px;color:#6b675e;margin-top:3px">„{e(q)}“</div>' if q else "")
                     + "</td></tr></table>")
        text.append("")
    text.append(t["more"])
    body = f"""<!DOCTYPE html><html><body style="margin:0;background:#faf9f5">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#faf9f5"><tr><td align="center">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%"><tr><td style="padding:40px 20px 48px;
font:15px/1.5 -apple-system,'Helvetica Neue',Helvetica,Arial,sans-serif;color:#141413">
<div style="font:13px Menlo,'SF Mono',monospace;color:#6b675e;margin-bottom:14px">{e(t["kicker"].format(when=datetime.now().strftime("%d.%m.%Y, %H:%M")))}</div>
<h1 style="font:400 28px/1.2 Georgia,'Times New Roman',serif;margin:0 0 16px">{e(title)}</h1>
<p style="margin:0 0 8px">{e(intro)}</p>{rows}
<p style="margin:28px 0 0;font-size:13px;color:#6b675e">{e(t["more"])}</p>
</td></tr></table></td></tr></table></body></html>"""
    return t["subject"].format(n=len(items), episode=ep), "\n".join(text) + "\n", body


def plain_html(body: str) -> str:
    """Any text-only mail (Recall answers, missed recordings, drives) in the calm look, paths as folder trails."""
    paras = "".join(f'<p style="margin:0 0 14px">{crumbs(html.escape(p)).replace(chr(10), "<br>")}</p>'
                    for p in body.strip().split("\n\n") if p.strip())
    return ('<!DOCTYPE html><html><body style="margin:0;background:#faf9f5"><table role="presentation" width="100%" '
            'cellpadding="0" cellspacing="0" style="background:#faf9f5"><tr><td align="center"><table role="presentation" '
            'width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%"><tr><td style="padding:32px 20px 40px;'
            "font:15px/1.5 -apple-system,'Helvetica Neue',Helvetica,Arial,sans-serif;color:#141413\">"
            f"{paras}</td></tr></table></td></tr></table></body></html>")
