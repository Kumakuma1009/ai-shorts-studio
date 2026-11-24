"""V11: manual Kling 2.5 Turbo Pro drafts; no automatic paid retries or publishing."""
import argparse
import hashlib
import json
import math
import os
import random
import shutil
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import v9
import v10

MODEL = "fal-ai/kling-video/v2.5-turbo/pro/text-to-video"
TARGET = 10
FPS = 60
NEGATIVE = "extra limbs, distorted anatomy, flicker, abrupt cuts, text, watermark, blurry, static image"

def make_plan(genre, seed, metrics, mode):
    seconds = 5 if mode == "eco" else 10
    p = v10.plan(genre, seed, metrics, seconds)
    p.update(version=11, model=MODEL, generation_seconds=seconds,
             output_seconds=TARGET, output_fps=FPS, mode=mode)
    if mode == "eco":
        p["prompt"] += (" Perform the complete short action briskly in five seconds, "
                        "with clear deliberate gestures and continuous movement. "
                        "The clip will be slowed in editing; avoid pauses, motion blur "
                        "and frantic or impossible movements.")
    return p

def fal_job(p,key,receipt,cap):
    quote=v10.paid_quote(key,p["seconds"],cap)
    v10.write(receipt,dict(provider="fal",state="submission_pending",estimated_usd=quote))
    result=v10.json_http("https://queue.fal.run/"+MODEL,key,"queue.fal.run",{"prompt":p["prompt"],"duration":str(p["seconds"]),"aspect_ratio":"9:16","negative_prompt":NEGATIVE,"enable_safety_checker":True})
    job=v10.valid_id(result["request_id"])
    v10.write(receipt,dict(provider="fal",state="accepted",job_id=job,estimated_usd=quote))
    return poll_job(key,job,result["status_url"],result["response_url"]),job,quote

def poll_job(key,job,status_url,response_url):
    import time
    deadline=time.monotonic()+3600
    while time.monotonic()<deadline:
        status=v10.json_http(status_url,key,"queue.fal.run").get("status")
        if status=="COMPLETED":
            return v10.json_http(response_url,key,"queue.fal.run")["video"]["url"]
        if status not in ("IN_QUEUE","IN_PROGRESS"):
            raise RuntimeError("Unexpected fal status; check original job")
        time.sleep(12)
    raise RuntimeError("60-minute wait expired; recover original job, do not resubmit")

def paid_gate(confirmed, cap, key):
    if not confirmed or not key:
        raise ValueError("Explicit paid approval and FAL_KEY required")
    n = Decimal(str(cap))
    if not n.is_finite() or not Decimal("0") < n <= Decimal("3"):
        raise ValueError("USD cap must be >0 and <=3")

def video_filter(mode, work_width=720, work_height=1280):
    speed = 2 if mode == "eco" else 1
    # Motion estimation at 720p to limit CPU use. Preserve raw provider output separately.
    return (f"setpts={speed}*(PTS-STARTPTS),"
            f"scale={work_width}:{work_height}:force_original_aspect_ratio=increase,"
            f"crop={work_width}:{work_height},setsar=1,"
            "tpad=stop_mode=clone:stop_duration=0.6,"
            "minterpolate=fps=60:mi_mode=mci:mc_mode=obmc:me_mode=bidir:"
            "me=epzs:search_param=16:vsbmc=1,"
            "trim=duration=10,setpts=PTS-STARTPTS,"
            "scale=1080:1920,format=yuv420p")

