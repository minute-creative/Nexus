"""Measure speech to text on real recordings. Run from the project folder:

    python tests/eval/voice_eval.py <clips folder> <model> [--clips 4] [--noise 10] [--out result.json]

The folder holds clips.json: a list of {"lang", "file", "text", "seconds"}. The model must
already be downloaded. Character errors are used because not every language puts spaces
between words. --noise adds white noise at that many decibels below the voice.
"""
import argparse
import json
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from faster_whisper.audio import decode_audio

from backend import transcriber

_CODES = {"cmn": "zh"}


def plain(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c if unicodedata.category(c)[0] not in "PSZC" else " " for c in text).split()


def errors(want, got) -> int:
    row = list(range(len(got) + 1))
    for i, a in enumerate(want, 1):
        prev, row[0] = row[0], i
        for j, b in enumerate(got, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a != b))
    return row[-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("model")
    ap.add_argument("--clips", type=int, default=4)
    ap.add_argument("--noise", type=float)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    manager = transcriber.WhisperManager()
    start = time.perf_counter()
    if not manager.load(args.model):
        sys.exit(f"{args.model} is not downloaded")
    load_s = time.perf_counter() - start
    by_lang, taken = defaultdict(list), defaultdict(int)
    rng = np.random.default_rng(0)
    for clip in json.loads((args.folder / "clips.json").read_text(encoding="utf-8")):
        lang = clip["lang"]
        if taken[lang] == args.clips:
            continue
        taken[lang] += 1
        audio = decode_audio(str(args.folder / clip["file"]))
        if args.noise is not None:
            level = float(np.sqrt(np.mean(audio ** 2))) / 10 ** (args.noise / 20)
            audio = audio + rng.normal(0, level, audio.shape).astype(np.float32)
        code = _CODES.get(lang.split("_")[0], lang.split("_")[0])
        guess = manager._model.detect_language(audio)[0]
        start = time.perf_counter()
        parts, _ = manager._model.transcribe(audio, language=code, beam_size=5)
        heard = "".join(p.text for p in parts).strip()
        took = time.perf_counter() - start
        want, got = plain(clip["text"]), plain(heard)
        by_lang[lang].append({
            "letters": len("".join(want)), "letter_errors": errors("".join(want), "".join(got)),
            "words": len(want), "word_errors": errors(want, got), "detected": guess, "right_language": guess == code,
            "audio_s": clip["seconds"], "took_s": round(took, 2), "said": clip["text"], "heard": heard})

    def total(rows, key):
        return sum(r[key] for r in rows)

    rows = [r for rs in by_lang.values() for r in rs]
    for lang, rs in by_lang.items():
        print(f"{lang:12} letters wrong {total(rs, 'letter_errors') / total(rs, 'letters'):6.1%}   "
              f"words wrong {total(rs, 'word_errors') / total(rs, 'words'):6.1%}   "
              f"language found {total(rs, 'right_language')}/{len(rs)}")
    summary = {
        "model": args.model, "clips": len(rows), "noise_db": args.noise, "load_s": round(load_s, 1),
        "letters_wrong": round(total(rows, "letter_errors") / total(rows, "letters"), 3),
        "language_found": f"{total(rows, 'right_language')}/{len(rows)}",
        "seconds_per_10s_of_speech": round(10 * total(rows, "took_s") / total(rows, "audio_s"), 1),
        "peak_memory_mb": psutil.Process().memory_info().peak_wset >> 20}
    print(json.dumps(summary))
    if args.out:
        args.out.write_text(json.dumps({**summary, "languages": by_lang}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
