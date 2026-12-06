# 서울 한강 다리 28 — Blender 3D 인포그래픽 (개발자 가이드)

![서울 한강 다리 28 렌더 화면](seoul_bridges28_opus55/screenshot.png)

서울 구간 한강 다리 28개를 **3D 인포그래픽 장면**으로 만들고, 그 장면에 **20초짜리 애니메이션과 렌더 설정**을 입히는 Blender Python(bpy) 스크립트 모음입니다.

- 장면 생성: [hangang_bridges.py](seoul_bridges28_opus55/hangang_bridges.py)
- 애니메이션과 렌더: [animation.py](seoul_bridges28_opus55/animation.py)
- 각 스크립트를 만들 때 쓴 요구사항(프롬프트) 문서: [hangang_bridges.md](seoul_bridges28_opus55/hangang_bridges.md), [animation.md](seoul_bridges28_opus55/animation.md)

---

## 1. 폴더 구조

```
blender/                         ← Git 저장소 루트 (아직 커밋 없음)
├── README.md                    ← 이 문서
└── seoul_bridges28_opus55/
    ├── hangang_bridges.md       장면 생성 스크립트의 요구사항 명세 (프롬프트)
    ├── hangang_bridges.py       장면 생성 스크립트 (약 1,360줄)
    ├── animation.md             애니메이션 스크립트의 요구사항 명세 (프롬프트)
    └── animation.py             애니메이션·렌더 설정 스크립트 (약 900줄)
```

`.md` 파일은 사용자 문서가 아니라 **스크립트를 생성할 때 쓴 명세서**입니다. 요구사항을 바꾸려면 먼저 `.md`를 고치고, 코드를 그 명세에 맞추는 방식으로 관리하는 것을 권장합니다.

## 2. 실행 환경

| 항목 | 요구 사항 |
|---|---|
| Blender | 4.2 LTS 이상. 5.x와도 호환되도록 작성됨 |
| OS | Windows (한글 폰트 경로 `C:/Windows/Fonts/malgun*.ttf`를 기본값으로 씀) |
| 의존성 | Blender 내장 모듈(`bpy`, `bmesh`, `mathutils`, `bpy_extras`)만 씀. 애드온·외부 파일 없음 |
| 렌더 엔진 | EEVEE (4.x는 `BLENDER_EEVEE_NEXT`, 5.x는 `BLENDER_EEVEE`를 자동으로 고름) |

macOS나 Linux에서는 `FONT_PATH`, `FONT_FALLBACK`을 한글 폰트 경로로 바꿔야 합니다. 폰트를 찾지 못하면 기본 폰트로 대체되고, 이때 한글은 깨집니다.

## 3. 빠른 시작

1. Blender를 열고 **새 파일**을 만듭니다. `hangang_bridges.py`는 파일 안의 모든 오브젝트를 지우므로 기존 작업 파일에서 실행하면 안 됩니다.
2. **Scripting** 탭에서 `hangang_bridges.py`를 열고 **Run Script**를 누릅니다. 장면이 만들어지고 System Console에 생성 요약이 출력됩니다.
3. `.blend` 파일을 **저장**합니다. 렌더 출력 경로 `//render/`는 이 파일 위치를 기준으로 합니다.
4. 같은 Scripting 탭에서 `animation.py`를 열고 **Run Script**를 누릅니다. 키프레임과 렌더 설정이 적용됩니다.
5. 렌더는 `Render > Render Animation`으로 직접 시작하거나, `RENDER_NOW = True`로 바꿔 다시 실행합니다.

> 콘솔 출력(`print`)은 Windows에서 `Window > Toggle System Console`을 켜야 볼 수 있습니다.

두 스크립트 모두 **여러 번 실행해도 결과가 같도록**(멱등) 만들어져 있습니다.

## 4. 전체 파이프라인