def finish(source, out, p):
    info = v9.probe(source)
    src = next(s for s in info["streams"] if s["codec_type"] == "video")
    duration = float(info["format"]["duration"])
    expected = p["generation_seconds"]
    if not math.isfinite(duration) or abs(duration-expected) > 0.2:
        raise ValueError("Unexpected source duration; original saved for inspection")
    if not 0.50 <= src["width"]/src["height"] <= 0.65:
        raise ValueError("Source is not close to 9:16; original saved")
    # Do not run a second generation on an editing failure.
    with TemporaryDirectory(prefix="v11-edit-") as td:
        music = Path(td)/"music.wav"
        movie = Path(td)/"short.mp4"
        v9.beat(music, TARGET, p["seed"])
        v9.run(["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-y",
                "-threads","2","-filter_threads","2","-i",source,"-i",music,
                "-map","0:v:0","-map","1:a:0","-vf",video_filter(p["mode"]),
                "-t",str(TARGET),"-c:v","libx264","-preset","veryfast","-crf","19",
                "-threads:v","2","-c:a","aac","-ar","48000","-ac","2",
                "-b:a","160k","-movflags","+faststart",movie], timeout=900)
        meta = v9.probe(movie)
        video = next(s for s in meta["streams"] if s["codec_type"] == "video")
        audio = next(s for s in meta["streams"] if s["codec_type"] == "audio")
        actual = float(meta["format"]["duration"])
        video_duration = float(video["duration"])
        if ((video["width"],video["height"],video["codec_name"],audio["codec_name"])
                != (1080,1920,"h264","aac")
                or Fraction(video["avg_frame_rate"]) != FPS
                or abs(actual-TARGET) > 0.1 or abs(video_duration-TARGET) > 0.1
                or int(video["nb_frames"]) != TARGET*FPS):
            raise RuntimeError("Output format, duration or frame-count QA failed")
        v9.run(["ffmpeg","-v","error","-xerror","-nostdin","-threads","2",
                "-i",movie,"-f","null","-"], timeout=150)
        qa = v10.motion_review(movie, TARGET, out)
        shutil.copyfile(movie,out/"short.mp4")
    return dict(source_resolution=[src["width"],src["height"]],
                source_duration=duration, output_resolution=[1080,1920],
                duration_seconds=actual, fps=FPS, frames=TARGET*FPS,
                interpolation_resolution=[720,1280], motion_qa=qa,
                sha256=hashlib.sha256((out/"short.mp4").read_bytes()).hexdigest())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider",choices=["plan","kling","offline-test","recover"],default="plan")
    ap.add_argument("--mode",choices=["eco","native"],default="eco")
    ap.add_argument("--genre",choices=["auto",*v10.CONCEPTS],default="dance")
    ap.add_argument("--confirmed",action="store_true")
    ap.add_argument("--max-usd",default="0")
    ap.add_argument("--request-id",default="")
    ap.add_argument("--seed",type=int)
    ap.add_argument("--out",type=Path,default=Path("out/v11"))
    a = ap.parse_args()
    if a.out.exists():
        raise ValueError("Output directory already exists")
    if v10.FAL != MODEL:
        raise RuntimeError("V10 provider endpoint changed; review before use")
    seed = a.seed if a.seed is not None else random.SystemRandom().randrange(2**32)
    v10.extend_catalog(Path("v10-concepts.json"))
    p = make_plan(a.genre,seed,v10.read_metrics(Path("v10-metrics.json")),a.mode)
    p["provider"] = a.provider
    a.out.mkdir(parents=True)
    v10.write(a.out/"plan.json",p)
    if a.provider == "plan":
        print("Plan only: no provider calls and no video")
        return
    source = a.out/"source.mp4"
    receipt = a.out/"job.json"
    job = None
    quote = "0"
    if a.provider == "kling":
        key = os.getenv("FAL_KEY")
        paid_gate(a.confirmed,a.max_usd,key)
        # V10 checks live pricing before one explicit submission and saves job ID.
        url,job,quote = fal_job(p,key,receipt,a.max_usd)
        partial = a.out/"source.partial"
        v10.download(url,partial)
        partial.replace(source)
    elif a.provider == "recover":
        key=os.getenv("FAL_KEY")
        if not key or not a.request_id: raise ValueError("FAL_KEY and original request ID required")
        job=v10.valid_id(a.request_id)
        root="https://queue.fal.run/fal-ai/kling-video/requests/"+job
        v10.write(receipt,dict(provider="fal",state="recovering",job_id=job))
        url=poll_job(key,job,root+"/status",root)
        partial=a.out/"source.partial"
        v10.download(url,partial)
        partial.replace(source)
        quote="0"
    else:
        # Clearly synthetic fixture: never submitted to an AI provider.
        v9.ff("-f","lavfi","-i",
              f"testsrc2=size=360x640:rate=24:duration={p['generation_seconds']}",
              "-c:v","libx264","-pix_fmt","yuv420p",source)
    qa = finish(source,a.out,p)
    manifest = dict(p,**qa,job_id=job,estimated_usd=quote,
                    video_jobs_submitted=int(a.provider=="kling"),
                    synthetic_test=a.provider=="offline-test",
                    publication="manual review required; never publish test fixture",
                    containsSyntheticMedia=True,
                    audio_source="original synthesized beat; not choreography-synced",
                    notes="60fps is interpolated, not native; quality requires visual review")
    v10.write(a.out/"manifest.json",manifest)
    if job:
        v10.write(receipt,dict(provider="fal",state="draft_ready",job_id=job,estimated_usd=quote))
    print("V11 draft ready; manual review required")

