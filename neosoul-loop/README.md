# Neo Soul Loop — Logic Pro용 MIDI 생성기

Neo Soul / Jazzy Hip-hop 느낌의 16마디 루프를 MIDI로 만듭니다.
Logic Pro에서 트랙별로 바로 편집할 수 있는 **Standard MIDI File Type 1**을 출력합니다.

| 항목 | 값 |
|---|---|
| 템포 / 박자 / 조성 | 85 BPM · 4/4 · Db장조 |
| 길이 | 16마디 (약 45초), 8마디 진행 × 2, 마지막 마디는 턴어라운드 |
| 트랙 | Electric Piano · Bass · Drums (+ 템포 트랙) |
| 코드 | Gbmaj9 → Fm9 → Ebm9 → Ab13·Ab13b9 → Dbmaj9 → Bbm9 → Ebm11 → Ab9sus4·Ab13 |
| 그루브 | 16분음표 스윙 57%, 악기별로 박자보다 살짝 늦게 치기, 무작위 타이밍·세기 흔들림 (시드 고정) |
| 기타 | 루트 없는 7th·9th·11th·13th 보이싱과 보이스 리딩, 서스테인 페달(CC64), 당김음, 고스트 스네어, Logic 마커(A / A') |

## 파일

| 파일 | 역할 |
|---|---|
| `neosoul_midi.py` | 생성기. 맨 위 **설정** 구역에서 코드 진행·패턴·벨로시티·스윙을 바꿈 |
| `verify_midi.py` | 만든 MIDI가 설정대로 저장됐는지 30여 가지 항목 검사 |
| `preview.py` | WAV 미리듣기 (fluidsynth + SoundFont, 없으면 numpy 내장 신시사이저) |
| `requirements.txt` | `mido`(필수), `numpy`(미리듣기용) |

## Mac에서 설치

```bash
# 1) Python (없으면)
brew install python

# 2) 이 폴더에서 가상환경을 만들고 라이브러리 설치
cd neosoul-loop
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3) (선택) 실제 악기 소리로 미리 들으려면
brew install fluid-synth
#    GM SoundFont(.sf2, 예: FluidR3_GM.sf2)를 믿을 수 있는 곳에서 받아
#    ~/Library/Audio/Sounds/Banks/ 에 두거나 SOUNDFONT 환경변수로 지정
export SOUNDFONT=~/Library/Audio/Sounds/Banks/FluidR3_GM.sf2
```

## 실행

```bash
python3 neosoul_midi.py                   # → output/neosoul_loop.mid
python3 verify_midi.py                    # 검증 (실패 0개면 통과)
python3 neosoul_midi.py --preview --play  # → output/neosoul_loop.wav 만들고 재생
```

옵션:

| 옵션 | 설명 |
|---|---|
| `--seed 7` | 휴머나이즈 결과만 바꿈 (음과 코드는 같음) |
| `--no-swing` | 스윙 끄기 |
| `--no-humanize` | 마이크로 타이밍·세기 흔들림·코드 굴려 치기 끄기 |
| `--engine builtin` / `fluidsynth` | 미리듣기 엔진 지정 |
| `-o 경로.mid` | 출력 위치 |

## Logic Pro로 가져오기

1. 새 프로젝트를 만들고 `output/neosoul_loop.mid`를 트랙 영역으로 끌어다 놓거나 **File › Import › MIDI File…**로 가져옵니다.
2. 템포(85 BPM)와 마커를 함께 가져오도록 합니다. 빈 프로젝트에 끌어다 놓으면 보통 함께 들어옵니다.
3. 트랙마다 악기를 고릅니다.
   - Electric Piano → **Vintage Electric Piano** (Rhodes 계열)
   - Bass → **Studio Bass** 또는 **Retro Synth** 베이스
   - Drums → **Drum Kit Designer** 또는 **Drum Machine Designer**. GM 표준 음 번호(킥 36, 스네어 38, 하이햇 42/46)라 그대로 맞습니다.
4. 코드 진행과 리듬은 Piano Roll에서, 페달은 Piano Roll 아래의 오토메이션/MIDI 드로우에서 **Sustain(CC64)**로 편집합니다.

## 곡 바꾸기 (`neosoul_midi.py`의 설정 구역)

- **코드 진행**: `SECTION_A`와 `PROGRESSION`. 한 마디 = `(코드, 박, 피아노 패턴, 베이스 패턴)` 목록이고, 박의 합은 4여야 합니다.
- **새 코드 종류**: `VOICINGS`에 루트로부터의 반음 간격을 추가합니다. 예: `"m6": [3, 7, 9]`
- **피아노 리듬**: `EP_PATTERNS`. 시작 박이 음수면 앞 코드 끝에서 미리 치는 당김음입니다.
- **베이스**: `BASS_PATTERNS`. 음은 `R`(루트), `5`, `8`, `b7`, `app`(다음 코드로 반음 아래에서 접근) 중에서 고릅니다.
- **드럼**: `DRUM_PATTERNS`는 16칸 문자열입니다(`X`·`x`·`o`·`g`·`.`). 마디별 순서는 `DRUM_ORDER`에서 정합니다.
- **느낌**: `SWING`, `FEEL_OFFSET`(악기별로 늦게 치는 정도), `TIMING_JITTER`, `*_VELOCITY`
- **음역**: `EP_RANGE`. 보컬 자리를 위해 중음역(F3~G5)에 묶여 있습니다.

설정이 잘못되면(박 합이 4가 아님, 없는 패턴 이름 등) 생성기가 어느 마디가 문제인지 알려주고 멈춥니다.

## 미리듣기에 대해

- `fluidsynth`와 SoundFont가 있으면 GM 악기 샘플로 렌더링합니다.
- 없으면 numpy로 만든 간단한 FM 일렉 피아노, 베이스, 드럼으로 렌더링합니다. 그루브와 코드를 확인하는 용도이고, 최종 소리는 Logic 악기로 만드세요.
- 외부 프로그램은 셸을 거치지 않고 인자 목록으로 직접 실행합니다. 네트워크 접속은 하지 않습니다.
