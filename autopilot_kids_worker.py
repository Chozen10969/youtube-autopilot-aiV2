"""Generate original Indonesian kids-song lyrics and storyboard."""
import os
from datetime import datetime,timezone
from supabase import create_client
from multi_ai_router import generate_json

def env_value(name, default=""):
    value=os.getenv(name)
    return value.strip() if isinstance(value,str) and value.strip() else default

def ask(prompt):
    return generate_json(
        prompt,
        task="kids_music",
        preferred=("freellmapi", "claude", "gemini", "openrouter"),
        required_keys=("title", "lyrics", "storyboard"),
        timeout=120,
    )

def main():
    db=create_client(os.environ["SUPABASE_URL"].strip(),os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip())
    now=datetime.now(timezone.utc).isoformat()
    jobs=db.table("autopilot_jobs").select("*").eq("status","queued").lte("scheduled_for",now).order("scheduled_for").limit(1).execute().data or []
    if not jobs:
        print("No due kids-song jobs.")
        return
    job=jobs[0]
    jid=job["id"]
    payload=job.get("payload") or {}
    claim=db.table("autopilot_jobs").update({"status":"processing","attempts":int(job.get("attempts") or 0)+1,"updated_at":now}).eq("id",jid).eq("status","queued").select("id").execute()
    if not claim.data:
        print("Job already claimed.")
        return
    try:
        prompt=f"""Create an ORIGINAL Indonesian children's song. Topic: {payload.get('topic')}. Audience: ages 2-8. Duration 90-120 seconds. Make simple memorable verses and a repeating chorus, cheerful rhymes, BPM 90-125, original animal characters and 6-10 sequential storyboard scenes. Each scene has visual_prompt, lyric_line, duration_seconds. Avoid copying existing songs, melodies, characters or brands. Return JSON keys: title, lyrics, description, tags, bpm, mood, characters, storyboard."""
        content,provider,errors=ask(prompt)
        content.update({"ai_provider":provider,"fallback_errors":errors,"format":"kids_song","made_for_kids":True,"approved":False})
        db.table("autopilot_jobs").update({"status":"generated","payload":{**payload,"content":content},"updated_at":datetime.now(timezone.utc).isoformat(),"last_error":None}).eq("id",jid).execute()
        print(f"Generated {content['title']} via {provider}.")
        print("Current free voice renderer is spoken TTS, not a singing voice.")
    except Exception as exc:
        db.table("autopilot_jobs").update({"status":"failed","last_error":f"{type(exc).__name__}: {str(exc)}"[:1400],"updated_at":datetime.now(timezone.utc).isoformat()}).eq("id",jid).execute()
        raise

if __name__=="__main__":
    main()
