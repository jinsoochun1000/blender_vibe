# 역할
당신은 Blender Python(bpy) 전문가이자 데이터 시각화 디자이너입니다.
아래 요구사항대로 "서울 한강 다리 3D 인포그래픽"을 생성하는
단일 Python 스크립트를 작성하세요.

# 실행 환경
- Blender 4.2 LTS 이상 (5.x 호환), Windows
- Scripting 탭에서 파일 하나로 실행하면 장면 전체가 생성될 것
- 외부 애드온·외부 파일 없이 bpy, mathutils만 사용
- 실행 시 기존 오브젝트를 모두 지우고 새로 생성 (재실행해도 결과가 같아야 함)

# 데이터 (서쪽 하류 → 동쪽 상류 순서, 서울 구간 28개)
스크립트 맨 위에 BRIDGES 리스트로 정의하고, 이후 모든 생성은 이 데이터를 기반으로 할 것.
필드: name, opened(개통연도), kind(road/rail/both), structure(girder/truss/arch/cable/suspension)

행주대교(1978, road, cable)
방화대교(2000, road, arch)
마곡대교(2007, rail, girder)
가양대교(2002, road, girder)
월드컵대교(2021, road, cable)
성산대교(1980, road, arch)
양화대교(1965, road, arch)
당산철교(1983, rail, truss)
서강대교(1980, road, arch)
마포대교(1970, road, girder)
원효대교(1981, road, girder)
한강철교(1900, rail, truss)
한강대교(1917, road, arch)
동작대교(1984, both, arch)
반포대교·잠수교(1982/1976, road, girder) ※ 2층 구조로 표현
한남대교(1969, road, girder)
동호대교(1985, both, truss)
성수대교(1979, road, truss)
영동대교(1973, road, truss)
청담대교(2001, both, girder) ※ 2층 구조(상부 도로, 하부 지하철)
잠실대교(1972, road, girder)
잠실철교(1979, both, truss)
올림픽대교(1990, road, cable) ※ 주탑 1개 강조
천호대교(1976, road, girder)
광진교(1936, road, girder)
구리암사대교(2014, road, arch)
고덕토평대교(2025, road, cable) ※ 주탑 2개
강동대교(1991, road, cable)
(연도·구조 형식은 검증이 필요하니 데이터만 쉽게 고칠 수 있게 분리할 것)

# 장면 구성
1. 한강
   - 서→동으로 완만하게 S자로 휘는 리본 형태 강 (Bezier 커브 + 두께, 길이 약 60 BU)
   - 반투명 청록 물 머티리얼 (Principled BSDF, Transmission 약간, 잔물결 Noise Bump)
   - 양쪽 강변은 연회색 저폴리 둔치, 북쪽에 "강북", 남쪽에 "강남" 3D 텍스트
2. 다리
   - 강 커브 위에 데이터 순서대로 등간격 배치, 커브 접선에 수직으로 회전
   - structure별 저폴리 프로시저럴 모델 함수 분리:
     girder=평평한 상판+교각, truss=격자 트러스, arch=아치 리브+행어,
     cable=주탑+부채꼴 케이블, suspension=주케이블 곡선
   - kind 색상: road=흰색/연회색, rail=주황, both=보라 계열
3. 인포그래픽 요소
   - 각 다리 위에 개통연도 비례 높이의 세로 막대 (오래된 다리일수록 높게 또는 연대별 색 그라디언트, 둘 중 하나를 상수로 선택)
   - 다리 이름 + 연도 3D 텍스트 라벨, 항상 카메라를 향하도록 Track To 컨스트레인트
   - 한글 폰트: bpy.data.fonts.load("C:/Windows/Fonts/malgunbd.ttf") (파일이 없으면 malgun.ttf로 대체)
   - 상단 타이틀 "서울 한강의 다리 28" + 부제 "1900 한강철교 → 2025 고덕토평대교"
   - 좌측 하단 범례: 색상(도로/철도/병용), 구조 형식 아이콘 5종
   - 하이라이트 3개(최초 한강철교, 최신 고덕토평대교, 최장 월드컵대교)에 발광 링 + 콜아웃 텍스트

# 카메라·조명·렌더
- Orthographic 아이소메트릭 카메라 (X 60°, Z 45° 근처), 강 전체가 화면에 맞게 ortho_scale 자동 계산
- 조명: Sun 1개(부드러운 그림자) + 연한 하늘색 World 배경
- 렌더: EEVEE(Next), 1920x1080, Filmic/AgX 색관리, 배경 그라디언트
- 선택 사항(ANIMATE = True일 때): 250프레임 동안 개통연도 순서대로 다리가 아래에서 솟아오르고, 카메라는 서→동으로 천천히 패닝

# 코드 품질
- 상단에 설정 상수 모음 (RIVER_LENGTH, BRIDGE_SPACING, COLORS, FONT_PATH, ANIMATE 등)
- 함수 단위로 분리: clear_scene(), make_materials(), build_river(), build_bridge(data, matrix),
  build_label(), build_legend(), setup_camera(), setup_render(), animate()
- 컬렉션 정리: River / Bridges / Labels / Legend / Camera_Light
- 한국어 주석, 예외 처리(폰트 누락 등), 마지막에 print로 생성 요약 출력
- 전체 코드를 한 번에 출력할 것 (생략 금지)