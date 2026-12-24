"""Local end-of-script checks. Work on one project at a time. Script texts stay in the local downloads folder."""
from __future__ import annotations

import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from detection import CODE, SHORT, code, script_rank
from storage import atomic_text

_EPISODE = re.compile(f"{CODE.pattern}|{SHORT.pattern}", re.I)


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def _grams(words, size=4):
    return zip(*(words[i:] for i in range(size)))


def _hits(words, heard, size=4):
    """Positions of the words that belong to a heard sequence."""
    return {i for start, gram in enumerate(_grams(words, size)) if gram in heard for i in range(start, start + size)}


def _alike(one, two):
    return SequenceMatcher(None, one, two, autojunk=False)


def as_scripted(passages: list[str], script: str) -> list[list[str]]:
    """The words of every spoken passage, a misheard one as the script has it. For comparing only, never to show:
    a slip of the tongue looks the same. Other words, added ones and "not" stay as they were heard."""
    # shortcut: a word misheard at the very start or end of a passage can be missed, 9 of 49 red passages stayed red in all
    text, out = _words(script), []
    place = _alike([], text)
    for said in map(_words, passages):
        place.set_seq1(said)
        at = place.find_longest_match(0, len(said), 0, len(text))
        if at.size >= 2:  # a single word is no evidence for the place in the script
            start = at.b - at.a
            near = text[max(0, start - 3):start + len(said) + 3]
            said = [w for tag, i, j, k, m in _alike(said, near).get_opcodes() for w in
                    (near[k:m] if tag == "replace" and _alike("".join(said[i:j]), "".join(near[k:m])).ratio() >= .7 else said[i:j])]
        out.append(said)
    return out


def coverage(paragraphs: list[str], takes: list[str]) -> dict:
    """Find the last supported paragraph, not a percentage of the script recorded."""
    heard = {g for take in takes for g in _grams(_words(take))}
    last = remaining = substantial = supported = 0
    for i, paragraph in enumerate(paragraphs, 1):
        words = _words(paragraph)
        hits = _hits(words, heard)
        if len(hits) >= 8:
            supported += len(hits)
            last, remaining, substantial = i, 0, 0
        else:
            remaining += len(words)
            substantial += len(words) >= 12
    return {"last": last, "remaining": remaining, "supported": supported,
            "gap": last > 0 and substantial >= 2 and remaining >= 100}


def _read(paragraphs, takes):
    """Per paragraph: True if at least half of its words are heard, None if it is too short to tell.
    Counts words in sequences of three, not the sequences: a single misheard name or number breaks several of them."""
    heard = {g for take in takes for g in _grams(_words(take), 3)}
    return [len(_hits(w, heard, 3)) * 2 >= len(w) if len(w) >= 12 else None for w in map(_words, paragraphs)]


def read_share(paragraphs: list[str], takes: list[str]) -> float:
    """Share of the substantial paragraphs heard in the takes, 0 to 1. A gap in the middle counts too."""
    long = [r for r in _read(paragraphs, takes) if r is not None]
    return round(sum(long) / len(long), 2) if long else 0.0


def gaps(paragraphs: list[str], takes: list[str]) -> list[tuple[int, int]]:
    """First and last index of every run of substantial paragraphs that is not heard."""
    out, open_run = [], False
    for i, read in enumerate(_read(paragraphs, takes)):
        if read is False:
            out.append((out.pop()[0], i) if open_run else (i, i))
        if read is not None:
            open_run = not read
    return out


_END = re.compile(r"\b(abspann|outro|credits|verabschiedung|closing credits)\b", re.I)
_BYE = re.compile(r"\b(bis (?:zum nächsten|zur nächsten|nächste woche)|tschüss|see you next|thanks for listening)\b", re.I)
_SOURCES = re.compile(r"^[#* _\[\]-]*(?:quellen|sources|links|recherche|research notes)\s*[:\]#*]*$", re.I)


def split_script(text: str) -> tuple[list[str], set[str]]:
    """Keep structural cues separate from the narration and trailing reference lists."""
    lines = [s.strip() for s in text.lstrip("\ufeff").splitlines() if s.strip()]
    body, markers = [], set()
    for i, line in enumerate(lines):
        links = "http" in line and i + 1 < len(lines) and "http" in lines[i + 1]
        if _SOURCES.match(line) or links:
            break
        heading = _END.match(line.strip(" #*[-"))
        late = i >= len(lines) * 0.35
        if body and len(line.split()) <= 10 and (heading or late and _END.search(line)
                                                and not line.endswith((".", "?", "!"))):
            markers.add("outro")
        if late and _BYE.search(line):
            markers.add("farewell")
        if not markers:
            clean = re.sub(r"\[[^\]]*\]|https?://\S+", " ", line).strip()
            if _words(clean):
                body.append(clean)
    return body, markers