```
 hangang_bridges.py                         animation.py
 ──────────────────                         ────────────
 BRIDGES 데이터                              (저장된 .blend 장면)
      │                                           │
 clear_scene()  ← 장면 전체 삭제               clear_script_keys()  ← 자기 키프레임만 삭제
      │                                           │
 강·둔치 → 다리 28개 → 막대·라벨               find_targets()  ← 컬렉션·이름으로 대상 찾기
 → 하이라이트 → 카메라·조명 → 타이틀·범례          │
      │                                     구간별 anim_*()  → 렌더 설정
 컬렉션 5개로 정리된 장면 ─────────────────▶    (PNG 시퀀스 → 선택적으로 MP4)
```

두 스크립트는 import로 연결되지 않습니다. 오직 **컬렉션 이름과 오브젝트 이름 규칙**으로 이어집니다(7장 참고).

---

## 5. `hangang_bridges.py` — 장면 생성

### 5.1 데이터 (`BRIDGES`)

파일 맨 위의 `BRIDGES` 리스트가 장면 전체를 결정합니다. **리스트 순서가 곧 서쪽(하류)에서 동쪽(상류)으로 놓이는 배치 순서**입니다.

| 필드 | 필수 | 설명 |
|---|---|---|
| `name` | ✔ | 다리 이름. 오브젝트 이름(`Bridge_<name>` 등)에도 쓰임 |
| `opened` | ✔ | 개통연도(int). 막대 높이, 연대 색, 애니메이션 순서에 쓰임 |
| `kind` | ✔ | `road` / `rail` / `both`. 다리 주재의 색을 정함 |
| `structure` | ✔ | `girder` / `truss` / `arch` / `cable` / `suspension`. 모르는 값이면 경고를 출력하고 `girder`로 대체 |
| `decks` |  | `2`이면 2층 구조 (반포대교·잠수교, 청담대교) |
| `lower_z` |  | 하부 상판 높이. 기본값 `DECK_Z - 0.30` |
| `towers` |  | 사장교 주탑 수. `1`이면 높은 A형 주탑으로 강조 |
| `spans` |  | 경간 수. 없으면 길이에 따라 자동 계산 |
| `year_label` |  | 라벨에 표시할 연도 문자열 (예: `"1982 / 1976"`) |

`LONGEST_BRIDGE`는 "최장 교량" 하이라이트에 쓸 다리 이름입니다. "최초"와 "최신" 하이라이트는 `opened` 값으로 자동 계산됩니다.

> ⚠️ 개통연도, 구조 형식, '최장 교량' 여부는 **검증되지 않은 데이터**입니다. 데이터만 고치면 장면 전체가 따라 바뀌도록 분리되어 있으니, 공개 전에 출처를 확인해 수정하세요.

### 5.2 주요 설정 상수

| 그룹 | 상수 | 역할 |
|---|---|---|
| 강·지형 | `RIVER_LENGTH`, `RIVER_WIDTH`, `RIVER_AMPLITUDE`, `RIVER_CTRL_POINTS` | 강의 길이(60 BU), 폭, S자 진폭, 베지어 제어점 수 |
| 다리 | `BRIDGE_SPACING` | 곡선 길이 기준 다리 간격. `None`이거나 너무 크면 자동으로 계산 |
| 다리 | `DECK_Z`, `DECK_W`, `TRUSS_H`, `ARCH_H`, `TOWER_H*` | 부재 치수 |
| 막대 | `BAR_MODE` | `"ERA"`이면 연대 그라디언트 색, `"AGE"`이면 kind 색. 두 모드 모두 오래된 다리일수록 막대가 높음 |
| 라벨 | `LABEL_STAGGER` | 라벨을 북쪽과 남쪽 강변에 번갈아 놓아 겹침을 줄임 |
| 색상 | `COLORS`, `ERA_STOPS` | 선형 RGB 색상표, 연대별 그라디언트 정지점 |
| 카메라 | `CAMERA_ROT_DEG`, `FRAME_MARGIN` | 아이소메트릭 각도 (60°, 0°, 45°), 화면 여백 |
| 렌더 | `RES_X/Y`, `RENDER_SAMPLES`, `COLOR_LOOK` | 1920x1080, EEVEE 샘플 수, AgX 룩 |
| 애니메이션 | `ANIMATE`, `FRAME_END`, `ANIM_*` | 간단한 내장 애니메이션 (250프레임). 기본값은 `False` |
| 기타 | `RANDOM_SEED` | 둔치 지형 지터의 시드. 고정되어 있어 결과가 항상 같음 |

