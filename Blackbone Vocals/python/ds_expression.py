import math


def _number(value, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def make_expression_profiles(notes, mode="light", bpm=120):
    preset = str(mode or "light").strip().lower()
    if preset == "off":
        return [None for _ in notes]

    strength = {"light": 0.45, "natural": 0.65, "full": 1.0, "expressive": 1.25}.get(preset, 0.45)
    tempo = max(40.0, min(240.0, _number(bpm, 120.0)))
    seconds_per_beat = 60.0 / tempo
    groups, group = [], []

    for index, note in enumerate(notes):
        group.append(index)
        next_note = notes[index + 1] if index + 1 < len(notes) else None
        gap = 0.0
        if next_note is not None:
            start = _number(note.get("start"), 0.0)
            length = max(0.0, _number(note.get("len"), 0.0))
            next_start = _number(next_note.get("start"), start + length)
            gap = max(0.0, next_start - (start + length))
        if note.get("isPhraseBoundary") or next_note is None or gap * seconds_per_beat >= 0.3:
            groups.append(group)
            group = []

    profiles = [None] * len(notes)
    for phrase in groups:
        durations = [max(0.05, _number(notes[index].get("len"), 0.5)) for index in phrase]
        total = sum(durations)
        elapsed = 0.0
        for position, (index, duration) in enumerate(zip(phrase, durations)):
            progress = (elapsed + duration * 0.5) / total
            phrase_arc = math.sin(math.pi * progress)
            is_start = position == 0
            is_end = position == len(phrase) - 1
            phrase_gain = 0.83 + 0.12 * phrase_arc - 0.04 * progress
            phrase_gain += 0.035 if is_start else 0.0
            phrase_gain -= 0.12 if is_end else 0.0
            phrase_gain = max(0.62, min(1.0, phrase_gain))
            attack = max(0.55, phrase_gain * (0.82 if is_start else 0.9))
            sustain = min(1.0, phrase_gain * (1.0 + 0.05 * phrase_arc))
            release = max(0.55, phrase_gain * (0.7 if is_end else 0.94))
            velocity_curve = [
                [0.0, 1.0 - strength * (1.0 - attack)],
                [0.12, 1.0 - strength * (1.0 - phrase_gain)],
                [0.72, 1.0 - strength * (1.0 - sustain)],
                [1.0, 1.0 - strength * (1.0 - release)],
            ]

            scoop = -0.22 * strength if is_start else -0.06 * strength
            recovery = min(0.16, max(0.04, 0.08 * (0.7 + strength)))
            phrase_fall = -0.12 * strength if is_end else -0.025 * strength
            pitch_curve = [
                [0.0, scoop],
                [recovery, 0.0],
                [0.58, 0.055 * strength * phrase_arc],
                [0.84, 0.025 * strength],
                [1.0, phrase_fall],
            ]
            profiles[index] = {"velocity": velocity_curve, "pitch": pitch_curve}
            elapsed += duration
    return profiles
