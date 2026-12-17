#!/usr/bin/env python3
"""
verify_midi.py — 생성된 MIDI 파일이 의도대로 저장됐는지 검사한다.

    python3 verify_midi.py                          # output/neosoul_loop.mid 검사
    python3 verify_midi.py path/to/file.mid

기준값(BPM, 트랙 이름, 코드 진행 등)은 neosoul_midi.py의 설정을 그대로 읽어 온다.
모든 검사를 통과하면 종료 코드 0, 하나라도 실패하면 1.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import mido

import neosoul_midi as cfg


class Report:
    def __init__(self) -> None:
        self.failed = 0
        self.warned = 0

    def check(self, ok: bool, message: str) -> bool:
        print(f"  [{'OK' if ok else 'FAIL'}] {message}")
        self.failed += 0 if ok else 1
        return ok

    def warn(self, message: str) -> None:
        print(f"  [WARN] {message}")
        self.warned += 1


def absolute(track):
    """(절대 틱, 메시지)를 차례로 돌려준다."""
    tick = 0
    for msg in track:
        tick += msg.time
        yield tick, msg


def track_name(track) -> str:
    for msg in track:
        if msg.type == "track_name":
            return msg.name
    return ""


def pair_notes(track, report: Report, label: str):
    """note_on/off를 짝지어 (음, 세기, 시작틱, 끝틱) 목록을 만든다. 겹침·짝 없는 음을 검사한다."""
    active: dict[tuple[int, int], tuple[int, int]] = {}
    notes, overlaps, orphans = [], 0, 0
    for tick, msg in absolute(track):
        if msg.type == "note_on" and msg.velocity > 0:
            key = (msg.channel, msg.note)
            if key in active:
                overlaps += 1
            active[key] = (tick, msg.velocity)
        elif msg.type in ("note_off", "note_on"):
            key = (msg.channel, msg.note)
            if key not in active:
                orphans += 1
                continue
            start, vel = active.pop(key)
            notes.append((msg.note, vel, start, tick))
    report.check(not active, f"{label}: 끝나지 않고 매달린 음 없음 (남은 음 {len(active)}개)")
    report.check(overlaps == 0, f"{label}: 같은 음이 겹쳐 시작되는 경우 없음 ({overlaps}건)")
    report.check(orphans == 0, f"{label}: 짝 없는 note_off 없음 ({orphans}건)")
    report.check(all(end > start for _, _, start, end in notes), f"{label}: 모든 음의 길이가 0보다 큼")
    return notes


def segment_at(segments, tick: int, lookahead_beats: float):
    """tick에 울리는 코드 구간. lookahead만큼 일찍 시작한 음(당김음)은 다음 구간으로 본다."""
    beat = tick / cfg.TPB + lookahead_beats
    index = 0
    for i, seg in enumerate(segments):
        if seg.start <= beat:
            index = i
    return index


def grid_deviation(notes) -> list[int]:
    """각 음 시작이 스트레이트 16분음표 격자에서 몇 틱 벗어났는지."""
    step = cfg.TPB // 4
    return [start - round(start / step) * step for _, _, start, _ in notes]


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Neo Soul 루프 MIDI 검증")
    ap.add_argument("midi", nargs="?", default=str(here / "output" / "neosoul_loop.mid"))
    args = ap.parse_args()
    path = Path(args.midi)
    if not path.is_file():
        print(f"파일이 없습니다: {path}\n먼저 python3 neosoul_midi.py 를 실행하세요.")
        return 1

    mid = mido.MidiFile(path)
    r = Report()
    end_tick = cfg.END_TICK
    segments = cfg.build_segments()

    print(f"\n== 파일: {path}")
    r.check(mid.type == 1, f"Standard MIDI File Type 1 (실제: Type {mid.type})")
    r.check(mid.ticks_per_beat == cfg.TPB, f"해상도 {cfg.TPB} ticks/beat (실제: {mid.ticks_per_beat})")
    expected_seconds = cfg.BARS * cfg.BEATS_PER_BAR * 60 / cfg.BPM
    r.check(abs(mid.length - expected_seconds) < 0.05,
            f"길이 {expected_seconds:.2f}초 = {cfg.BARS}마디 (실제: {mid.length:.2f}초)")

    print("\n== 트랙 구성")
    expected_names = [cfg.TRACK_NAMES[k] for k in ("conductor", "ep", "bass", "drums")]
    names = [track_name(t) for t in mid.tracks]
    r.check(names == expected_names, f"트랙 4개, 이름 {expected_names} (실제: {names})")
    if len(mid.tracks) != 4:
        print("\n트랙 수가 달라 나머지 검사를 건너뜁니다.")
        return 1
    conductor, ep, bass, drums = mid.tracks
    for track in mid.tracks:
        last = sum(msg.time for msg in track)
        r.check(last == end_tick, f"'{track_name(track)}' 끝 위치 = {cfg.BARS}마디 경계 {end_tick}틱 (실제: {last})")

    print("\n== 템포·박자·조성")
    metas = {msg.type: (tick, msg) for tick, msg in reversed(list(absolute(conductor))) if msg.is_meta}
    tempo = metas.get("set_tempo")
    r.check(tempo is not None and tempo[0] == 0, "템포 정보가 0틱에 있음")
    if tempo:
        bpm = mido.tempo2bpm(tempo[1].tempo)
        r.check(abs(bpm - cfg.BPM) < 0.01, f"BPM {cfg.BPM} (실제: {bpm:.3f})")
    ts = metas.get("time_signature")
    r.check(ts is not None and (ts[1].numerator, ts[1].denominator) == cfg.TIME_SIGNATURE,
            f"박자 {cfg.TIME_SIGNATURE[0]}/{cfg.TIME_SIGNATURE[1]}"
            + (f" (실제: {ts[1].numerator}/{ts[1].denominator})" if ts else " (없음)"))
    ks = metas.get("key_signature")
    r.check(ks is not None and ks[1].key == cfg.KEY_SIGNATURE, f"조성 {cfg.KEY_SIGNATURE}")
    markers = [msg.text for _, msg in absolute(conductor) if msg.type == "marker"]
    r.check(markers == [cfg.MARKERS[b] for b in sorted(cfg.MARKERS)], f"마커 {markers}")
    notes_in_conductor = sum(1 for m in conductor if m.type in ("note_on", "note_off"))
    r.check(notes_in_conductor == 0, "템포 트랙에는 음표가 없음")

    # ----- 악기 트랙 공통 검사 -----
    def channel_check(track, label, channel):
        chans = {m.channel for m in track if not m.is_meta and hasattr(m, "channel")}
        r.check(chans == {channel}, f"{label}: 모든 메시지가 채널 {channel + 1}번 (실제: {sorted(c + 1 for c in chans)})")

    def summary(label, notes):
        pitches = [n[0] for n in notes]
        vels = [n[1] for n in notes]
        dev = grid_deviation(notes)
        print(f"  · 음 {len(notes)}개 | 음역 {cfg.note_name(min(pitches))}~{cfg.note_name(max(pitches))} | "
              f"세기 {min(vels)}~{max(vels)} (평균 {sum(vels) / len(vels):.0f}) | "
              f"격자 대비 평균 {sum(dev) / len(dev):+.1f}틱, 최대 {max(abs(d) for d in dev)}틱")
        return dev

    print(f"\n== {cfg.TRACK_NAMES['ep']}")
    channel_check(ep, "EP", cfg.CHANNELS["ep"])
    ep_notes = pair_notes(ep, r, "EP")
    if ep_notes:
        ep_dev = summary("EP", ep_notes)
        r.check(all(cfg.EP_RANGE[0] <= n[0] <= cfg.EP_RANGE[1] for n in ep_notes),
                f"EP 음역이 {cfg.note_name(cfg.EP_RANGE[0])}~{cfg.note_name(cfg.EP_RANGE[1])} 안에 있음 (보컬 자리 확보)")
        r.check(max(n[1] for n in ep_notes) <= cfg.EP_MAX_VELOCITY, f"EP 세기가 {cfg.EP_MAX_VELOCITY} 이하 (부드러운 연주)")
        wrong = []
        for pitch, _, start, _ in ep_notes:
            seg = segments[segment_at(segments, start, lookahead_beats=0.6)]
            tones = {(seg.root + iv) % 12 for iv in cfg.VOICINGS[seg.quality]}
            if pitch % 12 not in tones:
                wrong.append(f"{cfg.note_name(pitch)}@{seg.symbol}")
        r.check(not wrong, f"EP의 모든 음이 해당 코드 구성음과 일치 (불일치 {len(wrong)}개 {wrong[:5]})")
        sizes = {}
        for pitch, _, start, _ in ep_notes:
            sizes.setdefault(segment_at(segments, start, 0.6), set()).add(pitch % 12)
        r.check(all(len(s) >= 3 for s in sizes.values()), "모든 코드가 3음 이상 보이싱 (7th·9th 텐션 포함)")
        if max(abs(d) for d in ep_dev) == 0:
            r.warn("EP 타이밍이 모두 격자 위에 있음 (--no-humanize로 만든 파일인가요?)")

    pedal = [(t, m.value) for t, m in absolute(ep) if m.type == "control_change" and m.control == 64]
    r.check(any(v >= 64 for _, v in pedal), f"서스테인 페달(CC64) 밟기 {sum(v >= 64 for _, v in pedal)}회")
    states = [v >= 64 for _, v in pedal]
    r.check(all(a != b for a, b in zip(states, states[1:])), "페달 밟기/떼기가 번갈아 나옴")
    r.check(bool(states) and not states[-1], "루프 끝에서 페달이 떼어져 있음")
    other_cc = [m for m in ep if m.type == "control_change" and m.control != 64]
    r.check(not other_cc, "CC64 외 다른 컨트롤 정보 없음 (볼륨·팬은 Logic에서 조절)")

    print(f"\n== {cfg.TRACK_NAMES['bass']}")
    channel_check(bass, "Bass", cfg.CHANNELS["bass"])
    bass_notes = pair_notes(bass, r, "Bass")
    if bass_notes:
        bass_dev = summary("Bass", bass_notes)
        wrong = []
        for pitch, _, start, _ in bass_notes:
            i = segment_at(segments, start, lookahead_beats=0.1)
            seg, nxt = segments[i], segments[(i + 1) % len(segments)]
            allowed = {(seg.root + cfg.BASS_TONES[t]) % 12 for t in cfg.BASS_TONES} | {(nxt.root - 1) % 12}
            if pitch % 12 not in allowed:
                wrong.append(f"{cfg.note_name(pitch)}@{seg.symbol}")
        r.check(not wrong, f"베이스 음이 코드 루트·5도·7도·접근음 중 하나 (불일치 {len(wrong)}개 {wrong[:5]})")
        downbeats = {round(s.start * cfg.TPB) for s in segments}
        roots_ok = all(
            any(abs(start - d) <= cfg.TPB // 8 and pitch % 12 == seg.root
                for pitch, _, start, _ in bass_notes)
            for d, seg in zip(sorted(downbeats), segments))
        r.check(roots_ok, "코드가 바뀔 때마다 베이스가 루트를 침")
        r.check(sum(bass_dev) / len(bass_dev) > 0, "베이스가 박자보다 살짝 뒤에 눕는 느낌 (평균 지연 > 0)")

    print(f"\n== {cfg.TRACK_NAMES['drums']}")
    channel_check(drums, "Drums", cfg.CHANNELS["drums"])
    drum_notes = pair_notes(drums, r, "Drums")
    if drum_notes:
        summary("Drums", drum_notes)
        used = {n[0] for n in drum_notes}
        r.check(used <= set(cfg.DRUM_NOTES.values()), f"GM 드럼 음만 사용 {sorted(used)}")
        for name, num in (("킥", 36), ("스네어", 38), ("하이햇", 42)):
            print(f"  · {name}({num}): {sum(1 for n in drum_notes if n[0] == num)}타")
        r.check(any(n[1] < 40 for n in drum_notes if n[0] == 38), "고스트 스네어(세기 40 미만) 포함")
        step = cfg.TPB // 4
        off16 = [s - round(s / step) * step for p, _, s, _ in drum_notes
                 if p == 42 and round(s / step) % 2 == 1]
        if off16:
            mean = sum(off16) / len(off16)
            expected = (cfg.SWING - 0.5) * 0.5 * cfg.TPB
            r.check(mean > expected * 0.5, f"16분 뒷박 하이햇에 스윙 적용 (평균 {mean:+.1f}틱, 설정값 {expected:+.1f}틱)")
        else:
            r.warn("16분 뒷박 하이햇이 없어 스윙을 확인할 수 없음")

    print("\n== 코드 진행 (EP에서 읽어 낸 음)")
    for i, seg in enumerate(segments):
        pcs = sorted({n[0] for n in ep_notes if segment_at(segments, n[2], 0.6) == i})
        print(f"  {seg.bar + 1:>2}마디 {seg.symbol:<8} {' '.join(cfg.note_name(p) for p in pcs)}")

    print(f"\n결과: 실패 {r.failed}개, 경고 {r.warned}개")
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())