### 5.3 코드 구성 (섹션 번호는 소스 주석과 같음)

| 섹션 | 주요 함수·클래스 | 내용 |
|---|---|---|
| 3. 유틸리티 | `era_color`, `bar_height`, `MeshBuilder` | `MeshBuilder`는 bmesh에 박스·보·원기둥·토러스를 누적하고, 면마다 재질 슬롯을 지정해 오브젝트 하나로 만듦 |
| 4. 초기화 | `clear_scene`, `make_collections`, `load_font` | 장면 삭제, 컬렉션 생성, 폰트 로드 (맑은 고딕 Bold → 맑은 고딕 → 기본 폰트 순) |
| 5. 재질 | `principled_mat`, `unlit_mat`, `water_mat`, `bar_mat` | `bar_mat`는 Object Info의 `obj.color`를 읽으므로 재질 1개로 막대마다 다른 색을 냄 |
| 6. 강 | `build_river`, `RiverPath`, `build_banks` | 사인 곡선 → 베지어(에르미트 변환) → 직사각형 Bevel Object로 리본을 만듦. `RiverPath`는 호 길이 기준 샘플링을 담당 |
| 7. 다리 | `geo_girder/truss/arch/cable/suspension`, `STRUCTURE_BUILDERS` | 구조 형식별 저폴리 모델. 로컬 좌표는 **Y = 다리 방향(남→북), X = 강 흐름, Z = 위** |
| 8. 인포그래픽 | `build_bar`, `build_label`, `build_highlight` | 연도 막대, Track To 라벨, 발광 링과 콜아웃 |
| 9. 카메라·조명 | `bridge_frames`, `setup_camera`, `setup_lighting`, `build_backdrop` | 등간격 배치 행렬 계산, 장면 전체가 들어오는 `ortho_scale` 자동 계산, 카메라에 붙인 그라디언트 배경 평면 |
| 10. 타이틀·범례 | `attach_to_camera`, `build_titles`, `build_legend` | 카메라 자식으로 붙여 화면에 고정되는 UI. 범례의 구조 아이콘은 실제 다리 생성 함수를 축소해 재사용 |
| 11. 렌더 | `setup_render` | 엔진, 해상도, AgX 또는 Filmic, 룩 (버전별 이름 차이를 try로 처리) |
| 12. 애니메이션 | `animate` | `ANIMATE = True`일 때만 실행. 연도순으로 솟아오르는 다리와 선형 카메라 패닝 |
| 13. 메인 | `main` | 위 단계를 순서대로 호출하고 요약을 출력 |

재질 슬롯 규약은 다음과 같습니다: `M_MAIN=0`(kind 색), `M_CONC=1`(콘크리트), `M_STEEL=2`(강재), `M_SUB=3`(하부 상판. `both`이면 철도 색).

### 5.4 생성되는 장면 구조

| 컬렉션 | 주요 오브젝트 |
|---|---|
| `River` | `HanRiver`(베벨 커브), `RiverProfile`(숨겨진 단면), `Bank_North/South`, `Riverbed`, `Land_강북/강남` |
| `Bridges` | `Bridge_<이름>`(Empty 루트) → 자식 `Mesh_<이름>`, `Bar_<이름>`, `Ring_<이름>`(하이라이트만) |
| `Labels` | `Label_<이름>`, `Callout_<이름>`, `Leader_<이름>`, `Title`, `Subtitle`, `Footnote` |
| `Legend` | `Legend_Panel`, `Legend_Swatch_*`, `Legend_Era_*`, `Legend_Icon_*`, `Legend_*` 텍스트 |
| `Camera_Light` | `IsoCamera`(Orthographic), `Sun`, `Backdrop` |

다리 하나는 **Empty 루트와 자식 메시**로 구성됩니다. 위치와 회전은 루트에만 있으므로 애니메이션도 루트에 넣으면 됩니다.

### 5.5 확장 방법

