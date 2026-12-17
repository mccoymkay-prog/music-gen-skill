#!/usr/bin/env python3
"""
neosoul_midi.py — Neo Soul / Jazzy Hip-hop 16마디 루프 MIDI 생성기 (Logic Pro용)

트랙: 1) Electric Piano (Rhodes)  2) Bass  3) Drums
출력: Standard MIDI File Type 1 · 85 BPM · 4/4 · Db장조 · 16마디

사용법:
    python3 neosoul_midi.py                    # output/neosoul_loop.mid 생성
    python3 neosoul_midi.py --seed 7           # 같은 곡, 다른 휴머나이즈
    python3 neosoul_midi.py --no-swing         # 스윙 끄기
    python3 neosoul_midi.py --no-humanize      # 마이크로 타이밍·벨로시티 흔들림 끄기
    python3 neosoul_midi.py --preview --play   # WAV 미리듣기 생성 후 재생

곡을 바꾸려면 아래 "설정" 구역만 고치면 됩니다.
"""
from __future__ import annotations

import argparse
import random
from dataclasses import dataclass, replace
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo

# =============================================================================
# 설정 — 여기만 고치면 됩니다
# =============================================================================

BPM = 85
TIME_SIGNATURE = (4, 4)
KEY_SIGNATURE = "Db"   # Logic에 표시될 조성 (mido 표기: "C", "Am", "F#m", "Db" ...)
TPB = 480              # ticks per beat: 4분음표 1개 = 480틱
BARS = 16
BEATS_PER_BAR = 4
SEED = 42              # 같은 시드 → 항상 같은 결과

TRACK_NAMES = {
    "conductor": "Neo Soul Loop 85",
    "ep": "Electric Piano",
    "bass": "Bass",
    "drums": "Drums",
}
CHANNELS = {"ep": 0, "bass": 1, "drums": 9}   # 9 = GM 드럼 채널(사람이 세는 번호로 10번)
GM_PROGRAMS = {"ep": 4, "bass": 33}           # 4 = Electric Piano 1, 33 = Finger Bass

# --- 그루브 -------------------------------------------------------------------
SWING = 0.57   # 16분음표 스윙 비율. 0.50 = 스트레이트, 0.66 ≈ 셋잇단 느낌
# 악기별로 박자보다 얼마나 늦게(+) 또는 이르게(-) 칠지 (틱 단위, 480 = 4분음표)
FEEL_OFFSET = {
    "ep": 10, "bass": 16,
    "kick": 0, "snare": 12, "ghost": 8, "hat": -3, "open_hat": -3,
}
TIMING_JITTER = {"ep": 6, "bass": 5, "drums": 4}     # 무작위 타이밍 흔들림 최대치(틱)
VELOCITY_JITTER = {"ep": 5, "bass": 6, "drums": 6}   # 무작위 벨로시티 흔들림 최대치
EP_ROLL_TICKS = 9          # 코드를 아래 음부터 살짝 굴려 치는 간격(틱)
PEDAL_DOWN_DELAY = 30      # 코드를 친 뒤 페달을 다시 밟기까지(틱) — 레가토 페달링

# --- 벨로시티 -------------------------------------------------------------------
EP_VELOCITY = 56           # 일렉 피아노 기본 세기 (부드럽게)
EP_TOP_VOICE_BOOST = 4     # 맨 윗음을 살짝 강조
EP_MAX_VELOCITY = 80
BASS_VELOCITY = 74
BASS_MAX_VELOCITY = 96
DRUM_VELOCITY = {"X": 86, "x": 70, "o": 54, "g": 30}   # 드럼 패턴 문자 → 세기

# --- 음역 ----------------------------------------------------------------------
EP_RANGE = (53, 79)        # F3 ~ G5: 중음역에 모아 보컬 자리를 비워 둠
EP_CENTER = 64             # 보이싱이 머물 중심 음 (E4)
BASS_LOWEST_ROOT = 31      # 베이스 루트를 G1(31) ~ F#2(42) 사이에 둠

