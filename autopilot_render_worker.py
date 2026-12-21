"""Render generated AutoPilot jobs into Indonesian-voice vertical MP4 drafts."""
import asyncio
import os
import subprocess
import tempfile
import textwrap
import time
import io
from urllib.parse import quote
from urllib.request import Request, urlopen
from datetime import datetime, timezone
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from supabase import create_client

BUCKET = os.getenv("AUTOPILOT_VIDEO_BUCKET", "autopilot-videos")
VOICE = os.getenv("AUTOPILOT_TTS_VOICE", "id-ID-ArdiNeural")
POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY", "").strip()
WIDTH, HEIGHT, FPS = 720, 1280, 24


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def get_font(size, bold=False):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def make_scene_image(title, visual, narration, scene_no, total, output_path):
    """Generate one scene-specific 3D cartoon image and add a readable subtitle."""
    prompt = (
        "Vertical 9:16 high quality 3D animated family film still, adorable expressive "
        "characters, colorful cinematic lighting, detailed environment, polished 3D "
        "render, child-friendly educational animation. Scene: " + visual[:700] +
        ". Main subject centered, no words, no letters, no watermark."
    )
    headers = {"User-Agent": "YouTubeAutoPilotAI/2.0"}
    if POLLINATIONS_API_KEY:
        url = "https://gen.pollinations.ai/image/" + quote(prompt, safe="")
        url += "?model=black-forest-labs/flux.1-schnell&width=768&height=1365&seed=" + str(4100 + scene_no)
        headers["Authorization"] = "Bearer " + POLLINATIONS_API_KEY
    else:
        # Legacy free endpoint is rate-limited; space scene requests accordingly.
        url = "https://image.pollinations.ai/prompt/" + quote(prompt, safe="")
        url += "?width=768&height=1365&seed=" + str(4100 + scene_no) + "&nologo=true&safe=true"

    request = Request(url, headers=headers)
    last_error = None
    for attempt in range(3):
        try:
            if not POLLINATIONS_API_KEY and scene_no > 1:
                time.sleep(46)
            with urlopen(request, timeout=180) as response:
                data = response.read()
            artwork = Image.open(io.BytesIO(data)).convert("RGB")
            ratio = WIDTH / HEIGHT
            if artwork.width / artwork.height > ratio:
                new_width = int(artwork.height * ratio)
                left = (artwork.width - new_width) // 2
                artwork = artwork.crop((left, 0, left + new_width, artwork.height))
            else:
                new_height = int(artwork.width / ratio)
                top = (artwork.height - new_height) // 2
                artwork = artwork.crop((0, top, artwork.width, top + new_height))
            image = artwork.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).convert("RGBA")
            overlay = Image.new("RGBA", (WIDTH, 190), (0, 0, 0, 150))
            image.alpha_composite(overlay, (0, HEIGHT - 190))
            draw = ImageDraw.Draw(image)
            font = get_font(29, True)
            y = HEIGHT - 168
            for line in textwrap.wrap(narration.strip(), width=39)[:3]:
                box = draw.textbbox((0, 0), line, font=font)
                x = (WIDTH - (box[2] - box[0])) // 2
                draw.text((x, y), line, font=font, fill="white", stroke_width=1, stroke_fill="black")
                y += 42
            image.convert("RGB").save(output_path, format="JPEG", quality=92)
            return
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(12 * (attempt + 1))
    # Payment-safe fallback: draw an original cartoon locally if the image API is unavailable.
    make_local_cartoon(title, visual, narration, scene_no, total, output_path)