- **다리 추가·수정**: `BRIDGES`에 항목을 넣으면 끝입니다. 순서는 반드시 서→동을 지키세요. 간격은 자동으로 조정됩니다.
- **새 구조 형식 추가**: `geo_<형식>(mb, data, L)` 함수를 만들고 `STRUCTURE_BUILDERS`와 `STRUCTURE_NAMES`(범례용)에 등록합니다. 범례 아이콘은 자동으로 생깁니다.
- **색 변경**: `COLORS`와 `ERA_STOPS`의 값은 sRGB가 아니라 **선형 RGB**입니다.

---

## 6. `animation.py` — 애니메이션과 렌더 설정

이미 열려 있는 장면을 **삭제하거나 다시 모델링하지 않고** 키프레임만 추가합니다. 새로 만드는 오브젝트는 `CamTarget`(Empty)과, 없을 때만 만드는 `YearCounter` 텍스트와 카메라뿐입니다.

### 6.1 타임라인 (30fps, 0~600f, 20초)

| 구간 | 프레임 | 함수 | 연출 |
|---|---|---|---|
| intro | 0–60 | `anim_intro` | World와 조명 세기가 0에서 원래 값으로 올라감. 타이틀이 위에서 내려오며 스케일 0→1 |
| river | 60–120 | `anim_river` | 강 커브의 `bevel_factor_end`를 0→1로 바꿔 강이 그려짐. 메시 오브젝트는 페이드인 |
| main | 120–420 | `anim_bridges`, `anim_labels`, `setup_counter_handler`, `anim_camera` | 다리가 연도순으로 Z −3에서 솟아오르며 스케일 0.6→1(BACK 이징). 0.3초 뒤 라벨 페이드인, 연도 카운터 갱신, 카메라 서→동 패닝 |
| highlight | 420–540 | `anim_highlights` | 한강철교 → 고덕토평대교 → 월드컵대교 순서로 줌인. 발광 링 Emission 0→5→2 |
| outro | 540–600 | `anim_outro` | 전체 샷으로 줌아웃, 범례 페이드인, 마지막 30f 정지 |

다리 사이 등장 간격은 `연도 차 × GAP_PER_YEAR`를 `GAP_MIN`~`GAP_MAX`(4~20f)로 자른 값입니다. 간격의 합이 메인 구간보다 길면 전체를 비율대로 줄입니다.

### 6.2 핵심 설계

**키프레임 레지스트리 (재실행해도 결과가 같은 이유)**
- 모든 키는 `key(ref, data_path, frame, value, interp, easing)`를 거칩니다. 용도별 단축 함수는 `ekey(..., style)`이고, style은 `EASING`에 정의된 move, pop, drop, fade, step입니다.
- 키를 처음 넣기 전에 속성의 **원래 값**을 `_registry`에 기록합니다. 실행이 끝나면 이 기록을 씬 커스텀 프로퍼티 `_hanriver_anim_registry`에 JSON으로 저장합니다.
- 다시 실행하면 `clear_script_keys()`가 레지스트리에 있는 fcurve만 지우고 값을 원래대로 돌린 다음 처음부터 다시 만듭니다.
- 참조는 `("OBJECT"|"CURVE"|"LIGHT"|"CAMERA"|"MATNT"|"WORLDNT", 이름)` 튜플로 저장되므로 세션이 바뀌어도 다시 찾을 수 있습니다.

**버전 호환**
- `fcurve_collections()`: 4.4+/5.x의 레이어드 액션(슬롯, channelbag)과 4.2~4.3의 레거시 `action.fcurves`를 모두 처리합니다.
- 엔진 이름, `image_settings.media_type`(5.x), `sequence_editor.strips`/`sequences`, 모션 블러 속성 위치의 차이는 `hasattr`과 `try`로 분기합니다.

**대상 탐색 (`find_targets`)**
- 다리: `Bridges` 컬렉션의 최상위 오브젝트입니다. `obj["opened"]`가 있으면 연도순으로 정렬하고, 연도가 없는 부속 오브젝트는 가장 가까운 다리에 붙입니다. 아무 오브젝트에도 `opened`가 없으면 **이름순**으로 처리합니다.
- 타이틀: 이름에 `TITLE_KEYS`(title, subtitle, …)가 들어간 텍스트 오브젝트입니다.
- 발광 링: `Highlights` 컬렉션, 또는 이름에 `RING_KEYS`(ring, glow, …)가 들어간 오브젝트입니다.
- 라벨: 커스텀 프로퍼티 `o["bridge"]`가 있으면 그 다리에 연결하고, 없으면 가장 가까운 다리에 연결합니다.