# --- 코드 보이싱 -----------------------------------------------------------------
# 루트로부터의 반음 간격. 루트는 베이스가 맡으므로 피아노는 루트 없이(rootless) 친다.
VOICINGS = {
    "maj7":  [4, 7, 11],
    "maj9":  [4, 7, 11, 14],       # 3 5 7 9
    "m7":    [3, 7, 10],
    "m9":    [3, 7, 10, 14],       # b3 5 b7 9
    "m11":   [3, 10, 14, 17],      # b3 b7 9 11
    "9":     [4, 10, 14],
    "13":    [4, 10, 14, 21],      # 3 b7 9 13
    "13b9":  [4, 10, 13, 21],      # 3 b7 b9 13
    "9sus4": [5, 10, 14],          # 4 b7 9
}

# --- 피아노 리듬 패턴 ----------------------------------------------------------------
# (코드 구간 안에서의 시작 박, 길이 박, 벨로시티 가감)
# 시작이 음수면 앞 구간 끝에서 미리 치는 당김음(anticipation)
EP_PATTERNS = {
    "hold":   [(0.0, 3.25, 0)],
    "late":   [(0.5, 3.0, -2)],
    "push":   [(-0.5, 2.25, 3), (2.75, 0.5, -12)],
    "breath": [(0.0, 1.5, 0), (2.5, 0.75, -10)],
    "hold2":  [(0.0, 1.4, 0)],
    "stab2":  [(0.0, 0.75, 0), (1.0, 0.4, -10)],
    "push2":  [(-0.5, 2.0, 2)],
}

# --- 베이스 리듬 패턴 ----------------------------------------------------------------
# (시작 박, 길이 박, 음, 벨로시티 가감)
# 음: "R" 루트 / "5" 5도 / "8" 옥타브 위 / "b7" 단7도 / "app" 다음 코드 루트로 반음 아래서 접근
BASS_TONES = {"R": 0, "5": 7, "8": 12, "b7": 10}
BASS_PATTERNS = {
    "root_walk": [(0.0, 1.5, "R", 0), (2.5, 0.5, "R", -14), (3.0, 0.6, "5", -8), (3.75, 0.25, "app", -12)],
    "root_5":    [(0.0, 2.25, "R", 0), (2.75, 1.0, "5", -10)],
    "root_oct":  [(0.0, 1.0, "R", 0), (1.75, 0.25, "8", -20), (2.5, 1.25, "R", -6)],
    "root2":     [(0.0, 1.5, "R", 0)],
    "approach2": [(0.0, 1.25, "R", 0), (1.75, 0.25, "app", -10)],
}

# --- 코드 진행 ------------------------------------------------------------------------
# 한 마디 = [(코드, 길이(박), 피아노 패턴, 베이스 패턴), ...]  — 한 마디의 길이 합은 4박
SECTION_A = [
    [("Gbmaj9", 4, "hold", "root_walk")],
    [("Fm9", 4, "late", "root_5")],
    [("Ebm9", 4, "push", "root_walk")],
    [("Ab13", 2, "hold2", "root2"), ("Ab13b9", 2, "stab2", "approach2")],
    [("Dbmaj9", 4, "push", "root_oct")],
    [("Bbm9", 4, "breath", "root_5")],
    [("Ebm11", 4, "hold", "root_walk")],
    [("Ab9sus4", 2, "hold2", "root2"), ("Ab13", 2, "push2", "approach2")],
]
# 뒤 8마디는 앞과 같고, 마지막 마디만 턴어라운드로 바꿔 루프 처음으로 자연스럽게 돌아간다
PROGRESSION = SECTION_A + SECTION_A[:7] + [
    [("Ebm9", 2, "stab2", "root2"), ("Ab13b9", 2, "push2", "approach2")],
]
MARKERS = {0: "A", 8: "A'"}   # 마디 번호(0부터) → Logic 마커 이름