def self_test():
    import unittest
    from unittest.mock import patch
    class Tests(unittest.TestCase):
        def test_modes(self):
            for mode,n in [("eco",5),("native",10)]:
                p=make_plan("dance",42,[],mode)
                self.assertEqual(p["seconds"],n)
                self.assertEqual(p["generation_seconds"],n)
                self.assertEqual(p["output_seconds"],10)
                self.assertEqual(p["output_fps"],60)
        def test_filter(self):
            self.assertTrue(video_filter("eco").startswith("setpts=2*"))
            self.assertTrue(video_filter("native").startswith("setpts=1*"))
            self.assertIn("minterpolate=fps=60:mi_mode=mci",video_filter("eco"))
        def test_gate(self):
            for confirmed,cap,key in [(False,"1","mock"),(True,"0","mock"),
                                      (True,"NaN","mock"),(True,"4","mock"),(True,"1","")]:
                with self.assertRaises(ValueError):
                    paid_gate(confirmed,cap,key)
            paid_gate(True,"0.35","mock")
        def test_live_quote_guard(self):
            with patch.object(v10,"json_http",return_value={"prices":[dict(
                endpoint_id=MODEL,unit="second",currency="USD",unit_price=.07)]}):
                self.assertEqual(v10.paid_quote("mock",5,"0.35"),"0.35")
                with self.assertRaises(RuntimeError):
                    v10.paid_quote("mock",5,"0.34")
        def test_plan_no_api(self):
            with TemporaryDirectory() as td, patch.object(v10,"fal_job") as submit:
                output=Path(td)/"draft"
                with patch.object(sys,"argv",["v11.py","--provider","plan","--out",str(output),"--seed","42"]):
                    main()
                submit.assert_not_called()
                self.assertEqual(json.loads((output/"plan.json").read_text())["seconds"],5)
        def test_payload(self):
            with TemporaryDirectory() as td, patch.object(v10,"paid_quote",return_value="0.35"), patch.object(v10,"json_http",side_effect=[
                dict(request_id="mock",status_url="https://queue.fal.run/status",response_url="https://queue.fal.run/result"),
                {"status":"COMPLETED"},{"video":{"url":"https://fal.media/test"}}]) as api:
                fal_job(make_plan("dance",42,[],"eco"),"mock",Path(td)/"job.json","0.35")
                payload=api.call_args_list[0].args[3]
                self.assertEqual(payload["duration"],"5")
                self.assertEqual(payload["aspect_ratio"],"9:16")
                self.assertTrue(payload["enable_safety_checker"])
                self.assertEqual(api.call_count,3)
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    raise SystemExit(0 if r.wasSuccessful() else 1)

if __name__ == "__main__":
    if sys.argv[1:]==["--self-test"]:
        self_test()
    try:
        main()
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,StopIteration,ArithmeticError) as e:
        raise SystemExit("V11 stopped: "+str(e)) from None
