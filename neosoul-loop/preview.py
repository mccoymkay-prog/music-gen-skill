#!/usr/bin/env python3
"""
preview.py — MIDI를 WAV로 렌더링해 미리 듣기

엔진:
  fluidsynth : fluidsynth + GM SoundFont(.sf2)가 있으면 실제 악기 샘플로 렌더링
  builtin    : numpy로 만든 간단한 내장 신시사이저 (Rhodes 느낌의 FM 피아노, 베이스, 드럼)
               — 외부 프로그램·SoundFont 없이 어디서나 동작하는 '스케치용' 소리

사용법:
    python3 preview.py output/neosoul_loop.mid               # → output/neosoul_loop.wav
    python3 preview.py output/neosoul_loop.mid --play
    python3 preview.py output/neosoul_loop.mid --engine builtin
    SOUNDFONT=~/soundfonts/FluidR3_GM.sf2 python3 preview.py output/neosoul_loop.mid

이 미리듣기는 확인용입니다. 최종 소리는 Logic Pro의 악기로 만드세요.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import mido

SR = 44100
HERE = Path(__file__).resolve().parent


# -----------------------------------------------------------------------------
# fluidsynth
# -----------------------------------------------------------------------------

def find_soundfont() -> Path | None:
    env = os.environ.get("SOUNDFONT")
    if env and Path(env).expanduser().is_file():
        return Path(env).expanduser()
    candidates = [
        HERE / "soundfonts",
        Path.home() / "Library/Audio/Sounds/Banks",      # macOS
        Path.home() / ".local/share/soundfonts",
        Path("/usr/share/sounds/sf2"),
        Path("/usr/share/soundfonts"),
        Path("/opt/homebrew/share/soundfonts"),
        Path("/usr/local/share/soundfonts"),
    ]
    for folder in candidates:
        if folder.is_dir():
            found = sorted(folder.glob("*.sf2"))
            if found:
                return found[0]
    return None


def render_fluidsynth(mid_path: Path, wav_path: Path, soundfont: Path) -> None:
    # 옵션을 SoundFont·MIDI 경로보다 앞에 둔다 (macOS에서도 옵션이 확실히 적용되도록)
    cmd = ["fluidsynth", "-ni", "-g", "0.7", "-r", str(SR), "-F", str(wav_path),
           str(soundfont), str(mid_path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not wav_path.is_file():
        raise RuntimeError(f"fluidsynth 렌더링 실패:\n{result.stderr.strip() or result.stdout.strip()}")


# -----------------------------------------------------------------------------
# 내장 신시사이저 (numpy)
# -----------------------------------------------------------------------------

def _numpy():
    try:
        import numpy as np
    except ImportError as exc:
        raise SystemExit("내장 미리듣기에는 numpy가 필요합니다:  pip install numpy") from exc
    return np


def collect_notes(mid: mido.MidiFile):
    """MIDI를 (채널, 음, 세기, 시작초, 끝초) 목록으로. 서스테인 페달(CC64)을 반영한다."""
    notes = []
    active: dict[tuple[int, int], tuple[float, int]] = {}
    held: dict[tuple[int, int], list[tuple[float, int]]] = {}
    sustain: dict[int, bool] = {}
    programs: dict[int, int] = {}
    now = 0.0

    def close_held(channel: int, at: float) -> None:
        for key in [k for k in held if k[0] == channel]:
            for start, vel in held.pop(key):
                notes.append((key[0], key[1], vel, start, at))

    for msg in mid:                      # 템포가 반영된 초 단위 delta
        now += msg.time
        if msg.is_meta:
            continue
        if msg.type == "program_change":
            programs[msg.channel] = msg.program
        elif msg.type == "note_on" and msg.velocity > 0:
            key = (msg.channel, msg.note)
            if key in active:            # 같은 음을 다시 치면 앞 음을 끝낸다
                start, vel = active.pop(key)
                notes.append((key[0], key[1], vel, start, now))
            for start, vel in held.pop(key, []):
                notes.append((key[0], key[1], vel, start, now))
            active[key] = (now, msg.velocity)
        elif msg.type in ("note_off", "note_on"):
            key = (msg.channel, msg.note)
            if key in active:
                start, vel = active.pop(key)
                if sustain.get(msg.channel):
                    held.setdefault(key, []).append((start, vel))
                else:
                    notes.append((key[0], key[1], vel, start, now))
        elif msg.type == "control_change" and msg.control == 64:
            down = msg.value >= 64
            if sustain.get(msg.channel) and not down:
                close_held(msg.channel, now)
            sustain[msg.channel] = down

    for (ch, pitch), (start, vel) in active.items():
        notes.append((ch, pitch, vel, start, now))
    for ch in list(sustain):
        close_held(ch, now)
    return notes, now, programs


def _midi_to_hz(pitch: int) -> float:
    return 440.0 * 2 ** ((pitch - 69) / 12)


def _release(np, t, dur, rel):
    return np.where(t < dur, 1.0, np.clip(1.0 - (t - dur) / rel, 0.0, 1.0))


def synth_electric_piano(np, freq, vel, dur):
    rel = 0.35
    t = np.arange(int((dur + rel) * SR)) / SR
    a = (vel / 127.0) ** 1.3
    index = (0.4 + 1.6 * a) * np.exp(-t * 4.0) + 0.1        # 세게 칠수록 밝은 소리
    body = np.sin(2 * np.pi * freq * t + index * np.sin(2 * np.pi * freq * t))
    tine = 0.12 * a * np.exp(-t * 25.0) * np.sin(2 * np.pi * freq * 14.0 * t)
    tremolo = 1.0 + 0.12 * np.sin(2 * np.pi * 4.2 * t)
    env = np.minimum(1.0, t / 0.003) * np.exp(-t * (0.9 + freq / 900.0)) * _release(np, t, dur, rel)
    return a * env * tremolo * (body + tine)


def synth_bass(np, freq, vel, dur):
    rel = 0.08
    t = np.arange(int((dur + rel) * SR)) / SR
    a = (vel / 127.0) ** 1.2
    x = np.sin(2 * np.pi * freq * t) + 0.35 * np.exp(-t * 3.0) * np.sin(2 * np.pi * 2 * freq * t)
    x = np.tanh(1.5 * x) / np.tanh(1.5)
    env = np.minimum(1.0, t / 0.006) * np.exp(-t * 0.7) * _release(np, t, dur, rel)
    return a * env * x


def synth_drum(np, rng, pitch, vel):
    a = (vel / 127.0) ** 1.1
    if pitch in (35, 36):                                    # kick
        t = np.arange(int(0.45 * SR)) / SR
        freq = 45.0 + 75.0 * np.exp(-t * 30.0)
        return a * np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 7.0)
    if pitch in (38, 40):                                    # snare
        t = np.arange(int(0.25 * SR)) / SR
        noise = rng.uniform(-1, 1, t.size) * np.exp(-t * 20.0)
        tone = np.sin(2 * np.pi * 185.0 * t) * np.exp(-t * 30.0)
        return a * (0.55 * noise + 0.45 * tone)
    if pitch in (42, 44, 46):                                # hi-hat
        open_hat = pitch == 46
        t = np.arange(int((0.5 if open_hat else 0.09) * SR)) / SR
        noise = rng.uniform(-1, 1, t.size)
        bright = np.diff(np.diff(noise, prepend=0.0), prepend=0.0) * 0.25
        return 0.6 * a * bright * np.exp(-t * (7.0 if open_hat else 55.0))
    t = np.arange(int(0.06 * SR)) / SR                        # 그 밖의 타악기: 짧은 클릭
    return 0.5 * a * np.sin(2 * np.pi * 900.0 * t) * np.exp(-t * 80.0)


def render_builtin(mid_path: Path, wav_path: Path) -> None:
    np = _numpy()
    rng = np.random.default_rng(0)                            # 항상 같은 소리
    notes, end_time, programs = collect_notes(mido.MidiFile(mid_path))
    mix = np.zeros(int((end_time + 1.0) * SR))
    for ch, pitch, vel, start, end in notes:
        dur = max(0.02, end - start)
        if ch == 9:
            sig = 0.55 * synth_drum(np, rng, pitch, vel)
        elif 32 <= programs.get(ch, 0) <= 39:                 # GM 베이스 계열
            sig = 0.5 * synth_bass(np, _midi_to_hz(pitch), vel, dur)
        else:
            sig = 0.3 * synth_electric_piano(np, _midi_to_hz(pitch), vel, dur)
        i0 = int(start * SR)
        sig = sig[: max(0, mix.size - i0)]
        mix[i0:i0 + sig.size] += sig
    peak = float(np.max(np.abs(mix))) or 1.0
    pcm = (np.clip(mix / peak * 0.89, -1.0, 1.0) * 32767).astype("<i2")
    stereo = np.column_stack([pcm, pcm]).ravel()
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())


# -----------------------------------------------------------------------------
# 공용
# -----------------------------------------------------------------------------

def render(mid_path, wav_path, engine: str = "auto") -> str:
    """WAV를 만들고 사용한 엔진 이름을 돌려준다."""
    mid_path, wav_path = Path(mid_path), Path(wav_path)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    if engine in ("auto", "fluidsynth"):
        soundfont = find_soundfont()
        has_fluidsynth = shutil.which("fluidsynth") is not None
        if has_fluidsynth and soundfont:
            try:
                render_fluidsynth(mid_path, wav_path, soundfont)
                return f"fluidsynth · {soundfont.name}"
            except RuntimeError as err:
                if engine == "fluidsynth":
                    raise
                print(f"{err}\n→ 내장 신시사이저로 대신 렌더링합니다.", file=sys.stderr)
        elif engine == "fluidsynth":
            missing = "fluidsynth" if not has_fluidsynth else "SoundFont(.sf2) — SOUNDFONT 환경변수로 지정"
            raise SystemExit(f"fluidsynth 엔진을 쓸 수 없습니다: {missing} 없음")
    render_builtin(mid_path, wav_path)
    return "builtin synth"


def play(wav_path) -> None:
    wav_path = str(wav_path)
    if sys.platform == "darwin":
        subprocess.run(["afplay", wav_path], check=False)
    elif sys.platform.startswith("win"):
        import winsound
        winsound.PlaySound(wav_path, winsound.SND_FILENAME)
    elif shutil.which("aplay"):
        subprocess.run(["aplay", wav_path], check=False)
    else:
        print(f"재생 프로그램을 찾지 못했습니다. 직접 여세요: {wav_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="MIDI → WAV 미리듣기")
    ap.add_argument("midi", help="입력 .mid")
    ap.add_argument("-o", "--out", help="출력 .wav (기본: 입력과 같은 이름)")
    ap.add_argument("--engine", choices=["auto", "fluidsynth", "builtin"], default="auto")
    ap.add_argument("--play", action="store_true", help="렌더링 후 재생")
    args = ap.parse_args()
    mid_path = Path(args.midi)
    if not mid_path.is_file():
        raise SystemExit(f"MIDI 파일이 없습니다: {mid_path}")
    wav = Path(args.out) if args.out else mid_path.with_suffix(".wav")
    engine = render(mid_path, wav, args.engine)
    print(f"미리듣기: {wav} ({engine})")
    if args.play:
        play(wav)


if __name__ == "__main__":
    main()