# --- 드럼 ---------------------------------------------------------------------------
DRUM_NOTES = {"kick": 36, "snare": 38, "ghost": 38, "hat": 42, "open_hat": 46}
DRUM_LENGTHS = {"open_hat": 0.45}   # 박 단위, 나머지는 DRUM_DEFAULT_LENGTH
DRUM_DEFAULT_LENGTH = 0.2
# 한 줄 16칸 = 16분음표. 문자: X 강 / x 보통 / o 약 / g 고스트 / . 쉼
DRUM_PATTERNS = {
    "A": {
        "kick":  "x......o..x.....",
        "snare": "....x.......x...",
        "ghost": "......g......g..",
        "hat":   "x.o.x.o.x.o.x.o.",
    },
    "B": {
        "kick":  "x.....o...x..o..",
        "snare": "....x.......x...",
        "ghost": "..g...g.......g.",
        "hat":   "x.o.x.o.x.o.x.oo",
    },
    "FILL": {
        "kick":     "x......o..x.....",
        "snare":    "....x.......x.og",
        "ghost":    "......g...g.....",
        "hat":      "x.o.x.o.x.o.x...",
        "open_hat": "..............o.",
    },
}
DRUM_ORDER = ["A", "A", "A", "B", "A", "A", "A", "FILL",
              "A", "A", "A", "B", "A", "A", "B", "FILL"]

# =============================================================================
# 여기부터는 생성 로직 — 보통은 고칠 필요 없음
# =============================================================================

NOTE_NAMES = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6,
    "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}
PC_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
END_TICK = BARS * BEATS_PER_BAR * TPB


def note_name(pitch: int) -> str:
    return f"{PC_NAMES[pitch % 12]}{pitch // 12 - 1}"


@dataclass(frozen=True)
class Note:
    pitch: int
    channel: int
    velocity: int
    on: int     # 절대 틱
    off: int    # 절대 틱


@dataclass
class Segment:
    """코드 하나가 울리는 구간."""
    bar: int
    start: float      # 절대 박
    length: float
    symbol: str
    root: int         # 피치 클래스 0~11
    quality: str
    ep_pattern: str
    bass_pattern: str


def parse_chord(symbol: str) -> tuple[int, str]:
    root = symbol[:2] if len(symbol) > 1 and symbol[1] in "#b" else symbol[:1]
    quality = symbol[len(root):]
    if root not in NOTE_NAMES:
        raise ValueError(f"코드 '{symbol}': 루트 '{root}'를 알 수 없습니다")
    if quality not in VOICINGS:
        raise ValueError(f"코드 '{symbol}': 종류 '{quality}'가 VOICINGS에 없습니다")
    return NOTE_NAMES[root], quality


def build_segments() -> list[Segment]:
    """PROGRESSION을 검사하고 코드 구간 목록으로 펼친다."""
    if len(PROGRESSION) != BARS:
        raise ValueError(f"PROGRESSION은 {BARS}마디여야 합니다 (현재 {len(PROGRESSION)})")
    if len(DRUM_ORDER) != BARS:
        raise ValueError(f"DRUM_ORDER는 {BARS}개여야 합니다 (현재 {len(DRUM_ORDER)})")
    segments = []
    for bar, chords in enumerate(PROGRESSION):
        total = sum(c[1] for c in chords)
        if abs(total - BEATS_PER_BAR) > 1e-9:
            raise ValueError(f"{bar + 1}마디의 길이 합이 {total}박입니다 ({BEATS_PER_BAR}박이어야 함)")
        beat = float(bar * BEATS_PER_BAR)
        for symbol, length, ep_pat, bass_pat in chords:
            if ep_pat not in EP_PATTERNS:
                raise ValueError(f"{bar + 1}마디: 피아노 패턴 '{ep_pat}'가 EP_PATTERNS에 없습니다")
            if bass_pat not in BASS_PATTERNS:
                raise ValueError(f"{bar + 1}마디: 베이스 패턴 '{bass_pat}'가 BASS_PATTERNS에 없습니다")
            root, quality = parse_chord(symbol)
            segments.append(Segment(bar, beat, float(length), symbol, root, quality, ep_pat, bass_pat))
            beat += length
    return segments