**기타**
- `ensure_unique_materials()`: 공유 머티리얼을 오브젝트별로 복사해서 Alpha나 Emission 애니메이션이 다른 오브젝트로 번지지 않게 합니다.
- `fade_in()`: Principled BSDF의 Alpha를 애니메이션합니다. Principled가 없으면(Emission 전용 재질) 스케일 팝으로 대체합니다.
- `scale_safe()`: 원점이 형상 중심에서 `SCALE_SAFE_DIST`보다 멀면 스케일 애니메이션을 건너뜁니다. 원점 기준으로 스케일하면 오브젝트가 엉뚱한 곳으로 날아가기 때문입니다.
- `CamRig`: 카메라에 Track To 컨스트레인트(`HR_TrackTo`)를 걸고, 카메라와 `CamTarget`을 **같은 오프셋으로 함께 이동**시켜 회전이 바뀌지 않게 합니다. 줌은 `ortho_scale`(투시 카메라면 `lens`)로 조절합니다.
- 연도 카운터: `YearCounter` 텍스트를 카메라 자식으로 화면 상단에 붙이고, `frame_change_pre` 핸들러(`@persistent`)가 `body`를 바꿉니다. 렌더 중 안전을 위해 `use_lock_interface = True`를 켭니다.

### 6.3 설정 상수

| 상수 | 기본값 | 설명 |
|---|---|---|
| `TIMING`, `EASING` | 위 표 참고 | 구간 프레임, 용도별 보간·이징 |
| `COLL_*`, `CAMERA_NAME`, `HIGHLIGHT_KEYS` | `Bridges` 등 | 장면에 맞춰 바꾸는 대상 이름 |
| `RISE_DEPTH`, `RISE_FRAMES`, `START_SCALE` | 3.0, 18, 0.6 | 다리가 솟아오르는 연출 |
| `MAIN_ZOOM`, `HL_ZOOM`, `PAN_POINTS` | 0.75, 0.32, 5 | 카메라 줌과 패닝 경유점 수 |
| `WEST_EAST_AXIS`, `RIVER_REVERSE` | 0(X), False | 서→동 축, 강 커브가 그려진 방향 |
| `OUTPUT_DIR` | `//render/` | `.blend`가 저장되지 않았으면 `~/hanriver_render`로 바뀜 |
| `RENDER_NOW` | False | True이면 설정 직후 PNG 시퀀스 렌더를 시작 |
| `MAKE_MP4` | False | True이면 PNG를 시퀀서에 올린 `HanRiver_MP4` 씬을 만듦. `RENDER_NOW`와 함께 켜면 인코딩까지 진행 |

### 6.4 렌더 출력

1. **PNG 시퀀스**: `//render/frames/frame_####.png`. `use_overwrite=False`와 `use_placeholder=True`로 설정되어 있어, 중간에 끊겨도 다시 렌더하면 이어서 진행합니다.
2. **MP4 (선택)**: `//render/hanriver_bridges.mp4` (H.264). PNG에 이미 AgX가 적용되어 있으므로, 인코딩 씬은 색관리를 `Standard`로 두어 두 번 적용되지 않게 합니다. PNG가 다 렌더된 **뒤에** `MAKE_MP4 = True`로 다시 실행해야 합니다.

모션 블러는 셔터 0.5로 켜지고, 해상도는 1920x1080, 색관리는 AgX입니다.

---

## 7. 두 스크립트를 함께 쓸 때 알아둘 점 (알려진 이슈)

코드를 분석하면서 확인한 연동 문제입니다. 수정할 때 우선 검토하세요.

