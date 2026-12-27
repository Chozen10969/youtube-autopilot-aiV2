"""Render cheerful Indonesian spoken-voice preview and both 2D video formats."""
import os, asyncio, tempfile
from pathlib import Path
from datetime import datetime, timezone
import edge_tts
from supabase import create_client
from animasi import render_variants
from wan22_cloud import render_wan22

BUCKET=os.getenv("AUTOPILOT_VIDEO_BUCKET","autopilot-videos")
VOICE=os.getenv("AUTOPILOT_TTS_VOICE","id-ID-GadisNeural")
VOICE_RATE=os.getenv("AUTOPILOT_TTS_RATE","+8%")
VOICE_PITCH=os.getenv("AUTOPILOT_TTS_PITCH","+3Hz")
VIDEO_FORMAT=os.getenv("AUTOPILOT_VIDEO_FORMAT","both")
VIDEO_PROVIDER=os.getenv("AUTOPILOT_VIDEO_PROVIDER","wan22").strip().lower()
MIME=["audio/mpeg","video/mp4"]

def ensure_bucket_mime_types(storage):
    try: bucket=storage.get_bucket(BUCKET)
    except Exception:
        storage.create_bucket(BUCKET,options={"public":False,"allowed_mime_types":MIME}); return
    current=getattr(bucket,"allowed_mime_types",None)
    if current is None and hasattr(bucket,"model_dump"): current=bucket.model_dump().get("allowed_mime_types")
    if current is None and hasattr(bucket,"dict"): current=bucket.dict().get("allowed_mime_types")
    current=list(current or [])
    if current:
        merged=sorted(set(current).union(MIME))
        if set(merged)!=set(current): storage.update_bucket(BUCKET,{"allowed_mime_types":merged})

def main():
    db=create_client(os.environ["SUPABASE_URL"].strip(),os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip())
    jobs=db.table("autopilot_jobs").select("*").eq("status","generated").order("scheduled_for").limit(1).execute().data or []
    if not jobs: print("No generated kids songs."); return
    job=jobs[0]; jid=job["id"]; payload=job.get("payload") or {}; content=payload.get("content") or {}
    claim=db.table("autopilot_jobs").update({"status":"processing","attempts":int(job.get("attempts") or 0)+1,"updated_at":datetime.now(timezone.utc).isoformat()}).eq("id",jid).eq("status","generated").select("id").execute()
    if not claim.data: print("Job already claimed."); return
    try:
        lyrics=str(content.get("lyrics") or "")
        lines=[x.strip() for x in lyrics.splitlines() if x.strip() and not (x.strip().startswith("[") and x.strip().endswith("]"))]
        clean="\n".join(lines)
        if not clean: raise ValueError("Lyrics are empty.")
        title=str(content.get("title") or "Lagu Anak")
        seed=sum(ord(ch) for ch in str(content.get("topic") or title))%3
        with tempfile.TemporaryDirectory() as td:
            work=Path(td); mp3=work/"kids-voice-preview.mp3"
            asyncio.run(edge_tts.Communicate(clean,VOICE,rate=VOICE_RATE,pitch=VOICE_PITCH).save(str(mp3)))
            audio=mp3.read_bytes()
            actual_provider=VIDEO_PROVIDER
            fallback_reason=None
            if VIDEO_PROVIDER == "wan22":
                try:
                    variants=render_wan22(mp3,content,lines,work/"videos")
                except Exception as exc:
                    error_text=str(exc).lower()
                    balance_exhausted=("exhausted balance" in error_text or
                                       ("user is locked" in error_text and "balance" in error_text))
                    if not balance_exhausted:
                        raise
                    fallback_reason="Saldo fal.ai habis; otomatis beralih ke renderer lokal gratis."
                    print(f"Wan 2.2 balance exhausted; falling back to local 2D renderer. Details: {str(exc)[:500]}")
                    actual_provider="local"
                    variants=render_variants(audio,lines,title,work/"videos",seed=seed,formats=VIDEO_FORMAT,bpm=content.get("bpm",110))
            elif VIDEO_PROVIDER == "local":
                variants=render_variants(audio,lines,title,work/"videos",seed=seed,formats=VIDEO_FORMAT,bpm=content.get("bpm",110))
            else:
                raise ValueError("AUTOPILOT_VIDEO_PROVIDER harus wan22 atau local.")
            video_meta=variants.pop("_meta",{})
            ensure_bucket_mime_types(db.storage); base=f"jobs/{jid}"
            audio_path=f"{base}/kids-lyric-demo.mp3"
            db.storage.from_(BUCKET).upload(audio_path,audio,file_options={"content-type":"audio/mpeg","upsert":"true"})
            uploaded={}
            for name,item in variants.items():
                path=f"{base}/{item['filename']}"
                data=Path(item["path"]).read_bytes()
                db.storage.from_(BUCKET).upload(path,data,file_options={"content-type":"video/mp4","upsert":"true"})
                uploaded[name]={**item,"storage_path":path}
                if name=="youtube":
                    legacy=f"{base}/kids-review.mp4"
                    db.storage.from_(BUCKET).upload(legacy,data,file_options={"content-type":"video/mp4","upsert":"true"})
                    uploaded[name]["legacy_storage_path"]=legacy
        meta={"bucket":BUCKET,"mp3_storage_path":audio_path,"videos":uploaded,"voice":VOICE,
              "voice_rate":VOICE_RATE,"voice_pitch":VOICE_PITCH,
              "voice_type":"cheerful Indonesian spoken TTS, not singing",
              "music_bpm_for_animation":content.get("bpm",110),
              "video_provider":actual_provider,
              "visual_style":"Wan 2.2 cloud-generated animated scenes" if actual_provider=="wan22" else "local 2D cartoon renderer",
              "wan22_model":video_meta.get("model") if actual_provider=="wan22" else None,
              "wan22_resolution":video_meta.get("resolution") if actual_provider=="wan22" else None,
              "wan22_scene_count":video_meta.get("scene_count") if actual_provider=="wan22" else None,
              "wan22_fallback_reason":fallback_reason,
              "formats":list(uploaded.keys()),"approved_for_publishing":False,
              "rendered_at":datetime.now(timezone.utc).isoformat()}
        db.table("autopilot_jobs").update({"status":"needs_review","payload":{**payload,"render":meta},
            "updated_at":datetime.now(timezone.utc).isoformat(),"last_error":None}).eq("id",jid).execute()
        print(f"Private review assets created for job {jid}: {', '.join(uploaded)}; no YouTube upload.")
        print("Audio is cheerful spoken TTS, not a sung vocal track.")
    except Exception as exc:
        db.table("autopilot_jobs").update({"status":"failed","last_error":f"{type(exc).__name__}: {str(exc)}"[:1400],
            "updated_at":datetime.now(timezone.utc).isoformat()}).eq("id",jid).execute()
        raise

if __name__=="__main__": main()
