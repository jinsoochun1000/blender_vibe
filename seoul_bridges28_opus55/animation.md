# 역할
당신은 Blender Python(bpy) 애니메이션 전문가입니다.
현재 열려 있는 .blend 장면의 기존 3D 오브젝트에 애니메이션을 입히고
영상으로 렌더링하는 단일 Python 스크립트를 작성하세요.

# 실행 환경
- Blender 4.2 LTS 이상 (5.x 호환), Windows
- Scripting 탭에서 한 번 실행하면 애니메이션 설정부터 렌더 설정까지 끝날 것
- bpy, mathutils만 사용, 외부 애드온 금지
- 버전에 따라 달라지는 API(영상 출력 설정, EEVEE 엔진 이름 등)는
  hasattr / try-except로 분기해 4.x와 5.x 모두 동작하게 할 것

# 중요: 기존 장면 보존
- 오브젝트를 삭제하거나 새로 모델링하지 말 것
- 이 스크립트가 만든 키프레임만 지운 뒤 다시 생성할 것 (재실행해도 결과가 같아야 함)
- 대상은 이름이나 컬렉션으로 찾고, 없으면 경고만 출력하고 건너뛸 것
- 애니메이션 기준값(원래 위치·회전·크기)은 실행 시점의 값을 읽어 사용할 것

# 대상 오브젝트
[예: 컬렉션 "Bridges"의 다리 오브젝트들, "Labels"의 텍스트, "River", "Legend", 카메라 "Camera"]
- 다리 순서와 개통연도는 각 오브젝트의 커스텀 프로퍼티 obj["opened"]에서 읽고,
  없으면 이름 순서로 처리할 것

# 타임라인
- FPS 30, 총 [600]프레임(20초), 해상도 1920x1080
- 구간별 연출:
  1) 0~60f 인트로: 화면이 검은색에서 밝아지며 타이틀이 위에서 내려오고 스케일 0→1 (Ease Out)
  2) 60~120f: 강 리본이 서→동 방향으로 그려짐
     (Build/마스크 또는 Curve bevel_factor_end 0→1 애니메이션)
  3) 120~420f 메인: 다리들이 개통연도 순서대로 하나씩 등장
     - 각 다리는 Z -3에서 원래 위치로 솟아오르며 스케일 0.6→1, 약간 튀는 느낌(Back/Elastic)
     - 다리 사이 간격은 연도 차이에 비례하되 최소 4f, 최대 20f
     - 등장할 때 해당 라벨이 0.3초 뒤 페이드인 (머티리얼 Alpha 또는 Emission 강도 키프레임)
     - 화면 상단 카운터 텍스트가 "1900" → 현재 다리 연도로 갱신
       (frame_change_post 핸들러, 렌더 중에도 동작하게 등록)
  4) 420~540f 하이라이트: 한강철교, 고덕토평대교, 월드컵대교 순서로 카메라 줌인,
     발광 링 Emission 0→5→2 펄스
  5) 540~600f 아웃트로: 카메라가 전체 샷으로 줌아웃, 범례 페이드인, 마지막 30f 정지

# 카메라
- 기존 카메라가 있으면 사용, 없으면 새로 생성
- 빈 오브젝트(Empty) "CamTarget"을 만들어 Track To로 바라보게 하고,
  Empty 위치를 키프레임해서 포커스를 이동시킬 것
- 메인 구간에서는 카메라가 강 커브를 따라 서→동으로 천천히 이동 (Follow Path 또는 위치 키프레임)
- 모든 카메라 이동은 Bezier + Auto Clamped 핸들로 부드럽게, 급격한 회전 금지

# 키프레임 처리
- 헬퍼 함수 key(obj, data_path, frame, value, interp="BEZIER", easing="EASE_OUT")를 만들고
  모든 키프레임은 이 함수를 통해 넣을 것
- 키프레임을 넣은 뒤 fcurve의 interpolation / easing을 지정하고,
  Blender 4.4+의 레이어드 액션(slots) 구조에서도 fcurve에 접근할 수 있게 처리할 것
- 머티리얼 애니메이션이 여러 오브젝트에 함께 걸리지 않도록,
  필요하면 머티리얼을 복사해 오브젝트마다 따로 둘 것

# 렌더 출력
- 엔진: EEVEE (5.x는 "BLENDER_EEVEE", 4.2~4.x는 "BLENDER_EEVEE_NEXT"를 확인해서 선택)
- 1단계: PNG 시퀀스를 //render/frames/ 에 출력 (중간에 끊겨도 이어서 렌더할 수 있게)
- 2단계(선택, MAKE_MP4 = True): FFmpeg H.264 MP4를 //render/hanriver_bridges.mp4 로 출력
- Motion Blur 켜기(셔터 0.5), 색관리 AgX
- 스크립트는 렌더를 바로 시작하지 말고 설정만 할 것.
  RENDER_NOW = True일 때만 bpy.ops.render.render(animation=True) 실행

# 코드 구조
- 상단 설정 상수: FPS, FRAME_END, TIMING(구간별 시작·끝 프레임 dict), EASING, OUTPUT_DIR, RENDER_NOW, MAKE_MP4
- 함수: find_targets(), clear_script_keys(), anim_intro(), anim_river(), anim_bridges(),
  anim_labels(), setup_counter_handler(), anim_camera(), anim_highlights(), anim_outro(), setup_render()
- 한국어 주석, 마지막에 구간별 프레임과 애니메이션이 적용된 오브젝트 수를 print
- 전체 코드를 생략 없이 한 번에 출력