"""Island series: "3 days without food - which one would you pick?" batch runner.

Builds 5 Kling shots from prompts/island.json. Only the single {FOOD}
placeholder in base_prompt is ever replaced; the background, framing and
camera stay identical across shots so viewers can vote 1-5 in the comments.

Design (reuses v12's safety machinery, v9-v12 files are unchanged):
- shot 1 is text-to-video. Its finished middle frame (frame_shot1.jpg) is
  then used as the image-to-video starting frame for shots 2-5 in phase
  "rest". In practice Kling image-to-video kept shot 1's seafood and
  ignored the different foods in the prompts, so phase "rest-t2v"
  generates shots 2-5 as text-to-video instead (no starting image), using
  the exact same prompts; background consistency then relies on the fixed
  base_prompt wording alone.
- Paid safety: explicit --confirmed plus a per-job USD cap, live quote check
  before every submission, job IDs saved per attempt, and errors that v12
  marks as "recover the original job" are never resubmitted automatically.
  Per the series spec, a shot whose generation itself failed may be retried
  with the same prompt up to settings.max_retries_per_shot attempts; a shot
  that already has a finished mp4 is never regenerated.
- Editing follows v12's policy (eco: 0.5x slowdown, 60fps motion
  interpolation at 720p, 1080x1920, 10 seconds, format QA + motion review),
  except audio: v12's synthesized beat is NOT used. The only audio is an
  optional creator-supplied ambient file (waves / wind / birds) via
  --audio-path, looped or trimmed to length at modest volume with a fade
  out. No audio path means a silent track. No music is added automatically.
- No Japanese telops are generated; they are added in editing afterwards.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import v9
import v10
import v12

TARGET = v12.TARGET          # 10 seconds output
FPS = v12.FPS                # 60 fps output
PLACEHOLDER = "{FOOD}"
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
AUDIO_MAX_BYTES = 100 * 1024 * 1024
AMBIENT_VOLUME = "0.45"      # modest level for ambient sound
AMBIENT_FADE_SECONDS = 1.2
# Errors after a job was accepted must be recovered, never resubmitted.
NO_RESUBMIT_MARKERS = ("recover original job", "do not resubmit",
                       "Repeated status-check failures", "Result fetch failed",
                       "Media download failed", "use saved job ID")


def log(message):
    print(f"[island {time.strftime('%H:%M:%S')}] {message}", flush=True)


def load_config(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("island.json must be a JSON object")
    base = data.get("base_prompt")
    if not isinstance(base, str) or not base.strip():
        raise ValueError("base_prompt must be a non-empty string")
    if base.count(PLACEHOLDER) != 1:
        raise ValueError("base_prompt must contain {FOOD} exactly once")
    rest = base.replace(PLACEHOLDER, "")
    if "{" in rest or "}" in rest:
        raise ValueError("base_prompt must not contain other { } placeholders")
    shots = data.get("shots")
    if not isinstance(shots, list) or len(shots) != 5:
        raise ValueError("shots must be a list of exactly 5 entries")
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError("each shot must be an object")
        if not isinstance(shot.get("id"), int) or isinstance(shot.get("id"), bool):
            raise ValueError("each shot needs an integer id")
        for field in ("label", "food"):
            value = shot.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"shot {shot.get('id')}: {field} must be non-empty text")
            if "{" in value or "}" in value:
                raise ValueError(f"shot {shot['id']}: {field} must not contain placeholders")
    if sorted(s["id"] for s in shots) != [1, 2, 3, 4, 5]:
        raise ValueError("shot ids must be exactly 1..5")
    settings = data.get("settings") or {}
    if settings.get("mode", "eco") not in ("eco", "native"):
        raise ValueError("settings.mode must be eco or native")
    retries = settings.get("max_retries_per_shot", 3)
    if not isinstance(retries, int) or not 1 <= retries <= 3:
        raise ValueError("settings.max_retries_per_shot must be 1..3")
    return data


def build_prompts(cfg):
    """Final prompt per shot: base_prompt with only {FOOD} replaced."""
    base = cfg["base_prompt"]
    built = []
    for shot in sorted(cfg["shots"], key=lambda s: s["id"]):
        prompt = base.replace(PLACEHOLDER, shot["food"])
        if prompt.replace(shot["food"], PLACEHOLDER, 1) != base:
            raise RuntimeError("prompt substitution check failed; base_prompt changed")
        built.append(dict(id=shot["id"], label=shot["label"],
                          food=shot["food"], prompt=prompt))
    return built


def shot_plan(cfg, built, seed, mode, image_info=None):
    seconds = 5 if mode == "eco" else 10
    return dict(version="island-1", genre="island",
                concept_id=f"island-shot-{built['id']}",
                title=built["label"],
                description="Island food-vote series shot; prompt from prompts/island.json.",
                seed=seed, seconds=seconds, generation_seconds=seconds,
                output_seconds=TARGET, output_fps=FPS, mode=mode,
                prompt=built["prompt"], prompt_source="island",
                shot_id=built["id"], label=built["label"], food=built["food"],
                model=v12.IMAGE_MODEL if image_info else v12.MODEL,
                image=image_info, synthetic_visuals=True)


def validate_audio(audio_path):
    """Return a Path for a creator-supplied ambient file, or None."""
    if not audio_path:
        return None
    path = Path(audio_path)
    if not path.is_file():
        raise ValueError("Audio file not found: " + str(audio_path))
    if path.suffix.lower() not in AUDIO_SUFFIXES:
        raise ValueError("Audio must be mp3, wav, m4a, aac, ogg or flac")
    size = path.stat().st_size
    if not size or size > AUDIO_MAX_BYTES:
        raise ValueError("Audio must be 1 byte to 100 MB")
    return path


def audio_descriptor(path):
    if path is None:
        return dict(kind="silent", note="no audio_path given; silent track")
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return dict(kind="ambient", source="creator-supplied file",
                name=path.name, bytes=path.stat().st_size,
                sha256=digest.hexdigest(), volume=AMBIENT_VOLUME,
                fade_out_seconds=AMBIENT_FADE_SECONDS, applied_per_shot=True)


def ambient_filter(audio_path, duration=TARGET):
    fade_start = max(0.0, duration - AMBIENT_FADE_SECONDS)
    if audio_path is None:
        return f"[1:a]atrim=0:{duration},asetpts=N/SR/TB[aout]"
    return (f"[1:a]volume={AMBIENT_VOLUME},atrim=0:{duration},"
            f"asetpts=N/SR/TB,afade=t=out:st={fade_start:.1f}"
            f":d={AMBIENT_FADE_SECONDS}[aout]")


def finish_island(source, out, p, audio_path=None):
    """v12.finish policy (slowdown + interpolation + QA), ambient-only audio."""
    import math
    from fractions import Fraction
    info = v9.probe(source)
    src = next(s for s in info["streams"] if s["codec_type"] == "video")
    duration = float(info["format"]["duration"])
    expected = p["generation_seconds"]
    if not math.isfinite(duration) or abs(duration - expected) > 0.2:
        raise ValueError("Unexpected source duration; original saved for inspection")
    if not 0.50 <= src["width"] / src["height"] <= 0.65:
        raise ValueError("Source is not close to 9:16; original saved")
    with TemporaryDirectory(prefix="island-edit-") as td:
        movie = Path(td) / "short.mp4"
        if audio_path is not None:
            audio_in = ["-stream_loop", "-1", "-i", str(audio_path)]
        else:
            audio_in = ["-f", "lavfi", "-i",
                        "anullsrc=channel_layout=stereo:sample_rate=48000"]
        filters = (f"[0:v]{v12.video_filter(p['mode'])}[vout];"
                   + ambient_filter(audio_path))
        log("editing: FFmpeg render (motion interpolation at 720p, "
            + ("ambient audio" if audio_path is not None else "silent") + ")")
        v9.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-threads", "2", "-filter_threads", "2",
                "-i", str(source), *audio_in,
                "-filter_complex", filters,
                "-map", "[vout]", "-map", "[aout]",
                "-t", str(TARGET), "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "19", "-threads:v", "2", "-c:a", "aac", "-ar", "48000",
                "-ac", "2", "-b:a", "160k", "-movflags", "+faststart",
                str(movie)], timeout=900)
        log("editing: render finished, running QA checks")
        meta = v9.probe(movie)
        video = next(s for s in meta["streams"] if s["codec_type"] == "video")
        audio = next(s for s in meta["streams"] if s["codec_type"] == "audio")
        actual = float(meta["format"]["duration"])
        video_duration = float(video["duration"])
        if ((video["width"], video["height"], video["codec_name"], audio["codec_name"])
                != (1080, 1920, "h264", "aac")
                or Fraction(video["avg_frame_rate"]) != FPS
                or abs(actual - TARGET) > 0.1 or abs(video_duration - TARGET) > 0.1
                or int(video["nb_frames"]) != TARGET * FPS):
            raise RuntimeError("Output format, duration or frame-count QA failed")
        v9.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "2",
                "-i", str(movie), "-f", "null", "-"], timeout=150)
        qa = v10.motion_review(movie, TARGET, out)
        shutil.copyfile(movie, out / "short.mp4")
    return dict(source_resolution=[src["width"], src["height"]],
                source_duration=duration, output_resolution=[1080, 1920],
                duration_seconds=actual, fps=FPS, frames=TARGET * FPS,
                interpolation_resolution=[720, 1280], motion_qa=qa,
                sha256=hashlib.sha256((out / "short.mp4").read_bytes()).hexdigest())


def extract_frame(video, frame_path):
    duration = v9.duration(video)
    at = max(0.1, duration / 2)
    v9.ff("-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
          "-q:v", "2", str(frame_path))
    log(f"frame saved: {frame_path} (at {at:.1f}s of {video})")
    return frame_path


def generate_shot(cfg, built, *, provider, out, seed, mode, confirmed, max_usd,
                  image_value, image_info, audio_path, key):
    sid = built["id"]
    final = out / f"shot{sid}.mp4"
    plan = shot_plan(cfg, built, seed + sid, mode, image_info)
    if final.exists():
        log(f"shot {sid} ({built['label']}): already finished, skipping")
        return dict(status="skipped_existing", job_id=None, estimated_usd="0",
                    jobs_submitted=0, plan=plan)
    v10.write(out / f"plan_shot{sid}.json", plan)
    if provider == "plan":
        log(f"shot {sid} ({built['label']}): planned only")
        return dict(status="planned", job_id=None, estimated_usd="0",
                    jobs_submitted=0, plan=plan)
    source = out / f"shot{sid}-source.mp4"
    job = None
    quote = "0"
    submitted = 0
    if provider == "offline-test":
        if image_value:
            log("offline-test: synthetic fixture, image input ignored")
        v9.ff("-f", "lavfi", "-i",
              f"testsrc2=size=360x640:rate=24:duration={plan['generation_seconds']}",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source))
    elif provider == "kling":
        attempts = int((cfg.get("settings") or {}).get("max_retries_per_shot", 3))
        url = None
        last_error = None
        for attempt in range(1, attempts + 1):
            receipt = out / f"job_shot{sid}_attempt{attempt}.json"
            try:
                url, job, quote = v12.fal_job(plan, key, receipt, max_usd,
                                              image_value)
                submitted += 1
                shutil.copyfile(receipt, out / f"job_shot{sid}.json")
                break
            except (RuntimeError, ValueError) as e:
                submitted += 1
                if any(marker in str(e) for marker in NO_RESUBMIT_MARKERS):
                    raise RuntimeError(
                        f"Shot {sid}: job may already exist at the provider; "
                        f"recover it instead of resubmitting ({e})") from None
                last_error = e
                log(f"shot {sid}: generation attempt {attempt}/{attempts} "
                    f"failed: {e}")
                if attempt == attempts:
                    raise RuntimeError(
                        f"Shot {sid} failed after {attempts} attempts: "
                        f"{last_error}") from None
                time.sleep(5)
        partial = out / f"shot{sid}-source.partial"
        v12.download_with_retry(url, partial)
        partial.replace(source)
    with TemporaryDirectory(prefix=f"island-shot{sid}-") as td:
        work = Path(td)
        qa = finish_island(source, work, plan, audio_path)
        shutil.copyfile(work / "short.mp4", final)
        review = work / "review.jpg"
        if review.is_file():
            shutil.copyfile(review, out / f"review_shot{sid}.jpg")
    log(f"shot {sid} ({built['label']}): done -> {final}")
    return dict(status="done", job_id=job, estimated_usd=quote,
                jobs_submitted=submitted, plan=plan, qa=qa)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", type=Path, default=Path("prompts/island.json"))
    ap.add_argument("--phase", choices=["shot1", "rest", "rest-t2v", "all"],
                    default="all")
    ap.add_argument("--provider", choices=["plan", "offline-test", "kling"],
                    default="plan")
    ap.add_argument("--image-path", default="",
                    help="Starting frame for shots 2-5 (phase rest only; "
                         "phase rest-t2v is text-to-video and ignores it)")
    ap.add_argument("--audio-path", default="",
                    help="Optional ambient sound file (waves/wind/birds); "
                         "empty = silent. No music is added automatically.")
    ap.add_argument("--confirmed", action="store_true")
    ap.add_argument("--max-usd", default="0")
    ap.add_argument("--mode", choices=["eco", "native"], default=None)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--out", type=Path, default=Path("out/island"))
    a = ap.parse_args()

    cfg = load_config(a.prompts)
    settings = cfg.get("settings") or {}
    mode = a.mode or settings.get("mode", "eco")
    built = build_prompts(cfg)
    by_id = {b["id"]: b for b in built}
    audio_path = validate_audio(a.audio_path or None)
    base_seed = a.seed if a.seed is not None else int(settings.get("seed", 1201))

    key = None
    if a.provider == "kling":
        key = os.getenv("FAL_KEY")
        v12.paid_gate(a.confirmed, a.max_usd, key)

    a.out.mkdir(parents=True, exist_ok=True)
    plan_doc = dict(series=cfg.get("series"), title=cfg.get("title"),
                    base_prompt=cfg["base_prompt"],
                    base_prompt_sha256=hashlib.sha256(
                        cfg["base_prompt"].encode("utf-8")).hexdigest(),
                    mode=mode, provider=a.provider, phase=a.phase,
                    audio=audio_descriptor(audio_path),
                    shots=built)
    v10.write(a.out / "plan.json", plan_doc)
    log(f"plan ready: {len(built)} shots, phase={a.phase} "
        f"provider={a.provider} mode={mode}")
    for b in built:
        log(f"prompt shot {b['id']} ({b['label']}): {b['prompt']}")

    results = {}

    def do_shot(built_shot, image_value, image_info):
        return generate_shot(cfg, built_shot, provider=a.provider, out=a.out,
                             seed=base_seed, mode=mode,
                             confirmed=a.confirmed, max_usd=a.max_usd,
                             image_value=image_value, image_info=image_info,
                             audio_path=audio_path, key=key)

    frame_path = a.out / "frame_shot1.jpg"
    rest_image_value, rest_image_info = None, None
    if a.phase == "rest" and a.image_path:
        rest_image_value, rest_image_info = v12.resolve_image(
            None, a.image_path)
        if a.provider == "offline-test":
            rest_image_value = None  # synthetic fixture cannot take an image
    if a.phase == "rest" and a.provider == "kling" and not a.image_path:
        raise ValueError("phase rest with provider kling needs --image-path "
                         "(the frame saved from shot 1)")
    if a.phase == "rest-t2v" and a.image_path:
        log("phase rest-t2v is text-to-video; --image-path is ignored")

    if a.phase in ("shot1", "all"):
        results[1] = do_shot(by_id[1], None, None)
        shot1_video = a.out / "shot1.mp4"
        if a.provider != "plan" and shot1_video.is_file():
            if not frame_path.is_file() or results[1]["status"] == "done":
                extract_frame(shot1_video, frame_path)

    if a.phase in ("rest", "all"):
        if a.phase == "all" and a.provider != "plan":
            if not frame_path.is_file():
                raise ValueError("frame_shot1.jpg is missing; run phase shot1 "
                                 "first or check shot 1 output")
            rest_image_value, rest_image_info = v12.resolve_image(
                None, str(frame_path))
            if a.provider == "offline-test":
                rest_image_value = None
        for sid in (2, 3, 4, 5):
            results[sid] = do_shot(by_id[sid], rest_image_value,
                                   rest_image_info)

    if a.phase == "rest-t2v":
        # Text-to-video for shots 2-5: no starting image, so the prompt's
        # own food is what gets generated (image-to-video kept shot 1's
        # seafood). Same generate_shot path as shot 1, same safety rules.
        for sid in (2, 3, 4, 5):
            results[sid] = do_shot(by_id[sid], None, None)

    manifest = dict(plan_doc,
                    results={str(sid): {k: v for k, v in r.items()
                                        if k not in ("plan", "qa")}
                             | ({"qa": r["qa"]} if "qa" in r else {})
                             for sid, r in results.items()},
                    jobs_submitted_total=sum(r["jobs_submitted"]
                                             for r in results.values()),
                    publication="manual review required; add Japanese telops "
                                "in editing, never via the AI model",
                    containsSyntheticMedia=True)
    v10.write(a.out / "manifest.json", manifest)
    if a.provider == "plan":
        print("Island plan only: no provider calls and no video")
    else:
        print("Island draft ready; manual review required")


def self_test():
    import unittest
    from unittest.mock import patch
    class Tests(unittest.TestCase):
        def setUp(self):
            self.cfg_path = Path(__file__).with_name("prompts") / "island.json"
            self.cfg = load_config(self.cfg_path)
        def test_placeholder_exactly_once(self):
            self.assertEqual(self.cfg["base_prompt"].count(PLACEHOLDER), 1)
        def test_substitution_is_food_only(self):
            built = build_prompts(self.cfg)
            self.assertEqual([b["id"] for b in built], [1, 2, 3, 4, 5])
            for b in built:
                self.assertEqual(
                    b["prompt"].replace(b["food"], PLACEHOLDER, 1),
                    self.cfg["base_prompt"])
                self.assertNotIn(PLACEHOLDER, b["prompt"])
        def test_config_rejects_second_placeholder(self):
            bad = json.loads(json.dumps(self.cfg))
            bad["base_prompt"] += " {FOOD}"
            with TemporaryDirectory() as td:
                p = Path(td) / "bad.json"
                p.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(p)
        def test_audio_validation(self):
            self.assertIsNone(validate_audio(""))
            self.assertIsNone(validate_audio(None))
            with TemporaryDirectory() as td:
                with self.assertRaises(ValueError):
                    validate_audio(str(Path(td) / "missing.mp3"))
                txt = Path(td) / "notes.txt"
                txt.write_text("not audio", encoding="utf-8")
                with self.assertRaises(ValueError):
                    validate_audio(str(txt))
                ok = Path(td) / "waves.mp3"
                ok.write_bytes(b"ID3" + b"0" * 64)
                self.assertEqual(validate_audio(str(ok)), ok)
        def test_ambient_filter_is_ambient_only(self):
            with_audio = ambient_filter(Path("waves.mp3"))
            self.assertIn("volume=" + AMBIENT_VOLUME, with_audio)
            self.assertIn("afade=t=out", with_audio)
            silent = ambient_filter(None)
            self.assertNotIn("afade", silent)
            self.assertNotIn("volume", silent)
        def test_plan_mode_no_api(self):
            with TemporaryDirectory() as td, \
                    patch.object(v12, "fal_job") as submit:
                out = Path(td) / "draft"
                argv = ["island.py", "--provider", "plan", "--phase", "all",
                        "--prompts", str(self.cfg_path), "--out", str(out)]
                with patch.object(sys, "argv", argv):
                    main()
                submit.assert_not_called()
                doc = json.loads((out / "plan.json").read_text(
                    encoding="utf-8"))
                self.assertEqual(len(doc["shots"]), 5)
                self.assertFalse((out / "shot1.mp4").exists())
        def test_rest_t2v_plan_mode_no_image(self):
            with TemporaryDirectory() as td, \
                    patch.object(v12, "fal_job") as submit, \
                    patch.object(v12, "resolve_image") as resolve:
                out = Path(td) / "draft"
                argv = ["island.py", "--provider", "plan",
                        "--phase", "rest-t2v",
                        "--prompts", str(self.cfg_path), "--out", str(out)]
                with patch.object(sys, "argv", argv):
                    main()
                submit.assert_not_called()
                resolve.assert_not_called()
                doc = json.loads((out / "plan.json").read_text(
                    encoding="utf-8"))
                self.assertEqual(doc["phase"], "rest-t2v")
                for sid in (2, 3, 4, 5):
                    plan = json.loads(
                        (out / f"plan_shot{sid}.json").read_text(
                            encoding="utf-8"))
                    self.assertIsNone(plan["image"])
                    self.assertEqual(plan["model"], v12.MODEL)
                self.assertFalse((out / "plan_shot1.json").exists())
    r = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    raise SystemExit(0 if r.wasSuccessful() else 1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError, TypeError,
            StopIteration, ArithmeticError) as e:
        raise SystemExit("Island stopped: " + str(e)) from None
