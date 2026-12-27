"""Seed five original Indonesian kids-music jobs per day in WIB."""
import os
from datetime import datetime,time,timezone
from zoneinfo import ZoneInfo
from supabase import create_client
JAKARTA=ZoneInfo("Asia/Jakarta")
SLOTS=[(time(8,0),"Belajar angka 1 sampai 10"),(time(11,0),"Mengenal warna dan bentuk"),
       (time(14,0),"Hewan lucu dan suara mereka"),(time(17,0),"Rajin cuci tangan dan sikat gigi"),
       (time(20,0),"Lagu sebelum tidur yang ceria")]

def main():
    db=create_client(os.environ["SUPABASE_URL"].strip(),os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip())
    now=datetime.now(JAKARTA); rows=[]
    for slot,topic in SLOTS:
        local=datetime.combine(now.date(),slot,tzinfo=JAKARTA)
        rows.append({"job_key":f"kids-{now.date()}-{slot.strftime('%H%M')}",
          "scheduled_for":local.astimezone(timezone.utc).isoformat(),"local_date":now.date().isoformat(),
          "slot_wib":slot.strftime("%H:%M"),"status":"queued",
          "payload":{"channel":os.getenv("AUTOPILOT_CHANNEL","Musik Anak Ceria"),"topic":topic,
            "age":"Anak-anak usia 2–8 tahun","style":"Kartun 2D cerah dengan karakter campuran panda, anak kartun, dan kelinci",
            "format":"kids_song","video_formats":["youtube_16_9","shorts_9_16"],"duration":120,
            "made_for_kids":True,"approved":False,"timezone":"Asia/Jakarta"}})
    result=db.table("autopilot_jobs").upsert(rows,on_conflict="job_key",ignore_duplicates=True).execute()
    print(f"Kids music queue checked for {now.date()} WIB; inserted {len(result.data or [])} new rows.")

if __name__=="__main__": main()
