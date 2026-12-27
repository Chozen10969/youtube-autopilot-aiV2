"""Wan 2.2 cloud video generation through fal.ai; no local GPU required."""
import os
import subprocess
import tempfile
from pathlib import Path

import requests
import fal_client
import imageio_ffmpeg

ENDPOINT = os.getenv("WAN22_ENDPOINT", "fal-ai/wan/v2.2-a14b/text-to-video")
RESOLUTION = os.getenv("WAN22_RESOLUTION", "480p")
MAX_SCENES = max(1, min(int(os.getenv("WAN22_MAX_SCENES", "6")), 8))
SCENE_FRAMES = 81
SCENE_FPS = 16
NEGATIVE = (
    "text, subtitles, watermark, logo, extra limbs, malformed hands, "
    "distorted faces, flicker, blurry, scary, violent, photorealistic people"
)


def _duration_seconds(audio_path):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    result = subprocess.run(
        [ffmpeg, "-i", str(audio_path)],
        capture_output=True, text=True, check=False
    )
    import re
    match = re.search(r"Duration:\\s*(\\d+):(\\d+):(\\d+(?:\\.\\d+)?)", result.stderr)
    if not match:
        raise RuntimeError("Tidak bisa membaca durasi audio.")
    h, m, s = match.groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def _scene_prompts(content, lines):
    storyboard = content.get("storyboard") or []
    characters = content.get("characters") or []
    if isinstance(characters, list):
        character_text = ", ".join(str(x) for x in characters[:5])
    else:
        character_text = str(characters)
    base = (
        "Bright cheerful 3D animated preschool cartoon, colorful Indonesian "
        "children's music video, soft cinematic lighting, polished family-friendly "
        "animation, smooth natural movement. Keep the same recurring characters "
        f"throughout: {character_text or 'a cute little panda, a yellow chick and a friendly rabbit'}. "
        "Centered composition, clear silhouettes, joyful expressions, no written text. "
    )
    prompts = []
    for scene in storyboard:
        if not isinstance(scene, dict):
            continue
        visual = scene.get("visual_prompt") or scene.get("visual") or ""
        lyric = scene.get("lyric_line") or scene.get("narasi") or ""
        prompt = f"{base}Scene action: {visual}. Song context: {lyric}. Gentle camera movement, characters move and dance to a happy rhythm."
        if visual or lyric:
            prompts.append(prompt[:1800])
        if len(prompts) >= MAX_SCENES:
            break
    if not prompts:
        for line in lines[:MAX_SCENES]:
            prompts.append(f"{base}The characters happily act out this lyric: {line}. They wave, hop and dance in a sunny fantasy playground.")
    if not prompts:
        prompts = [f"{base}Three cute animal friends dance together in a colorful fantasy playground."]
    return prompts[:MAX_SCENES]


def _generate_scene(prompt, output_path):
    args = {
        "prompt": prompt,
        "negative_prompt": NEGATIVE,
        "num_frames": SCENE_FRAMES,
        "frames_per_second": SCENE_FPS,
        "resolution": RESOLUTION,
        "aspect_ratio": "16:9",
        "num_inference_steps": 24,
        "enable_safety_checker": True,
        "enable_output_safety_checker": True,
        "enable_prompt_expansion": True,
        "acceleration": "regular",
        "interpolator_model": "film",
        "num_interpolated_frames": 1,
        "adjust_fps_for_interpolation": True,
        "video_quality": "high",
        "video_write_mode": "balanced",
    }
    result = fal_client.subscribe(ENDPOINT, arguments=args, with_logs=True)
    video_url = ((result or {}).get("video") or {}).get("url")
    if not video_url:
        raise RuntimeError("Wan 2.2 tidak mengembalikan URL video.")
    response = requests.get(video_url, timeout=180)
    response.raise_for_status()
    output_path.write_bytes(response.content)
    if output_path.stat().st_size < 20_000:
        raise RuntimeError("File video Wan 2.2 terlalu kecil atau tidak valid.")


def render_wan22(audio_path, content, lines, output_dir):
    """Generate short Wan clips, concatenate/loop them, and mux the voice audio."""
    api_key = os.getenv("FAL_KEY", "").strip()
    if not api_key:
        raise RuntimeError("FAL_KEY belum diatur di GitHub Secrets. Tambahkan API key fal.ai.")
    os.environ["FAL_KEY"] = api_key
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    duration = _duration_seconds(audio_path)
    prompts = _scene_prompts(content, lines)

    with tempfile.TemporaryDirectory() as temp_dir:
        temp = Path(temp_dir)
        clips = []
        for index, prompt in enumerate(prompts, start=1):
            clip = temp / f"scene-{index:02d}.mp4"
            print(f"Wan 2.2: generating scene {index}/{len(prompts)}")
            _generate_scene(prompt, clip)
            clips.append(clip)

        concat_file = temp / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{p.as_posix()}'\\n" for p in clips),
            encoding="utf-8"
        )
        silent = temp / "wan-scenes.mp4"
        subprocess.run(
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
             "-pix_fmt", "yuv420p", str(silent)],
            check=True, capture_output=True, text=True
        )

        landscape = output_dir / "kids-review-16x9.mp4"
        portrait = output_dir / "kids-review-9x16.mp4"
        for target, width, height in ((landscape, 960, 540), (portrait, 540, 960)):
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1"
            )
            subprocess.run(
                [ffmpeg, "-y", "-stream_loop", "-1", "-i", str(silent),
                 "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
                 "-vf", vf, "-t", f"{duration:.3f}", "-c:v", "libx264",
                 "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags",
                 "+faststart", str(target)],
                check=True, capture_output=True, text=True
            )
    return {
        "youtube": {
            "path": str(landscape), "filename": landscape.name,
            "duration_seconds": round(duration, 2), "width": 960, "height": 540
        },
        "shorts": {
            "path": str(portrait), "filename": portrait.name,
            "duration_seconds": round(duration, 2), "width": 540, "height": 960
        },
        "_meta": {
            "provider": "fal.ai",
            "model": ENDPOINT,
            "resolution": RESOLUTION,
            "scene_count": len(prompts),
            "scene_seconds": 5.06,
        },
    }
