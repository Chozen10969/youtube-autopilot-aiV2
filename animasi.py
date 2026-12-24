"""Animasi tiga karakter kartun 16:9 untuk lagu MP3."""
import math
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, BEAT = 1280, 720, 24, 0.5
ANGKA = {w: i + 1 for i, w in enumerate(
    "satu dua tiga empat lima enam tujuh delapan sembilan sepuluh".split())}
MAX_SECONDS = 240
THEMES = [("#8ED8F8", "#7BC96F"), ("#FFD6E8", "#9ADBC5"), ("#C9B8FF", "#FFCF70")]


def font(size):
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(path, size) if Path(path).exists() else ImageFont.load_default(size)


def audio_seconds(path):
    out = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(path)],
                         capture_output=True, text=True).stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def friend(d, x, y, color, t, phase, k=1.0, ears=False):
    """Karakter bulat original yang melompat dan melambai."""
    y -= abs(math.sin(math.pi * (t / BEAT + phase))) * 55 * k
    wave = math.sin(t * 6 + phase * 6) * 28
    def box(x1, y1, x2, y2):
        return (x + x1 * k, y + y1 * k, x + x2 * k, y + y2 * k)
    if ears:
        for dx in (-40, 40):
            d.ellipse(box(dx - 24, -200, dx + 24, -60), fill=color, outline="#333", width=4)
    for side in (-1, 1):
        d.line(box(side * 75, 0, side * 125, -30 - side * wave), fill=color, width=max(8, int(26 * k)))
    d.ellipse(box(-90, -90, 90, 90), fill=color, outline="#333", width=4)
    for dx in (-33, 33):
        d.ellipse(box(dx - 19, -42, dx + 19, -4), fill="white")
        if (t + phase) % 3 > 0.12:
            d.ellipse(box(dx - 8, -29, dx + 8, -13), fill="#222")
    d.chord(box(-38, -2, 38, 52), 0, 180, fill="#7A2E3A")


def frame(t, duration, lines, title, theme, intro=3):
    sky, grass = theme
    img = Image.new("RGB", (W, H), sky)
    d = ImageDraw.Draw(img)
    for i in range(4):
        x = (i * 390 + t * 22) % (W + 300) - 150
        for dx, r in ((0, 40), (48, 55), (100, 38)):
            d.ellipse((x + dx - r, 120 - r, x + dx + r, 120 + r), fill="white")
    d.ellipse((-300, 420, 900, 900), fill=grass)
    d.ellipse((500, 450, 1650, 950), fill=grass)
    # Judul saat pembuka, lalu lirik dibagi rata sepanjang lagu.
    if t < intro:
        text = title
    else:
        step = max(duration - intro, 0.1) / len(lines)
        text = lines[min(int((t - intro) / step), len(lines) - 1)]
    words = [w.strip(".,!?;:") for w in text.lower().split()]
    numbers = [ANGKA[w] for w in words if w in ANGKA]
    count = numbers[-1] if numbers else 3
    ears = any("kelinci" in line.lower() for line in lines)
    per_row = min(count, 5)
    for i in range(count):
        row, col = divmod(i, 5)
        in_row = min(count - row * 5, 5)
        x = W / 2 + (col - (in_row - 1) / 2) * (300 if per_row <= 3 else 230)
        y = 470 if count <= 5 else 330 + row * 200
        color = ("#FF8A65", "#FFD54F", "#64B5F6", "#BA68C8", "#81C784")[col]
        friend(d, x, y, color, t, i * 0.33, 1.0 if count <= 3 else 0.7, ears)
    if numbers:
        d.text((130, 110), str(count), font=font(170), fill="#D84315",
               anchor="mm", stroke_width=8, stroke_fill="white")
    size = 52
    while size > 24 and d.textlength(text, font=font(size)) > W - 120:
        size -= 2
    d.rounded_rectangle((30, 600, W - 30, 700), radius=30, fill="white")
    d.text((W / 2, 650), text, font=font(size), fill="#2B2B52", anchor="mm")
    return img


def render(audio, output, lines, title, seed=0, intro=3):
    duration = min(audio_seconds(audio), MAX_SECONDS)
    proc = subprocess.Popen([
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(audio), "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
        "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "44100",
        "-c:a", "aac", "-b:a", "160k", "-t", str(duration),
        "-movflags", "+faststart", str(output)], stdin=subprocess.PIPE)
    for n in range(int(duration * FPS)):
        img = frame(n / FPS, duration, lines, title, THEMES[seed % len(THEMES)], intro)
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("ffmpeg gagal merender video.")
    return duration


def render_mp3(mp3_bytes, lines, title):
    """Terima isi MP3, kembalikan isi video MP4."""
    with tempfile.TemporaryDirectory() as tmp:
        audio, video = Path(tmp, "lagu.mp3"), Path(tmp, "video.mp4")
        audio.write_bytes(mp3_bytes)
        render(audio, video, lines or [title], title)
        return video.read_bytes()