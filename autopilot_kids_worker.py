"""Generate original Indonesian kids-song lyrics and storyboard."""
import os,json,re,requests
from datetime import datetime,timezone
from supabase import create_client

def env_value(name, default=""):
    value=os.getenv(name)
    return value.strip() if isinstance(value,str) and value.strip() else default

BASE=env_value("CLAUDE_BASE_URL","https://ai.databyte.co.id/gateway/v1").rstrip("/")
MODEL=env_value("CLAUDE_MODEL","anthropic/claude-sonnet-5.5")

def ask(prompt):
    system="You are an Indonesian children's songwriter. Return one valid JSON object only. Write original, safe, age-appropriate, singable Bahasa Indonesia lyrics and scene prompts."
    providers=[]
    claude_key=env_value("CLAUDE_API_KEY")
    gemini_key=env_value("GEMINI_API_KEY")
    openrouter_key=env_value("OPENROUTER_API_KEY")
    if claude_key:
        providers.append(("Claude DataByte",lambda:requests.post(BASE+"/chat/completions",headers={"Authorization":"Bearer "+claude_key,"Content-Type":"application/json"},json={"model":MODEL,"temperature":0.7,"response_format":{"type":"json_object"},"messages":[{"role":"system","content":system},{"role":"user","content":prompt}]},timeout=120)))
    if gemini_key:
        gemini_model=env_value("GEMINI_MODEL","gemini-3.5-flash-lite").removeprefix("models/")
        providers.append(("Gemini",lambda:requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent",params={"key":gemini_key},json={"contents":[{"parts":[{"text":system+"\n"+prompt}]}],"generationConfig":{"responseMimeType":"application/json"}},timeout=120)))
    if openrouter_key:
        openrouter_model=env_value("OPENROUTER_MODEL","openrouter/free")
        providers.append(("OpenRouter",lambda:requests.post("https://openrouter.ai/api/v1/chat/completions",headers={"Authorization":"Bearer "+openrouter_key,"Content-Type":"application/json"},json={"model":openrouter_model,"response_format":{"type":"json_object"},"messages":[{"role":"system","content":system},{"role":"user","content":prompt}]},timeout=120)))
    if not providers:
        raise RuntimeError("No AI key found. Configure CLAUDE_API_KEY (DataByte) or a fallback key in GitHub Secrets.")
    errors=[]
    for name,call in providers:
        try:
            response=call()
            if not response.ok:
                raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
            data=response.json()
            raw=data["candidates"][0]["content"]["parts"][0]["text"] if name=="Gemini" else data["choices"][0]["message"]["content"]
            raw=re.sub(r"^\s*```(?:json)?|\s*```\s*$","",raw.strip(),flags=re.I)
            obj=json.loads(raw)
            if not all(obj.get(k) for k in ("title","lyrics","storyboard")):
                raise ValueError("Missing title, lyrics, or storyboard.")
            return obj,name,errors
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__}: {str(exc)[:250]}")
    raise RuntimeError("All AI providers failed: "+" | ".join(errors))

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
