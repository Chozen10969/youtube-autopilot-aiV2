"""Render a spoken-lyric MP3 demo and moving 2D cartoon MP4 for review only."""
import os,asyncio,tempfile
from pathlib import Path
from datetime import datetime,timezone
import edge_tts
from supabase import create_client
from animasi import render_mp3

BUCKET=os.getenv("AUTOPILOT_VIDEO_BUCKET","autopilot-videos")
VOICE=os.getenv("AUTOPILOT_TTS_VOICE","id-ID-GadisNeural")
REQUIRED_MIME_TYPES=["audio/mpeg","video/mp4"]

def ensure_bucket_mime_types(storage):
    try:
        bucket=storage.get_bucket(BUCKET)
    except Exception:
        storage.create_bucket(BUCKET,options={"public":False,"allowed_mime_types":REQUIRED_MIME_TYPES})
        return

    # supabase-py returns a SyncBucket/Pydantic object, not a dict.
    current=getattr(bucket,"allowed_mime_types",None)
    if current is None and hasattr(bucket,"model_dump"):
        current=bucket.model_dump().get("allowed_mime_types")
    if current is None and hasattr(bucket,"dict"):
        current=bucket.dict().get("allowed_mime_types")
    current=list(current or [])

    # An empty/null allow-list means unrestricted; do not narrow it.
    if current:
        merged=sorted(set(current).union(REQUIRED_MIME_TYPES))
        if set(merged)!=set(current):
            storage.update_bucket(BUCKET,{"allowed_mime_types":merged})

def main():
    db=create_client(os.environ["SUPABASE_URL"].strip(),os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip())
    jobs=db.table("autopilot_jobs").select("*").eq("status","generated").order("scheduled_for").limit(1).execute().data or []
    if not jobs:
        print("No generated kids songs.")
        return
    job=jobs[0]
    jid=job["id"]
    payload=job.get("payload") or {}
    content=payload.get("content") or {}
    claim=db.table("autopilot_jobs").update({"status":"processing","attempts":int(job.get("attempts") or 0)+1,"updated_at":datetime.now(timezone.utc).isoformat()}).eq("id",jid).eq("status","generated").select("id").execute()
    if not claim.data:
        print("Job already claimed.")
        return
    try:
        lyrics=str(content.get("lyrics") or "")
        clean="\n".join(x for x in lyrics.splitlines() if x.strip() and not (x.strip().startswith("[") and x.strip().endswith("]")))
        if not clean:
            raise ValueError("Lyrics are empty.")
        with tempfile.TemporaryDirectory() as td:
            mp3=Path(td)/"lyrics.mp3"
            asyncio.run(edge_tts.Communicate(clean,VOICE,rate="-5%",pitch="+2Hz").save(str(mp3)))
            audio=mp3.read_bytes()
            title=str(content.get("title") or "Lagu Anak")
            video=render_mp3(audio,[x.strip() for x in clean.splitlines() if x.strip()],title)
            assets=[(f"jobs/{jid}/kids-lyric-demo.mp3",audio,"audio/mpeg"),(f"jobs/{jid}/kids-review.mp4",video,"video/mp4")]
            ensure_bucket_mime_types(db.storage)
            for path,data,mime in assets:
                db.storage.from_(BUCKET).upload(path,data,file_options={"content-type":mime,"upsert":"true"})
        meta={"bucket":BUCKET,"storage_path":f"jobs/{jid}/kids-review.mp4","mp3_storage_path":f"jobs/{jid}/kids-lyric-demo.mp3","voice":VOICE,"voice_type":"spoken TTS, not singing","visual_style":"moving original 2D cartoon, not full 3D","approved_for_publishing":False,"rendered_at":datetime.now(timezone.utc).isoformat()}
        db.table("autopilot_jobs").update({"status":"needs_review","payload":{**payload,"render":meta},"updated_at":datetime.now(timezone.utc).isoformat(),"last_error":None}).eq("id",jid).execute()
        print(f"Private review MP3/MP4 created for job {jid}; no YouTube upload.")
    except Exception as exc:
        db.table("autopilot_jobs").update({"status":"failed","last_error":f"{type(exc).__name__}: {str(exc)}"[:1400],"updated_at":datetime.now(timezone.utc).isoformat()}).eq("id",jid).execute()
        raise

if __name__=="__main__":
    main()