def _continues(body, other):
    """Two substantial matching final paragraphs in order, followed by new material."""
    tail = [words for words in map(_words, body) if len(words) >= 8][-2:]
    if len(tail) != 2 or tail[0] == tail[1]:
        return False
    words = [_words(p) for p in other]
    try:
        end = words.index(tail[1], words.index(tail[0]) + 1)
    except ValueError:
        return False
    rest = words[end + 1:]
    return sum(map(len, rest)) >= 100 and sum(len(p) >= 12 for p in rest) >= 2


_PROMISE = re.compile(
    r"\b(?:(?:wir (?:wollen )?)?(?:klären|verraten|erklären|erzählen|zeigen) "
    r"(?:(?:wir|euch|heute|noch|später) )*|(?:unsere|die zentrale) frage (?:ist |lautet )?|"
    r"our question (?:is )?|we(?: will|'ll) (?:show|explain|tell you|find out) )"
    r"(wer|wo|was|warum|wie|wann|welche\w*|who|where|why|when|how|what|which) (.+)")
_EXPLICIT = re.compile(r"\b(?:die antwort (?:lautet|ist)|das ergebnis (?:lautet|ist)|the answer is|we found that) .+")
_DEFER = re.compile(r"\b(?:in (?:der )?nächsten folge|in teil \w+|fortsetzung folgt|"
                    r"das (?:verraten wir|erfahrt ihr) nächst\w+|next episode|in part \w+)\b")
_UNRESOLVED = re.compile(r"\b(?:bleibt (?:offen|unklar)|unbekannt|wissen .{0,55}nicht|"
                         r"nicht (?:mehr )?(?:ermitteln|feststellen)|still unknown|we don't know)\b")
# Only check explicit promises with a recognisable answer pattern. Silence otherwise.
_ANSWERS = [
    (r"\b(?:bezahlen|bezahlt|zahlt|zahlen|pays?)\b", r"\b(?:(?:be)?zahlt\w*|übernimmt|kommt .+ auf|paid|pays)\b"),
    (r"\b(?:warm|kalt|temperatur|temperature|hot|cold)\b", r"\b(?:grad|degrees|celsius|fahrenheit)\b"),
    (r"\b(?:repariert|reparieren|repaired)\b", r"\b(?:erneuert|ersetzt|repariert|replaced|repaired)\b"),
    (r"\b(?:versteckt|hidden)\b", r"\b(?:lag|steckte|fanden|versteckt|hid|found|under|inside)\b"),
    (r"\b(?:förderung|zuschlag|funding)\b", r"\b(?:zugunsten|erhält|bekam|gewann|geht an|awarded|received)\b"),
]


def closure(body: list[str], takes: list[str]) -> str:
    """A narrow editorial hint. Never treat a grammatical ending as proof of closure."""
    sentences = [s for p in body for s in re.split(r"(?<=[.!?])\s+", p)]
    plain = [re.sub(r"[,.:!?]+", "", s.casefold()).strip() for s in sentences]
    promises = [(i, m[2]) for i, s in enumerate(plain) if (m := _PROMISE.search(s))]
    if len(promises) != 1:
        return "unknown"
    index, topic = promises[0]
    later = plain[index + 1:]
    if not later:
        return "unknown"
    if any(_DEFER.search(s) for s in later):
        return "deferred"
    if any(_UNRESOLVED.search(s) for s in later):
        return "uncertain"
    answer = next((rx for subject, rx in _ANSWERS if re.search(subject, topic)), None)

    def answer_cue(sentence):
        return _EXPLICIT.search(sentence) or (answer and re.search(answer, sentence))

    candidates = [s for i, s in enumerate(later, index + 1)
                  if not sentences[i].endswith("?") and answer_cue(s)]
    if not candidates and not answer:
        return "unknown"
    # A short answer can fit below the ordinary tail threshold. Require evidence
    # the promise itself was recorded before suggesting a missing take.
    heard = [" " + " ".join(_words(t)) + " " for t in takes]

    def recorded(sentence):
        phrase = " " + " ".join(_words(sentence)) + " "
        return any(phrase in t for t in heard)

    if not candidates:
        # The host may have answered off script. Exclude the promise from this check.
        promise = " ".join(_words(plain[index]))
        if any(answer_cue(t.replace(promise, "")) for t in heard):
            return "unknown"
        return "open"
    if recorded(plain[index]) and not any(recorded(s) for s in candidates):
        return "check_answer"
    return "answer_cue"


def episode(*names: str | None) -> str | None:
    """Abstain on contradictory or multiple codes, including a bad script match."""
    codes = {code(m[0]) for name in names if name for m in _EPISODE.finditer(Path(name).name)}
    return codes.pop() if len(codes) == 1 else None