def make_local_cartoon(title, visual, narration, scene_no, total, output_path):
    """Create a colorful faux-3D cartoon locally without external image services."""
    image = Image.new("RGB", (WIDTH, HEIGHT), (105, 190, 245))
    px = image.load()
    for y in range(HEIGHT):
        t = y / HEIGHT
        color = (int(75 + 90*t), int(175 + 45*t), int(245 - 65*t))
        for x in range(WIDTH):
            px[x, y] = color
    draw = ImageDraw.Draw(image, "RGBA")
    for cx, cy, scale in [(120, 180, 1.0), (540, 250, .8), (390, 115, .65)]:
        r = int(48*scale)
        for ox, oy, rr in [(-r, 8, r), (0, -r//3, int(r*1.2)), (r, 10, r)]:
            draw.ellipse((cx+ox-rr, cy+oy-rr, cx+ox+rr, cy+oy+rr), fill=(255,255,255,210))
    draw.ellipse((-180, 760, 470, 1330), fill=(65, 190, 112, 255))
    draw.ellipse((260, 730, 900, 1320), fill=(38, 155, 92, 255))
    draw.ellipse((80, 900, 650, 1450), fill=(125, 215, 105, 255))
    for bx in (55, 640):
        draw.rounded_rectangle((bx, 360, bx+18, 1080), radius=9, fill=(40,145,65,255), outline=(20,105,45,255), width=4)
        for by in range(430, 1050, 115):
            draw.line((bx, by, bx+18, by), fill=(165,220,95,255), width=5)
            draw.ellipse((bx-35,by-45,bx+8,by-15), fill=(55,170,75,255))
            draw.ellipse((bx+12,by-62,bx+65,by-30), fill=(70,185,80,255))
    draw.ellipse((190, 615, 555, 1080), fill=(0,0,0,55))
    draw.ellipse((220, 620, 510, 1030), fill=(247,247,242,255), outline=(35,45,48,255), width=10)
    draw.ellipse((185, 760, 310, 990), fill=(25,30,34,255))
    draw.ellipse((420, 760, 545, 990), fill=(25,30,34,255))
    draw.ellipse((235, 385, 495, 690), fill=(248,248,242,255), outline=(35,45,48,255), width=10)
    draw.ellipse((215, 365, 305, 465), fill=(25,30,34,255))
    draw.ellipse((425, 365, 515, 465), fill=(25,30,34,255))
    draw.ellipse((265, 470, 345, 575), fill=(25,30,34,255))
    draw.ellipse((385, 470, 465, 575), fill=(25,30,34,255))
    draw.ellipse((292, 495, 319, 535), fill=(255,255,255,255))
    draw.ellipse((397, 495, 424, 535), fill=(255,255,255,255))
    draw.ellipse((345, 565, 385, 595), fill=(25,25,25,255))
    draw.arc((330, 570, 400, 635), 10, 170, fill=(45,35,35,255), width=7)
    draw.ellipse((260, 575, 300, 605), fill=(255,150,155,170))
    draw.ellipse((420, 575, 460, 605), fill=(255,150,155,170))
    draw.rounded_rectangle((420, 825, 585, 875), radius=22, fill=(65,155,55,255), outline=(30,95,35,255), width=5)
    draw.line((455, 835, 455, 865), fill=(175,220,110,255), width=5)
    draw.rounded_rectangle((25, 28, 220, 82), radius=24, fill=(255,255,255,210))
    draw.text((45, 40), f"ADEGAN {scene_no}/{total}", font=get_font(22, True), fill=(35,75,70,255))
    draw.rounded_rectangle((24, HEIGHT-205, WIDTH-24, HEIGHT-22), radius=28, fill=(12,35,48,205))
    font = get_font(27, True)
    y = HEIGHT-180
    for line in textwrap.wrap(narration.strip(), width=39)[:3]:
        box = draw.textbbox((0,0), line, font=font)
        draw.text(((WIDTH-(box[2]-box[0]))//2, y), line, font=font, fill=(255,255,255,255), stroke_width=1, stroke_fill=(0,0,0,255))
        y += 39
    image.save(output_path, format="JPEG", quality=92)


async def synthesize(text, output_path):
    communicate = edge_tts.Communicate(text=text, voice=VOICE, rate="+8%", pitch="+15Hz", volume="+0%")
    await communicate.save(str(output_path))


def run_ffmpeg(args):
    executable = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([executable, "-y", *args], check=True, capture_output=True, text=True)


def render_job(job, supabase):
    payload = job.get("payload") or {}
    content = payload.get("content") or {}
    scenes = content.get("storyboard") or []
    title = str(content.get("title") or "AutoPilot Video")
    if not scenes:
        raise ValueError("Job has no storyboard scenes to render.")

    with tempfile.TemporaryDirectory(prefix="autopilot-render-") as tmp:
        work = Path(tmp)
        segment_paths = []
        concat_lines = []
        for index, scene in enumerate(scenes[:12], start=1):
            narration = str(scene.get("narasi") or "").strip()
            if not narration:
                continue
            image_path = work / f"scene_{index:02d}.png"
            audio_path = work / f"scene_{index:02d}.mp3"
            video_path = work / f"scene_{index:02d}.mp4"
            make_scene_image(title, str(scene.get("visual") or narration), narration, index, len(scenes), image_path)
            asyncio.run(synthesize(narration, audio_path))
            run_ffmpeg([
                "-loop", "1", "-framerate", str(FPS), "-i", str(image_path),
                "-i", str(audio_path), "-c:v", "libx264", "-tune", "stillimage",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                "-shortest", "-movflags", "+faststart", str(video_path)
            ])
            segment_paths.append(video_path)

        if not segment_paths:
            raise ValueError("No non-empty narration was found in storyboard.")

        concat_file = work / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in segment_paths),
            encoding="utf-8"
        )
        final_path = work / "autopilot-short.mp4"
        run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", "-movflags", "+faststart", str(final_path)
        ])

        object_path = f"jobs/{job['id']}/autopilot-short.mp4"
        try:
            supabase.storage.get_bucket(BUCKET)
        except Exception:
            supabase.storage.create_bucket(
                BUCKET,
                options={
                    "public": False,
                    # Respect the Supabase project's global upload-size limit.
                    # Omitting file_size_limit avoids requesting a limit above
                    # the plan's maximum (which Storage rejects with HTTP 413).
                    "allowed_mime_types": ["video/mp4"],
                },
            )

        with final_path.open("rb") as video_file:
            supabase.storage.from_(BUCKET).upload(
                path=object_path,
                file=video_file,
                file_options={"content-type": "video/mp4", "upsert": "true"},
            )

        return {
            "bucket": BUCKET,
            "storage_path": object_path,
            "aspect_ratio": "9:16",
            "width": WIDTH,
            "height": HEIGHT,
            "voice": VOICE,
            "voice_style": "energetic male, brighter pitch",
            "visual_style": "3D cartoon API with local illustrated fallback",
            "audio": "edge-tts",
            "format": "video/mp4",
            "approved_for_publishing": bool(content.get("approved", False)),
            "rendered_at": now_iso(),
        }