class Groove:
    """스윙 + 마이크로 타이밍 + 벨로시티 휴머나이즈 (시드 고정 → 재현 가능)."""

    def __init__(self, seed: int, swing: bool = True, humanize: bool = True):
        self.rng = random.Random(seed)
        self.swing = swing
        self.humanize = humanize

    @staticmethod
    def swing_shift(beat: float) -> float:
        """16분음표 뒷박(홀수 칸)이면 SWING 비율만큼 뒤로 민다 (박 단위)."""
        pos = beat * 4
        if abs(pos - round(pos)) > 1e-6:
            return 0.0
        return (SWING - 0.5) * 0.5 if round(pos) % 2 else 0.0

    def tick(self, beat: float, feel: int = 0, jitter: int = 0) -> int:
        if self.swing:
            beat += self.swing_shift(beat)
        t = beat * TPB
        if self.humanize:
            t += feel + self.rng.uniform(-jitter, jitter)
        return max(0, round(t))

    def velocity(self, value: float, jitter: int, maximum: int = 127) -> int:
        if self.humanize:
            value += self.rng.randint(-jitter, jitter)
        return max(1, min(maximum, round(value)))


def realize_voicing(root_pc: int, intervals: list[int], prev: list[int] | None) -> list[int]:
    """EP_RANGE 안의 전위·옥타브 후보 중 앞 코드에서 가장 적게 움직이는 보이싱을 고른다."""
    lo, hi = EP_RANGE
    base = sorted(root_pc + iv for iv in intervals)
    candidates = []
    for inversion in range(len(base)):
        shape = sorted(p + 12 if k < inversion else p for k, p in enumerate(base))
        for octave in range(-1, 9):
            cand = [p + 12 * octave for p in shape]
            if cand[0] >= lo and cand[-1] <= hi:
                candidates.append(cand)
    if not candidates:
        raise ValueError(f"EP_RANGE {EP_RANGE} 안에 보이싱 {intervals}를 놓을 수 없습니다")

    def cost(c: list[int]) -> float:
        center = abs(sum(c) / len(c) - EP_CENTER)
        if prev is None:
            return center
        movement = sum(min(abs(p - q) for q in prev) for p in c)
        return movement + 0.5 * center

    return min(candidates, key=cost)


def make_electric_piano(segments: list[Segment], groove: Groove):
    ch = CHANNELS["ep"]
    notes: list[Note] = []
    onsets: list[int] = []
    voicings: list[list[int]] = []
    prev = None
    for seg in segments:
        voicing = realize_voicing(seg.root, VOICINGS[seg.quality], prev)
        prev = voicing
        voicings.append(voicing)
        first_onset = None
        for start, length, dv in EP_PATTERNS[seg.ep_pattern]:
            beat = max(0.0, seg.start + start)          # 첫 마디의 당김음은 0박으로
            end_beat = seg.start + start + length
            on = groove.tick(beat, FEEL_OFFSET["ep"], TIMING_JITTER["ep"])
            off = groove.tick(end_beat, FEEL_OFFSET["ep"], TIMING_JITTER["ep"])
            for i, pitch in enumerate(voicing):
                roll = i * EP_ROLL_TICKS if groove.humanize else 0
                vel = EP_VELOCITY + dv + (EP_TOP_VOICE_BOOST if i == len(voicing) - 1 else 0)
                notes.append(Note(pitch, ch, groove.velocity(vel, VELOCITY_JITTER["ep"], EP_MAX_VELOCITY),
                                  on + roll, max(off, on + roll + 1)))
            first_onset = on if first_onset is None else min(first_onset, on)
        onsets.append(first_onset)
    return notes, make_sustain_pedal(onsets), voicings


def make_sustain_pedal(onsets: list[int]) -> list[tuple[int, int, int]]:
    """코드가 바뀔 때마다 페달을 떼고(0) 조금 뒤 다시 밟는다(127). 반환: (틱, CC번호, 값)."""
    events = [(0, 64, 0)]
    last = 0
    pedal_down = False
    for t in sorted(set(onsets)):
        if pedal_down:
            up = max(t, last + 1)
            events.append((up, 64, 0))
            last, pedal_down = up, False
        down = max(t + PEDAL_DOWN_DELAY, last + 1)
        if down >= END_TICK - 1:
            break
        events.append((down, 64, 127))
        last, pedal_down = down, True
    if pedal_down:
        events.append((min(END_TICK, max(last + 1, END_TICK - 10)), 64, 0))
    return events


