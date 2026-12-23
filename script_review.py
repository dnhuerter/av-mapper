"""Validate the evidence for one promise before suggesting an editorial question."""

RESOLVED = ("answered", "deferred", "inconclusive")


def _status(lines, finding):
    if not isinstance(lines, list) or not lines or not isinstance(finding, dict):
        return None
    if not all(isinstance(line, str) and line.strip() for line in lines):
        return None
    status = finding.get("status")
    promise, evidence = finding.get("promise"), finding.get("evidence")
    if status not in (*RESOLVED, "open") or promise != lines[0] or evidence not in lines[1:]:
        return None
    # Ambiguous quotes cannot supply an exact source position.
    if lines.count(promise) != 1 or lines.count(evidence) != 1:
        return None
    if status == "open" and evidence != lines[-1]:
        return None
    return status


def assess(script, audio, script_finding, audio_finding):
    """Check comparable texts only. Never include generated prose in questions."""
    s = _status(script, script_finding)
    a = _status(audio, audio_finding)
    decision, reason, question = "unchecked", "Keine vergleichbaren, belegten Befunde.", None
    if s and a and script[0] == audio[0]:
        if s == a == "open":
            decision, reason = "ask_story", "Die angekündigte Antwort fehlt in beiden Fassungen."
            question = "Kommt noch eine Auflösung oder soll die Frage offenbleiben?"
        elif s in RESOLVED and a == "open":
            decision, reason = "ask_take", "Die Schlussstelle im Skript fehlt in den vorliegenden Takes."
            question = "Gibt es dafür eine separate Aufnahme?"
        elif s == "open" and a in RESOLVED:
            decision, reason = "check_version", "Die Aufnahme geht über das vorliegende Skript hinaus."
        elif s == a:
            decision, reason = "quiet", {
                "answered": "Die angekündigte Frage wird beantwortet.",
                "deferred": "Die Auflösung wird ausdrücklich vertagt.",
                "inconclusive": "Das offene Rechercheergebnis wird erklärt.",
            }[s]
    return {"decision": decision, "reason": reason, "question": question}
