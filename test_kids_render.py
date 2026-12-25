"""Offline smoke test: verify renderer can create both aspect ratios."""
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg
from animasi import render_variants


def main():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        wav_path = root / "tone.wav"
        mp3_path = root / "tone.mp3"
        rate = 22050
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            samples = [int(5000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate * 2)]
            wav.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                        "-i", str(wav_path), "-codec:a", "libmp3lame", str(mp3_path)], check=True)
        results = render_variants(mp3_path.read_bytes(), ["Halo teman-teman", "Mari bernyanyi"],
                                  "Lagu Uji Ceria", root / "output", formats="both", bpm=110)
        assert results["youtube"]["width"] == 960 and results["youtube"]["height"] == 540
        assert results["shorts"]["width"] == 540 and results["shorts"]["height"] == 960
        for item in results.values():
            output = Path(item["path"])
            assert output.exists() and output.stat().st_size > 1000, f"File kosong: {output}"
        print("PASS: renderer menghasilkan video 16:9 dan 9:16 dengan audio.")


if __name__ == "__main__":
    main()
