"""Generate one test source per category with FFmpeg's lavfi sources, then process each with its profile.

  python audio/examples/tones.py            -> audio/examples/out/sources/*.wav and audio/examples/out/<profile>/

Sources are deliberately off-target (44.1 kHz, wrong channel count, quiet or loud, padded with silence) so processing
has something to fix. Nothing is played; listen to the processed files yourself.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
CLI = HERE.parent / "cli.py"

# name: (profile, lavfi graph producing one audio stream); `silence` pads 0.3 s before and after the sound
SOURCES = {
    "sfx_beep": ("sfx", "sine=f=880:d=0.6,volume=-6dB,{silence}"),
    "ui_click": ("ui", "sine=f=2000:d=0.08,volume=-3dB,{silence}"),
    "voice_hum": ("voice", "sine=f=180:d=3,tremolo=f=4:d=0.6,volume=-12dB,{silence}"),
    "music_chord": ("music", "sine=f=220:d=15[a];sine=f=277:d=15[b];sine=f=330:d=15[c];[a][b][c]amix=inputs=3"),
    # 15.03 s of a slowly swelling chord, so the cut loop's seam has something to hide; loops the whole source
    "music_loop_swell": ("music_loop", "sine=f=220:d=15.03[a];sine=f=330:d=15.03[b];[a][b]amix=inputs=2,"
                                       "tremolo=f=0.25:d=0.5"),
    "ambience_wind": ("ambience", "anoisesrc=color=pink:d=12:a=0.3,lowpass=f=800"),
}
SILENCE = "adelay=300:all=1,apad=pad_dur=0.3"


def source(name, graph, folder):
    """Render one lavfi graph to <folder>/<name>.wav at 44.1 kHz stereo."""
    path = folder / f"{name}.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    graph.format(silence=SILENCE), "-ar", "44100", "-ac", "2", str(path)], check=True)
    return path


def main():
    sources = OUT / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    code = 0
    for name, (profile, graph) in SOURCES.items():
        made = OUT / profile / f"{name}.{'ogg' if profile in ('music', 'music_loop', 'ambience') else 'wav'}"
        made.unlink(missing_ok=True)  # the example rebuilds its own outputs; process itself never overwrites
        print(f"{profile:10} ", end="", flush=True)
        code |= subprocess.run([sys.executable, str(CLI), "process", str(source(name, graph, sources)), "--profile",
                                profile, "--out", str(OUT / profile), "--report",
                                str(OUT / f"{name}.report.json")]).returncode
    return code


if __name__ == "__main__":
    sys.exit(main())