def review(scripts: list[tuple[str, str]], archive: dict) -> dict:
    """One result per episode in this project. A copy never counts as another episode."""
    versions, takes = defaultdict(list), defaultdict(list)
    for name, text in scripts:
        key = episode(name)
        if key and text.strip():
            versions[key].append((name, text))
    for path, row in archive.items():
        key = episode(path, row.get("script"))
        if key in versions and row.get("transcript"):
            takes[key].append(row["transcript"])

    results, history = {}, defaultdict(list)
    for key in sorted(versions, key=lambda k: tuple(map(int, k[1:].split("E")))):
        choices = sorted(versions[key], key=lambda v: script_rank(v[0]), reverse=True)
        tied = {t.strip(): (n, t) for n, t in reversed(choices) if script_rank(n) == script_rank(choices[0][0])}
        if len(tied) > 1:  # two versions of the same rank: the recording tells which one was read
            heard = {g for take in takes[key] for g in _grams(_words(take))}
            fit = {t: len(heard & set(_grams(_words(t)))) for t in tied}
            tied = {t: v for t, v in tied.items() if fit[t] == max(fit.values())}
        if len(tied) > 1:
            results[key] = {"status": "ambiguous"}
            bodies = [split_script(t)[0] for t in tied]
            spoken = [[_words(p) for p in b[:coverage(b, takes[key])["last"]]] for b in bodies]
            if spoken[0] and all(s == spoken[0] for s in spoken):  # same up to where the recording ends: either one will do
                name, text = [*tied.values()][-1]
                results[key].update(script=Path(name).name, text=text)
            continue
        (name, text), = tied.values()
        body, markers = split_script(text)
        if not body:
            continue
        previous = history[key.split("E")[0]]
        missing = [m for m in ("outro", "farewell") if m not in markers and len(previous) >= 3
                   and sum(m in doc for doc in previous) * 4 >= len(previous) * 3]
        previous.append(markers)
        match = coverage(body, takes[key])
        # A tiny pickup can match a paragraph halfway through an otherwise absent
        # episode. Avoid inferring a missing ending from that one short sample.
        if match["gap"] and match["supported"] < 50:
            match["gap"] = False
            status = "insufficient"
        else:
            status = "matched" if match["last"] else "unverified"
        longer = any(_continues(body, split_script(t)[0]) for _, t in choices if t != text)
        results[key] = {**match, "script": Path(name).name, "status": status, "read": read_share(body, takes[key]),
                        "longer_version": longer, "missing": missing, "closure": closure(body, takes[key])}
        if takes[key]:
            results[key]["text"] = text
    return results


def keep_texts(results: dict, folder: Path) -> None:
    """Move the script text of every recorded episode out of the results into a local file, for the comparison in the app."""
    for row in results.values():
        if text := row.pop("text", None):
            atomic_text(folder / (row["script"].removesuffix(".txt") + ".txt"), text)


def notice(result: dict, lang: str) -> str:
    """Only derived signals go into a notification, never text or local file names."""
    de = lang == "de"
    notes = []
    if result.get("gap"):
        n = result["remaining"]
        notes.append(f"Nach dem letzten Treffer folgen noch etwa {n} Wörter im Skript. Weitere Takes prüfen."
                     if de else f"About {n} script words follow the last match. Check for additional takes.")
    if result.get("longer_version"):
        if result.get("status") == "matched" and result.get("remaining") == 0:
            notes.append("Das Transkript reicht bis zum letzten Erzählabsatz der kurzen Fassung."
                         if de else "The transcript reaches the last narrative paragraph of the shorter script.")
        notes.append("Eine längere Fassung enthält danach weiteren Text. Bitte prüfen, ob noch ein Teil geplant ist."
                     if de else "Another version continues beyond this ending. Check if another part is planned.")
    if result.get("missing"):
        labels = {"outro": "Abspann" if de else "outro", "farewell": "Verabschiedung" if de else "sign-off"}
        missing = (" und " if de else " and ").join(labels[m] for m in result["missing"])
        notes.append(f"Im Skript fehlt der sonst übliche Schluss ({missing})."
                     if de else f"The script lacks its usual ending ({missing}).")
    if result.get("closure") == "open":
        notes.append("Eine angekündigte Antwort ist im Skript nicht erkennbar."
                     if de else "Check whether the script answers its opening promise.")
    if result.get("closure") == "check_answer" and not result.get("gap"):
        notes.append("Die Antwort im Skript wurde im Transkript nicht wörtlich gefunden."
                     if de else "The scripted answer was not found verbatim in the transcript.")
    return " ".join(notes)