def main():
    supabase = create_client(
        os.environ["SUPABASE_URL"].strip(),
        os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip(),
    )
    result = (
        supabase.table("autopilot_jobs").select("*")
        .eq("status", "generated").order("scheduled_for").limit(1).execute()
    )
    jobs = result.data or []
    if not jobs:
        print("No generated AutoPilot jobs. Nothing to render.")
        return

    job = jobs[0]
    job_id = job["id"]
    claim = (
        supabase.table("autopilot_jobs")
        .update({"status": "processing", "attempts": int(job.get("attempts") or 0) + 1,
                 "updated_at": now_iso(), "last_error": None})
        .eq("id", job_id).eq("status", "generated").select("id").execute()
    )
    if not claim.data:
        print(f"Job {job_id} was claimed by another renderer; skipping.")
        return

    try:
        render_metadata = render_job(job, supabase)
        payload = {**(job.get("payload") or {}), "render": render_metadata}
        supabase.table("autopilot_jobs").update({
            "status": "rendered",
            "payload": payload,
            "updated_at": now_iso(),
            "last_error": None,
        }).eq("id", job_id).execute()
        print(f"Rendered vertical MP4 saved for job {job_id}.")
        print(f"Supabase Storage: {BUCKET}/{render_metadata['storage_path']}")
        print(f"TTS voice: {VOICE}")
        print("3D cartoon visuals and energetic Indonesian TTS rendered successfully.")
    except Exception as exc:
        supabase.table("autopilot_jobs").update({
            "status": "failed",
            "last_error": f"{type(exc).__name__}: {str(exc)}"[:1500],
            "updated_at": now_iso(),
        }).eq("id", job_id).execute()
        raise


if __name__ == "__main__":
    main()
