"""Render generated AutoPilot jobs into Indonesian-voice vertical MP4 drafts."""
import asyncio
import os
import subprocess
import tempfile
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from supabase import create_client

BUCKET = os.getenv("AUTOPILOT_VIDEO_BUCKET", "autopilot-videos")
VOICE = os.getenv("AUTOPILOT_TTS_VOICE", "id-ID-GadisNeural")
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


def make_scene_image(title, narration, scene_no, total, output_path):
    palette = [(30, 75, 130), (132, 70, 130), (25, 115, 105),
               (165, 100, 35), (55, 90, 145), (110, 80, 55)]
    bg = palette[(scene_no - 1) % len(palette)]
    image = Image.new("RGB", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(image)

    # Decorative circles and a clean, high-contrast caption panel.
    for i in range(13):
        x = (i * 83 + 37) % WIDTH
        y = (i * 137 + 60) % HEIGHT
        r = 14 + (i % 4) * 7
        draw.ellipse((x-r, y-r, x+r, y+r), fill=(245, 235, 190))

    title_font = get_font(34, True)
    body_font = get_font(42, True)
    meta_font = get_font(23, False)
    draw.rounded_rectangle((38, 210, WIDTH-38, 1010), radius=38, fill=(255, 255, 255))
    draw.text((55, 75), title[:48], font=title_font, fill=(255, 255, 255))
    draw.text((55, 115), f"Adegan {scene_no}/{total}", font=meta_font, fill=(240, 240, 240))

    wrapped = textwrap.wrap(narration.strip(), width=23) or [" "]
    lines = []
    for line in wrapped:
        lines.extend(textwrap.wrap(line, width=23) or [""])
    line_height = 62
    total_h = len(lines) * line_height
    y = max(300, (HEIGHT - total_h) // 2)
    for line in lines[:10]:
        box = draw.textbbox((0, 0), line, font=body_font)
        x = (WIDTH - (box[2] - box[0])) // 2
        draw.text((x, y), line, font=body_font, fill=(25, 40, 65))
        y += line_height

    draw.text((55, 1165), "Belajar sambil bermain", font=meta_font, fill=(255, 255, 255))
    image.save(output_path, format="PNG")


async def synthesize(text, output_path):
    communicate = edge_tts.Communicate(text=text, voice=VOICE, rate="+0%", volume="+0%")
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
            make_scene_image(title, narration, index, len(scenes), image_path)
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
        print("Publishing remains disabled; this is a draft render.")
    except Exception as exc:
        supabase.table("autopilot_jobs").update({
            "status": "failed",
            "last_error": f"{type(exc).__name__}: {str(exc)}"[:1500],
            "updated_at": now_iso(),
        }).eq("id", job_id).execute()
        raise


if __name__ == "__main__":
    main()