def bass_root(pc: int) -> int:
    return BASS_LOWEST_ROOT + (pc - BASS_LOWEST_ROOT) % 12


def make_bass(segments: list[Segment], groove: Groove) -> list[Note]:
    ch = CHANNELS["bass"]
    notes = []
    for i, seg in enumerate(segments):
        root = bass_root(seg.root)
        next_root = bass_root(segments[(i + 1) % len(segments)].root)   # 마지막은 루프 처음으로
        for start, length, tone, dv in BASS_PATTERNS[seg.bass_pattern]:
            pitch = next_root - 1 if tone == "app" else root + BASS_TONES[tone]
            beat = seg.start + start
            on = groove.tick(beat, FEEL_OFFSET["bass"], TIMING_JITTER["bass"])
            off = groove.tick(beat + length, FEEL_OFFSET["bass"], TIMING_JITTER["bass"])
            vel = groove.velocity(BASS_VELOCITY + dv, VELOCITY_JITTER["bass"], BASS_MAX_VELOCITY)
            notes.append(Note(pitch, ch, vel, on, max(off, on + 1)))
    return notes


def make_drums(groove: Groove) -> list[Note]:
    ch = CHANNELS["drums"]
    notes = []
    for bar, name in enumerate(DRUM_ORDER):
        if name not in DRUM_PATTERNS:
            raise ValueError(f"{bar + 1}마디: 드럼 패턴 '{name}'가 DRUM_PATTERNS에 없습니다")
        for part, steps in DRUM_PATTERNS[name].items():
            if len(steps) != 16:
                raise ValueError(f"드럼 패턴 {name}/{part}는 16칸이어야 합니다 (현재 {len(steps)})")
            for step, mark in enumerate(steps):
                if mark == ".":
                    continue
                beat = bar * BEATS_PER_BAR + step / 4
                on = groove.tick(beat, FEEL_OFFSET.get(part, 0), TIMING_JITTER["drums"])
                length = DRUM_LENGTHS.get(part, DRUM_DEFAULT_LENGTH)
                vel = groove.velocity(DRUM_VELOCITY[mark], VELOCITY_JITTER["drums"])
                notes.append(Note(DRUM_NOTES[part], ch, vel, on, on + round(length * TPB)))
    return notes


def finalize(notes: list[Note]) -> list[Note]:
    """루프 끝에서 자르고, 같은 음이 겹치지 않게 앞 음을 다음 음 시작에서 끊는다."""
    groups: dict[tuple[int, int], list[Note]] = {}
    for n in notes:
        if n.on < END_TICK:
            groups.setdefault((n.channel, n.pitch), []).append(n)
    out = []
    for group in groups.values():
        group.sort(key=lambda n: n.on)
        for i, n in enumerate(group):
            off = min(n.off, END_TICK)
            if i + 1 < len(group):
                off = min(off, group[i + 1].on)
            if off > n.on:
                out.append(replace(n, off=off))
    return sorted(out, key=lambda n: (n.on, n.pitch))


def write_track(mid: MidiFile, name: str, notes: list[Note], channel: int | None = None,
                program: int | None = None, ccs: list[tuple[int, int, int]] = ()) -> None:
    track = MidiTrack()
    mid.tracks.append(track)
    track.append(MetaMessage("track_name", name=name, time=0))
    if program is not None:
        track.append(Message("program_change", channel=channel, program=program, time=0))
    # (틱, 순서, 메시지): 같은 틱이면 note_off → CC → note_on 순서
    events = []
    for n in notes:
        events.append((n.on, 2, Message("note_on", channel=n.channel, note=n.pitch, velocity=n.velocity)))
        events.append((n.off, 0, Message("note_off", channel=n.channel, note=n.pitch, velocity=0)))
    for tick, control, value in ccs:
        events.append((tick, 1, Message("control_change", channel=channel, control=control, value=value)))
    events.sort(key=lambda e: (e[0], e[1]))
    prev = 0
    for tick, _, msg in events:
        track.append(msg.copy(time=tick - prev))
        prev = tick
    track.append(MetaMessage("end_of_track", time=max(0, END_TICK - prev)))