1. **다리가 연도순으로 나오지 않습니다.** `animation.py`는 `obj["opened"]`로 순서를 정하는데, `hangang_bridges.py`의 `build_bridge()`는 이 커스텀 프로퍼티를 넣지 않습니다. 그래서 현재는 이름순으로 등장하고, 연도 카운터도 만들어지지 않습니다. 해결 방법은 `build_bridge()`에 다음 두 줄을 넣는 것입니다.
   ```python
   root["opened"] = data["opened"]
   root["name"] = data["name"]
   ```
2. **`ANIMATE`는 `False`로 두세요.** `hangang_bridges.py`의 내장 애니메이션 키는 `animation.py` 레지스트리에 기록되지 않아 지워지지 않으므로, 두 애니메이션이 섞입니다. 프레임 범위도 다릅니다(내장 1–250, animation.py 0–600).
3. **`RiverProfile`이 보이게 될 수 있습니다.** 이 숨겨진 베벨 단면 커브도 `River` 컬렉션에 들어 있어서 `anim_river()`의 `fade_in → reveal()` 대상이 됩니다. 그 결과 60f부터 `hide_render=False`로 키가 잡힙니다. `anim_river`에서 `hide_render`인 오브젝트를 제외하는 처리가 필요합니다.
4. **발광 링은 다리와 함께 나타납니다.** 링은 다리 루트의 자식이라 `anim_bridges()`의 `reveal()`이 다리 등장 프레임에 함께 보이게 합니다. 하이라이트 구간에서는 Emission 펄스만 적용됩니다.
5. **카운터 핸들러는 파일을 다시 열면 사라집니다.** `@persistent`는 같은 Blender 세션 안에서 파일을 다시 불러올 때만 유지됩니다. Blender를 다시 시작했다면 렌더 전에 `animation.py`를 한 번 더 실행하세요. 명세(`animation.md`)에는 `frame_change_post`로 적혀 있지만, 코드는 같은 프레임 렌더에 텍스트가 반영되도록 `frame_change_pre`를 씁니다.
6. **`hangang_bridges.py`는 파일 전체를 지웁니다.** 모든 오브젝트, 컬렉션, 사용자가 없는 데이터 블록이 삭제됩니다. 반드시 새 파일이나 전용 파일에서 실행하세요.
7. **사용자 키가 함께 지워질 수 있습니다.** `animation.py`가 다루는 속성(location, scale, hide_render 등)에 사용자가 직접 넣은 키프레임이 있었다면, 다시 실행할 때 같이 지워집니다.

## 8. 개발과 디버깅 팁

- **외부 에디터에서 실행**: Blender 텍스트 에디터에서 `exec(open(r"<경로>\hangang_bridges.py", encoding="utf-8").read())`를 실행하거나, 아래처럼 커맨드라인으로 실행할 수 있습니다.
  ```powershell
  blender --background --python seoul_bridges28_opus55\hangang_bridges.py
  blender scene.blend --background --python seoul_bridges28_opus55\animation.py
  ```
  두 번째 명령에서 렌더까지 하려면 `RENDER_NOW = True`로 바꾸세요. 백그라운드 실행에서는 스크립트가 변경한 장면이 저장되지 않으므로, 필요하면 `bpy.ops.wm.save_mainfile()`을 추가합니다.
- **멱등성 확인**: 같은 스크립트를 두 번 실행한 뒤 콘솔 요약(오브젝트 수, 키프레임 수)이 같은지 비교합니다.
- **버전 호환 확인**: 버전별로 갈리는 API(`use_nodes`, 엔진 이름, 액션 슬롯, 시퀀서)를 건드렸다면 4.2 LTS와 최신 5.x에서 모두 실행해 봅니다.
- **코딩 규칙**: 주석과 로그는 한국어로 씁니다. 경고는 `[경고]`, 정보는 `[안내]` 접두사를 붙여 출력하고, 예외가 나도 가능한 한 다음 단계로 진행합니다. 설정값은 파일 상단 상수에 모읍니다.

## 9. 저장소 상태

- `main` 브랜치에 아직 커밋이 없고, `seoul_bridges28_opus55/`는 추적되지 않는 상태입니다.
- 렌더 결과물(`render/`)과 `.blend1` 백업 파일은 `.gitignore`에 넣는 것을 권장합니다.