def write_conductor(mid: MidiFile) -> None:
    track = MidiTrack()
    mid.tracks.append(track)
    num, den = TIME_SIGNATURE
    track.append(MetaMessage("track_name", name=TRACK_NAMES["conductor"], time=0))
    track.append(MetaMessage("time_signature", numerator=num, denominator=den, time=0))
    track.append(MetaMessage("key_signature", key=KEY_SIGNATURE, time=0))
    track.append(MetaMessage("set_tempo", tempo=bpm2tempo(BPM), time=0))
    prev = 0
    for bar in sorted(MARKERS):
        tick = bar * BEATS_PER_BAR * TPB
        track.append(MetaMessage("marker", text=MARKERS[bar], time=tick - prev))
        prev = tick
    track.append(MetaMessage("end_of_track", time=END_TICK - prev))


def build_midi(seed: int = SEED, swing: bool = True, humanize: bool = True):
    segments = build_segments()
    groove = Groove(seed, swing=swing, humanize=humanize)
    ep_notes, pedal, voicings = make_electric_piano(segments, groove)
    bass_notes = make_bass(segments, groove)
    drum_notes = make_drums(groove)

    mid = MidiFile(type=1, ticks_per_beat=TPB)
    write_conductor(mid)
    write_track(mid, TRACK_NAMES["ep"], finalize(ep_notes), CHANNELS["ep"], GM_PROGRAMS["ep"], pedal)
    write_track(mid, TRACK_NAMES["bass"], finalize(bass_notes), CHANNELS["bass"], GM_PROGRAMS["bass"])
    write_track(mid, TRACK_NAMES["drums"], finalize(drum_notes), CHANNELS["drums"])
    return mid, segments, voicings


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Neo Soul 16마디 루프 MIDI 생성기 (Logic Pro용)")
    ap.add_argument("-o", "--out", default=str(here / "output" / "neosoul_loop.mid"), help="출력 .mid 경로")
    ap.add_argument("--seed", type=int, default=SEED, help="휴머나이즈 시드")
    ap.add_argument("--no-swing", action="store_true", help="스윙 끄기")
    ap.add_argument("--no-humanize", action="store_true", help="마이크로 타이밍·벨로시티 흔들림 끄기")
    ap.add_argument("--preview", action="store_true", help="같은 이름의 .wav 미리듣기 파일도 만들기")
    ap.add_argument("--engine", choices=["auto", "fluidsynth", "builtin"], default="auto",
                    help="미리듣기 엔진 (auto: fluidsynth+SoundFont가 있으면 사용, 없으면 내장 신시사이저)")
    ap.add_argument("--play", action="store_true", help="미리듣기를 만든 뒤 바로 재생 (--preview 포함)")
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    mid, segments, voicings = build_midi(args.seed, swing=not args.no_swing, humanize=not args.no_humanize)
    mid.save(out)

    print(f"저장: {out}")
    print(f"  {BPM} BPM · {TIME_SIGNATURE[0]}/{TIME_SIGNATURE[1]} · {KEY_SIGNATURE} · {BARS}마디 · "
          f"약 {mid.length:.1f}초 · 트랙 {len(mid.tracks)}개 (Type {mid.type})")
    print("  코드 진행:")
    for seg, voicing in zip(segments, voicings):
        print(f"    {seg.bar + 1:>2}마디 +{seg.start - seg.bar * BEATS_PER_BAR:.0f}박  "
              f"{seg.symbol:<8} {' '.join(note_name(p) for p in voicing)}")

    if args.preview or args.play:
        from preview import play, render   # numpy는 미리듣기에만 필요
        wav = out.with_suffix(".wav")
        engine = render(out, wav, args.engine)
        print(f"미리듣기: {wav} ({engine})")
        if args.play:
            play(wav)


if __name__ == "__main__":
    main()
