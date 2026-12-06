# -*- coding: utf-8 -*-
"""
서울 한강 다리 3D 인포그래픽 생성 스크립트
------------------------------------------------
- 대상: Blender 4.2 LTS 이상 (5.x 호환), Windows
- 사용법: Scripting 탭에서 이 파일을 열고 [Run Script] 실행
- 의존성: bpy, bmesh, mathutils (Blender 내장) 외 없음
- 실행할 때마다 기존 장면을 모두 지우고 똑같은 결과를 다시 생성한다 (난수 시드 고정).
"""

import bpy
import bmesh
import math
import os
import random
import bisect
from mathutils import Vector, Matrix, Euler
from mathutils.geometry import interpolate_bezier


# =============================================================================
# 1. 데이터  (서쪽 하류 → 동쪽 상류, 서울 구간 28개)
#    ※ 개통연도·구조 형식은 검증이 필요하다. 이 리스트만 고치면 장면 전체가 따라 바뀐다.
#    필수 필드 : name, opened(개통연도), kind(road/rail/both),
#               structure(girder/truss/arch/cable/suspension)
#    선택 필드 : decks(2=2층 구조), lower_z(하부 상판 높이), towers(사장교 주탑 수),
#               spans(경간 수), year_label(라벨에 표시할 연도 문자열)
# =============================================================================
BRIDGES = [
    dict(name="행주대교",       opened=1978, kind="road", structure="cable"),
    dict(name="방화대교",       opened=2000, kind="road", structure="arch"),
    dict(name="마곡대교",       opened=2007, kind="rail", structure="girder"),
    dict(name="가양대교",       opened=2002, kind="road", structure="girder"),
    dict(name="월드컵대교",     opened=2021, kind="road", structure="cable"),
    dict(name="성산대교",       opened=1980, kind="road", structure="arch"),
    dict(name="양화대교",       opened=1965, kind="road", structure="arch"),
    dict(name="당산철교",       opened=1983, kind="rail", structure="truss"),
    dict(name="서강대교",       opened=1980, kind="road", structure="arch"),
    dict(name="마포대교",       opened=1970, kind="road", structure="girder"),
    dict(name="원효대교",       opened=1981, kind="road", structure="girder"),
    dict(name="한강철교",       opened=1900, kind="rail", structure="truss"),
    dict(name="한강대교",       opened=1917, kind="road", structure="arch"),
    dict(name="동작대교",       opened=1984, kind="both", structure="arch"),
    dict(name="반포대교·잠수교", opened=1982, kind="road", structure="girder",
         decks=2, lower_z=0.16, year_label="1982 / 1976"),          # 상부 반포대교, 하부 잠수교
    dict(name="한남대교",       opened=1969, kind="road", structure="girder"),
    dict(name="동호대교",       opened=1985, kind="both", structure="truss"),
    dict(name="성수대교",       opened=1979, kind="road", structure="truss"),
    dict(name="영동대교",       opened=1973, kind="road", structure="truss"),
    dict(name="청담대교",       opened=2001, kind="both", structure="girder",
         decks=2),                                                   # 상부 도로, 하부 지하철
    dict(name="잠실대교",       opened=1972, kind="road", structure="girder"),
    dict(name="잠실철교",       opened=1979, kind="both", structure="truss"),
    dict(name="올림픽대교",     opened=1990, kind="road", structure="cable", towers=1),
    dict(name="천호대교",       opened=1976, kind="road", structure="girder"),
    dict(name="광진교",         opened=1936, kind="road", structure="girder"),
    dict(name="구리암사대교",   opened=2014, kind="road", structure="arch"),
    dict(name="고덕토평대교",   opened=2025, kind="road", structure="cable", towers=2),
    dict(name="강동대교",       opened=1991, kind="road", structure="cable"),
]

# 하이라이트 (발광 링 + 콜아웃). "최초/최신"은 데이터에서 자동 계산, "최장"은 지정값.
# ※ '최장 교량' 여부도 검증 필요 – LONGEST_BRIDGE 이름만 바꾸면 된다.
LONGEST_BRIDGE = "월드컵대교"


# =============================================================================
# 2. 설정 상수
# =============================================================================
# --- 강 / 지형 ---
RIVER_LENGTH      = 60.0     # 강 길이 (BU, 서→동 X축)
RIVER_WIDTH       = 5.0      # 강 폭
RIVER_DEPTH       = 0.30     # 물 리본 두께
RIVER_AMPLITUDE   = 4.0      # S자 굽이 진폭
RIVER_CTRL_POINTS = 9        # 베지어 제어점 수
BANK_WIDTH        = 4.0      # 둔치(강변) 최소 폭
BANK_Z            = 0.12     # 둔치 높이
RIVERBED_Z        = -0.35    # 강바닥(받침판 윗면) 높이
SLAB_BOTTOM_Z     = -1.2     # 디오라마 받침판 바닥

# --- 다리 ---
BRIDGE_SPACING    = 2.15     # 다리 간격(강 곡선 길이 기준). None 이면 자동
BRIDGE_OVERHANG   = 0.9      # 다리가 강변 위로 걸치는 길이
BRIDGE_LENGTH     = RIVER_WIDTH + 2 * BRIDGE_OVERHANG
DECK_Z            = 0.55     # 상판 윗면 높이
DECK_W            = 0.42     # 상판 폭
DECK_T            = 0.07     # 상판 두께
TRUSS_H           = 0.38     # 트러스 높이
ARCH_H            = 0.62     # 아치 높이
TOWER_H           = 1.45     # 사장교/현수교 주탑 높이(상판 위)
TOWER_H_SINGLE    = 2.1      # 주탑 1개(강조)일 때 높이

# --- 인포그래픽 막대 ---
# BAR_MODE (둘 중 하나 선택)
#   "AGE"  : 오래된 다리일수록 높은 막대, 색은 다리 종류(kind) 색
#   "ERA"  : 높이는 동일 규칙(오래될수록 높음) + 연대별 색 그라디언트
BAR_MODE          = "ERA"
BAR_MIN_H         = 0.5
BAR_MAX_H         = 4.6
BAR_SIZE          = 0.30
LABEL_SIZE        = 0.46
LABEL_STAGGER     = True     # True: 라벨을 북/남 강변에 번갈아 배치해 겹침 방지
CALLOUT_SIZE      = 0.62

# --- 색상 (선형 RGB) ---
COLORS = {
    "road":       (0.90, 0.91, 0.93, 1.0),   # 도로: 흰색/연회색
    "rail":       (0.95, 0.38, 0.05, 1.0),   # 철도: 주황
    "both":       (0.45, 0.22, 0.78, 1.0),   # 병용: 보라
    "concrete":   (0.52, 0.53, 0.55, 1.0),
    "steel":      (0.18, 0.20, 0.24, 1.0),
    "bank":       (0.78, 0.79, 0.79, 1.0),   # 둔치: 연회색
    "slab":       (0.55, 0.58, 0.62, 1.0),   # 받침판 옆면
    "riverbed":   (0.20, 0.32, 0.36, 1.0),
    "water":      (0.03, 0.42, 0.45, 1.0),   # 청록 물
    "text":       (0.03, 0.05, 0.10, 1.0),
    "text_soft":  (0.18, 0.24, 0.32, 1.0),
    "land_text":  (0.28, 0.33, 0.40, 1.0),
    "accent":     (1.00, 0.62, 0.08, 1.0),   # 하이라이트(발광 금색)
    "panel":      (1.00, 1.00, 1.00, 1.0),
    "icon":       (0.22, 0.30, 0.42, 1.0),
    "sky_top":    (0.42, 0.66, 0.92, 1.0),
    "sky_bottom": (0.93, 0.96, 1.00, 1.0),
    "sky_light":  (0.62, 0.78, 0.95, 1.0),
}
# 연대별 그라디언트 정지점 (연도, 색)
ERA_STOPS = [
    (1900, (0.55, 0.08, 0.10)),
    (1940, (0.90, 0.30, 0.08)),
    (1970, (0.98, 0.72, 0.10)),
    (1990, (0.30, 0.72, 0.40)),
    (2010, (0.10, 0.55, 0.85)),
    (2025, (0.25, 0.25, 0.85)),
]

# --- 폰트 ---
FONT_PATH         = "C:/Windows/Fonts/malgunbd.ttf"
FONT_FALLBACK     = "C:/Windows/Fonts/malgun.ttf"

# --- 카메라 / 조명 / 렌더 ---
CAMERA_ROT_DEG    = (60.0, 0.0, 45.0)   # 아이소메트릭 (X 60°, Z 45°)
CAMERA_DISTANCE   = 120.0
FRAME_MARGIN      = 1.05                # 화면 여백 배율
SUN_ROT_DEG       = (50.0, 0.0, -40.0)
SUN_ENERGY        = 3.5
SUN_ANGLE_DEG     = 8.0                 # 클수록 그림자가 부드러움
WORLD_STRENGTH    = 0.9
RES_X, RES_Y      = 1920, 1080
RENDER_SAMPLES    = 64
COLOR_LOOK        = "Medium High Contrast"   # AgX 룩 (없으면 None)

# --- 애니메이션 ---
ANIMATE           = False
FRAME_END         = 250
ANIM_START        = 10                  # 첫 다리가 솟기 시작하는 프레임
ANIM_RISE_END     = 220                 # 마지막 다리가 솟기 시작하는 프레임 한계
ANIM_RISE_FRAMES  = 22                  # 다리 하나가 솟아오르는 데 걸리는 프레임
ANIM_ZOOM         = 0.62                # 애니메이션 시 화면 확대(ortho_scale 배율)

RANDOM_SEED       = 20251205
COLLECTION_NAMES  = ["River", "Bridges", "Labels", "Legend", "Camera_Light"]

# 구조 형식 한글 이름 (범례용)
STRUCTURE_NAMES = {
    "girder": "거더교", "truss": "트러스교", "arch": "아치교",
    "cable": "사장교", "suspension": "현수교",
}
KIND_NAMES = {"road": "도로", "rail": "철도", "both": "도로·철도 병용"}

# 메시 내 재질 슬롯 번호
M_MAIN, M_CONC, M_STEEL, M_SUB = 0, 1, 2, 3


# =============================================================================
# 3. 유틸리티
# =============================================================================
def era_color(year):
    """연도 → 연대별 그라디언트 색 (선형 보간)"""
    if year <= ERA_STOPS[0][0]:
        return ERA_STOPS[0][1]
    for (y0, c0), (y1, c1) in zip(ERA_STOPS, ERA_STOPS[1:]):
        if year <= y1:
            t = (year - y0) / (y1 - y0)
            return tuple(a + (b - a) * t for a, b in zip(c0, c1))
    return ERA_STOPS[-1][1]


def year_range():
    years = [b["opened"] for b in BRIDGES]
    return min(years), max(years)


def bar_height(year):
    """개통연도 비례 막대 높이 (오래될수록 높게)"""
    y_min, y_max = year_range()
    t = (y_max - year) / max(1, (y_max - y_min))
    return BAR_MIN_H + (BAR_MAX_H - BAR_MIN_H) * t


def no_shadow(obj):
    """그림자를 드리우지 않게 (텍스트·UI·물 등)"""
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False


def link(obj, col):
    col.objects.link(obj)
    return obj


class MeshBuilder:
    """bmesh 로 저폴리 부재(박스, 보, 원기둥, 토러스)를 하나의 메시에 누적"""

    def __init__(self):
        self.bm = bmesh.new()

    def _tag(self, verts, mat):
        faces = set()
        for v in verts:
            faces.update(v.link_faces)
        for f in faces:
            f.material_index = mat

    def box(self, center, size, mat=M_MAIN):
        m = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)
        self._tag(res["verts"], mat)

    def beam(self, p1, p2, thick, mat=M_MAIN):
        """두 점을 잇는 정사각 단면 보"""
        p1, p2 = Vector(p1), Vector(p2)
        d = p2 - p1
        length = d.length
        if length < 1e-6:
            return
        rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
        m = Matrix.Translation((p1 + p2) * 0.5) @ rot @ Matrix.Diagonal((thick, thick, length, 1.0))
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m)
        self._tag(res["verts"], mat)

    def polyline(self, pts, thick, mat=M_MAIN):
        for a, b in zip(pts, pts[1:]):
            self.beam(a, b, thick, mat)

    def cylinder(self, center, radius, height, mat=M_CONC, segments=8):
        m = Matrix.Translation(Vector(center))
        res = bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=segments,
                                    radius1=radius, radius2=radius, depth=height, matrix=m)
        self._tag(res["verts"], mat)

    def torus(self, center, major, minor, mat=M_MAIN, seg=56, mseg=8):
        cx, cy, cz = center
        rings = []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            ring = []
            for j in range(mseg):
                b = 2 * math.pi * j / mseg
                d = major + minor * math.cos(b)
                ring.append(self.bm.verts.new((cx + d * math.cos(a), cy + d * math.sin(a),
                                               cz + minor * math.sin(b))))
            rings.append(ring)
        for i in range(seg):
            for j in range(mseg):
                i1, j1 = (i + 1) % seg, (j + 1) % mseg
                f = self.bm.faces.new((rings[i][j], rings[i1][j], rings[i1][j1], rings[i][j1]))
                f.material_index = mat
                f.smooth = True

    def to_object(self, name, materials, collection):
        mesh = bpy.data.meshes.new(name)
        self.bm.normal_update()
        self.bm.to_mesh(mesh)
        self.bm.free()
        for m in materials:
            mesh.materials.append(m)
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        return obj


# =============================================================================
# 4. 장면 초기화 / 컬렉션
# =============================================================================
def clear_scene():
    """기존 오브젝트·컬렉션·고아 데이터를 모두 삭제 (재실행 시 동일 결과 보장)"""
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    def _remove_children(col):
        for child in list(col.children):
            _remove_children(child)
            bpy.data.collections.remove(child)
    _remove_children(scene.collection)
    for col in list(bpy.data.collections):
        if col.users == 0:
            bpy.data.collections.remove(col)

    # 사용자 없는 데이터 블록 정리 (폰트는 check_existing 으로 재사용하므로 유지)
    for datablocks in (bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                       bpy.data.lights, bpy.data.cameras, bpy.data.actions,
                       bpy.data.worlds):
        for block in list(datablocks):
            if block.users == 0:
                datablocks.remove(block)


def make_collections():
    scene = bpy.context.scene
    cols = {}
    for name in COLLECTION_NAMES:
        col = bpy.data.collections.new(name)
        scene.collection.children.link(col)
        cols[name] = col
    return cols


def load_font():
    """맑은 고딕 Bold → 맑은 고딕 → Blender 기본 폰트 순으로 시도"""
    for path in (FONT_PATH, FONT_FALLBACK):
        if os.path.exists(path):
            try:
                return bpy.data.fonts.load(path, check_existing=True), path
            except (RuntimeError, OSError) as exc:
                print(f"[경고] 폰트 로드 실패: {path} ({exc})")
    print("[경고] 한글 폰트를 찾지 못했습니다. 기본 폰트를 사용하므로 한글이 깨질 수 있습니다.")
    return None, "Blender 기본 폰트(한글 미지원)"


# =============================================================================
# 5. 재질
# =============================================================================
def _set_input(node, names, value):
    """버전별로 다른 소켓 이름을 순서대로 시도"""
    for n in names:
        sock = node.inputs.get(n)
        if sock is not None:
            sock.default_value = value
            return sock
    return None


def _set_blended(mat):
    if hasattr(mat, "surface_render_method"):      # EEVEE Next (4.2+)
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "blend_method"):                # 구버전 EEVEE
        try:
            mat.blend_method = "BLEND"
        except TypeError:
            pass


def _new_material(name):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):   # 5.x 에서는 항상 노드 사용 (속성 사용 중단)
        mat.use_nodes = True
    return mat


def _principled(mat):
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    return mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")


def principled_mat(name, color, rough=0.55, metallic=0.0, emit=0.0, alpha=1.0):
    mat = _new_material(name)
    bsdf = _principled(mat)
    _set_input(bsdf, ["Base Color"], color)
    _set_input(bsdf, ["Roughness"], rough)
    _set_input(bsdf, ["Metallic"], metallic)
    if emit > 0:
        _set_input(bsdf, ["Emission Color", "Emission"], color)
        _set_input(bsdf, ["Emission Strength"], emit)
    if alpha < 1.0:
        _set_input(bsdf, ["Alpha"], alpha)
        _set_blended(mat)
    mat.diffuse_color = color
    return mat


def unlit_mat(name, color, strength=1.0, alpha=1.0):
    """조명과 무관한 평면 색(UI·텍스트·발광용) – Emission 셰이더"""
    mat = _new_material(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    if alpha < 1.0:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        _set_blended(mat)
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = color
    return mat


def water_mat():
    """반투명 청록 물: Transmission 약간 + Noise Bump 잔물결"""
    mat = principled_mat("M_Water", COLORS["water"], rough=0.08, alpha=0.82)
    nt = mat.node_tree
    bsdf = _principled(mat)
    _set_input(bsdf, ["Transmission Weight", "Transmission"], 0.25)
    _set_input(bsdf, ["IOR"], 1.33)
    _set_input(bsdf, ["Coat Weight"], 0.3)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 2.5, 1.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.2
    _set_input(noise, ["Detail"], 4.0)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.05
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def bar_mat():
    """막대용: Object Info 의 오브젝트 색(obj.color)을 사용 → 재질 1개로 막대마다 다른 색"""
    mat = principled_mat("M_Bar", (1, 1, 1, 1), rough=0.4)
    nt = mat.node_tree
    bsdf = _principled(mat)
    info = nt.nodes.new("ShaderNodeObjectInfo")
    nt.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    emit_sock = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    if emit_sock is not None:
        nt.links.new(info.outputs["Color"], emit_sock)
        _set_input(bsdf, ["Emission Strength"], 0.08)
    return mat


def make_materials():
    m = {}
    for k in ("road", "rail", "both"):
        m[k] = principled_mat(f"M_Kind_{k}", COLORS[k], rough=0.45)
    m["concrete"] = principled_mat("M_Concrete", COLORS["concrete"], rough=0.8)
    m["steel"] = principled_mat("M_Steel", COLORS["steel"], rough=0.35, metallic=0.6)
    m["bank"] = principled_mat("M_Bank", COLORS["bank"], rough=0.9)
    m["slab"] = principled_mat("M_Slab", COLORS["slab"], rough=0.9)
    m["riverbed"] = principled_mat("M_Riverbed", COLORS["riverbed"], rough=0.9)
    m["water"] = water_mat()
    m["bar"] = bar_mat()
    m["icon"] = principled_mat("M_Icon", COLORS["icon"], rough=0.5)
    m["land_text"] = principled_mat("M_LandText", COLORS["land_text"], rough=0.7)
    m["text"] = unlit_mat("M_Text", COLORS["text"])
    m["text_soft"] = unlit_mat("M_TextSoft", COLORS["text_soft"])
    m["glow"] = unlit_mat("M_Glow", COLORS["accent"], strength=6.0)
    m["callout"] = unlit_mat("M_Callout", (0.75, 0.35, 0.0, 1.0), strength=1.0)
    m["panel"] = unlit_mat("M_Panel", COLORS["panel"], strength=1.6, alpha=0.78)
    return m


# =============================================================================
# 6. 강 (Bezier 커브 + 두께)
# =============================================================================
def river_y(x):
    """서→동 완만한 S자: 한 주기 사인"""
    return RIVER_AMPLITUDE * math.sin(2 * math.pi * (x + RIVER_LENGTH / 2) / RIVER_LENGTH)


def river_dy(x):
    return RIVER_AMPLITUDE * 2 * math.pi / RIVER_LENGTH * math.cos(
        2 * math.pi * (x + RIVER_LENGTH / 2) / RIVER_LENGTH)


class RiverPath:
    """베지어 커브를 촘촘히 샘플링한 폴리라인 – 호 길이 기반 등간격 배치용"""

    def __init__(self, pts):
        self.pts = pts
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + (b - a).length)
        self.length = self.cum[-1]

    def at(self, s):
        """호 길이 s 위치의 (점, 단위 접선, 북쪽 법선)"""
        s = max(0.0, min(self.length, s))
        i = max(1, min(len(self.pts) - 1, bisect.bisect_left(self.cum, s)))
        a, b = self.pts[i - 1], self.pts[i]
        seg = self.cum[i] - self.cum[i - 1]
        t = 0.0 if seg == 0 else (s - self.cum[i - 1]) / seg
        p = a.lerp(b, t)
        tan = (b - a).normalized()
        nrm = Vector((-tan.y, tan.x, 0.0))          # 진행 방향(동쪽) 기준 왼쪽 = 북쪽
        return p, tan, nrm


def slab_extent():
    """디오라마 받침판 반폭(Y)"""
    return RIVER_AMPLITUDE + RIVER_WIDTH / 2 + BANK_WIDTH


def build_river(cols, mats):
    col = cols["River"]
    half_l = RIVER_LENGTH / 2

    # --- 베지어 제어점 + 핸들(에르미트 → 베지어 변환으로 정확히 계산) ---
    n = RIVER_CTRL_POINTS
    xs = [-half_l + RIVER_LENGTH * i / (n - 1) for i in range(n)]
    h = RIVER_LENGTH / (n - 1)
    knots = [Vector((x, river_y(x), 0.0)) for x in xs]
    derivs = [Vector((1.0, river_dy(x), 0.0)) * (h / 3.0) for x in xs]

    curve = bpy.data.curves.new("RiverCurve", "CURVE")
    curve.dimensions = "3D"
    curve.twist_mode = "Z_UP"
    curve.resolution_u = 24
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(n - 1)
    for bp, k, d in zip(spline.bezier_points, knots, derivs):
        bp.co = k
        bp.handle_left_type = bp.handle_right_type = "FREE"
        bp.handle_left = k - d
        bp.handle_right = k + d

    # --- 두께: 직사각형 단면(Bevel Object) → 납작한 리본 ---
    prof = bpy.data.curves.new("RiverProfile", "CURVE")
    prof.dimensions = "2D"
    ps = prof.splines.new("POLY")
    ps.points.add(3)
    hw = RIVER_WIDTH / 2
    for pt, (px, py) in zip(ps.points, [(-hw, -RIVER_DEPTH), (hw, -RIVER_DEPTH), (hw, 0.0), (-hw, 0.0)]):
        pt.co = (px, py, 0.0, 1.0)
    ps.use_cyclic_u = True
    prof_obj = link(bpy.data.objects.new("RiverProfile", prof), col)
    prof_obj.hide_viewport = prof_obj.hide_render = True

    if hasattr(curve, "bevel_mode"):
        curve.bevel_mode = "OBJECT"
    curve.bevel_object = prof_obj
    curve.use_fill_caps = True
    river = link(bpy.data.objects.new("HanRiver", curve), col)
    river.data.materials.append(mats["water"])
    no_shadow(river)

    # --- 정확한 베지어 평가로 경로 샘플링 ---
    pts = []
    for i in range(n - 1):
        seg = interpolate_bezier(knots[i], knots[i] + derivs[i], knots[i + 1] - derivs[i + 1],
                                 knots[i + 1], 64)
        pts.extend(seg if i == 0 else seg[1:])
    path = RiverPath(pts)

    build_banks(col, mats, path)
    build_land_labels(col, mats, path)
    return path


def build_banks(col, mats, path):
    """저폴리 둔치 + 받침판(디오라마 베이스)"""
    rng = random.Random(RANDOM_SEED)
    hw = RIVER_WIDTH / 2
    ymax = slab_extent()
    half_l = RIVER_LENGTH / 2
    cols_n = 42
    # (강 중심선에서의 거리, 높이, 지터) – 바깥 두 줄은 받침판 가장자리에 고정
    rows = [(hw - 0.35, -0.30, 0.0), (hw + 0.20, BANK_Z, 0.0), (hw + 1.3, BANK_Z, 0.06),
            (hw + 2.6, BANK_Z + 0.22, 0.12)]

    for side, name in ((1, "Bank_North"), (-1, "Bank_South")):
        bm = bmesh.new()
        grid = []
        for j in range(cols_n + 1):
            p, tan, nrm = path.at(path.length * j / cols_n)
            col_verts = []
            for dist, z, jit in rows:
                q = p + nrm * (side * dist)
                q.x = max(-half_l, min(half_l, q.x))
                q.z = z + rng.uniform(0, jit)
                col_verts.append(bm.verts.new(q))
            x = max(-half_l, min(half_l, p.x + nrm.x * side * (hw + 3.5)))
            col_verts.append(bm.verts.new((x, side * ymax, BANK_Z + 0.3 + rng.uniform(0, 0.1))))
            col_verts.append(bm.verts.new((x, side * ymax, SLAB_BOTTOM_Z)))   # 옆면(스커트)
            grid.append(col_verts)
        nrow = len(grid[0])
        for j in range(cols_n):
            for i in range(nrow - 1):
                quad = [grid[j][i], grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1]]
                if side < 0:
                    quad.reverse()
                f = bm.faces.new(quad)
                f.material_index = 0 if i < nrow - 2 else 1
        # 양 끝 단면 막기
        for j, flip in ((0, side > 0), (cols_n, side < 0)):
            for i in range(nrow - 2):
                a, b = grid[j][i], grid[j][i + 1]
                a2 = bm.verts.new((a.co.x, a.co.y, SLAB_BOTTOM_Z))
                b2 = bm.verts.new((b.co.x, b.co.y, SLAB_BOTTOM_Z))
                quad = [a, b, b2, a2]
                if flip:
                    quad.reverse()
                bm.faces.new(quad).material_index = 1
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mats["bank"])
        mesh.materials.append(mats["slab"])
        link(bpy.data.objects.new(name, mesh), col)

    # 강바닥 받침판
    mb = MeshBuilder()
    mb.box((0, 0, (RIVERBED_Z + SLAB_BOTTOM_Z) / 2),
           (RIVER_LENGTH, 2 * ymax - 0.05, RIVERBED_Z - SLAB_BOTTOM_Z), 0)
    mb.to_object("Riverbed", [mats["riverbed"]], col)


def build_land_labels(col, mats, path):
    """북쪽 '강북', 남쪽 '강남' – 지면에 눕힌 3D 텍스트"""
    font = FONT[0]
    # (글자, X 위치 비율, 북/남, 강변→받침판 가장자리 사이 위치 비율)
    for body, x_rel, side, t in (("강북", 0.12, 1, 0.72), ("강남", -0.25, -1, 0.5)):
        x = x_rel * RIVER_LENGTH
        edge = river_y(x) + side * RIVER_WIDTH / 2
        y = edge + (side * slab_extent() - edge) * t
        cu = bpy.data.curves.new(f"Land_{body}", "FONT")
        cu.body = body
        if font:
            cu.font = font
        cu.size = 2.4
        cu.extrude = 0.08
        cu.align_x, cu.align_y = "CENTER", "CENTER"
        cu.materials.append(mats["land_text"])
        obj = link(bpy.data.objects.new(f"Land_{body}", cu), col)
        obj.location = (x, y, BANK_Z + 0.4)
        obj.rotation_euler = (0, 0, math.radians(CAMERA_ROT_DEG[2]))


# =============================================================================
# 7. 다리 (구조 형식별 프로시저럴 모델) – 로컬 좌표: Y=다리 방향(남→북), X=강 흐름, Z=위
# =============================================================================
def _span_joints(L, spans):
    return [-L / 2 + L * i / spans for i in range(spans + 1)]


def _deck(mb, L, z_top=DECK_Z, mat=M_MAIN, railing=True):
    mb.box((0, 0, z_top - DECK_T / 2), (DECK_W, L, DECK_T), mat)
    if railing:
        for sx in (-1, 1):
            mb.beam((sx * DECK_W * 0.47, -L / 2, z_top + 0.035),
                    (sx * DECK_W * 0.47, L / 2, z_top + 0.035), 0.018, M_STEEL)


def _piers(mb, ys, z_top):
    """콘크리트 교각(기둥 2개 + 코핑)"""
    for y in ys:
        h = z_top - RIVERBED_Z
        for sx in (-1, 1):
            mb.cylinder((sx * DECK_W * 0.27, y, RIVERBED_Z + h / 2), 0.05, h, M_CONC)
        mb.box((0, y, z_top - 0.03), (DECK_W * 0.95, 0.11, 0.06), M_CONC)


def _abutments(mb, L, z_top):
    for sy in (-1, 1):
        h = z_top - (BANK_Z - 0.15)
        mb.box((0, sy * (L / 2 - 0.12), BANK_Z - 0.15 + h / 2), (DECK_W * 1.05, 0.24, h), M_CONC)


def _lower_deck(mb, data, L, ys):
    """2층 구조 하부 상판 (반포·잠수교, 청담대교)"""
    z2 = data.get("lower_z", DECK_Z - 0.30)
    _deck(mb, L, z2, M_SUB, railing=False)
    return z2


def geo_girder(mb, data, L):
    """거더교: 평평한 상판 + 박스 거더 + 교각"""
    spans = data.get("spans") or max(2, round(L / 0.95))
    joints = _span_joints(L, spans)[1:-1]
    _deck(mb, L)
    g_bottom = DECK_Z - DECK_T - 0.10
    mb.box((0, 0, DECK_Z - DECK_T - 0.05), (DECK_W * 0.6, L, 0.10), M_MAIN)
    if data.get("decks", 1) == 2:
        z2 = _lower_deck(mb, data, L, joints)
        for y in joints:            # 상·하부 상판을 잇는 기둥
            for sx in (-1, 1):
                mb.beam((sx * DECK_W * 0.3, y, z2), (sx * DECK_W * 0.3, y, g_bottom), 0.05, M_CONC)
        _piers(mb, joints, z2 - DECK_T)
        _abutments(mb, L, z2 - DECK_T)
    else:
        _piers(mb, joints, g_bottom)
    _abutments(mb, L, g_bottom)


def geo_truss(mb, data, L):
    """트러스교: 경간별 격자 트러스 (프랫형) + 교각"""
    spans = data.get("spans") or max(1, round(L / 1.65))
    joints = _span_joints(L, spans)
    _deck(mb, L)
    for y0, y1 in zip(joints, joints[1:]):
        panels = max(2, round((y1 - y0) / 0.42))
        ys = [y0 + (y1 - y0) * k / panels for k in range(panels + 1)]
        zb, zt = DECK_Z, DECK_Z + TRUSS_H
        for sx in (-1, 1):
            x = sx * DECK_W / 2
            mb.beam((x, y0, zb), (x, y1, zb), 0.045)                    # 하현재
            mb.beam((x, ys[1], zt), (x, ys[-2], zt), 0.045)             # 상현재
            mb.beam((x, y0, zb), (x, ys[1], zt), 0.04)                  # 단부 경사재
            mb.beam((x, y1, zb), (x, ys[-2], zt), 0.04)
            mid = panels / 2
            for k in range(1, panels):
                mb.beam((x, ys[k], zb), (x, ys[k], zt), 0.025)          # 수직재
                if k < panels - 1:                                      # 사재 (중앙을 향해)
                    if k < mid:
                        mb.beam((x, ys[k], zt), (x, ys[k + 1], zb), 0.025)
                    else:
                        mb.beam((x, ys[k], zb), (x, ys[k + 1], zt), 0.025)
        for k in range(1, panels):                                      # 상부 가로보
            mb.beam((-DECK_W / 2, ys[k], zt), (DECK_W / 2, ys[k], zt), 0.025)
    if data.get("decks", 1) == 2:
        z2 = _lower_deck(mb, data, L, joints[1:-1])
        _piers(mb, joints[1:-1], z2 - DECK_T)
    else:
        _piers(mb, joints[1:-1], DECK_Z - DECK_T)
    _abutments(mb, L, DECK_Z - DECK_T)


def geo_arch(mb, data, L):
    """아치교: 경간별 아치 리브 + 수직 행어 + 가로 브레이싱"""
    spans = data.get("spans") or max(1, round(L / 2.2))
    joints = _span_joints(L, spans)
    _deck(mb, L)
    seg = 12
    for y0, y1 in zip(joints, joints[1:]):
        H = ARCH_H * min(1.0, (y1 - y0) / 2.2)
        rib = {}
        for sx in (-1, 1):
            x = sx * DECK_W * 0.5
            pts = []
            for k in range(seg + 1):
                u = k / seg
                pts.append(Vector((x, y0 + (y1 - y0) * u, DECK_Z + 4 * H * u * (1 - u))))
            mb.polyline(pts, 0.05)
            for p in pts[1:-1]:
                mb.beam(p, (p.x, p.y, DECK_Z), 0.015, M_STEEL)          # 행어
            rib[sx] = pts
        for k in range(3, seg - 2, 2):                                  # 리브 사이 가로보
            mb.beam(rib[-1][k], rib[1][k], 0.03)
    if data.get("decks", 1) == 2:
        z2 = _lower_deck(mb, data, L, joints[1:-1])
        _piers(mb, joints[1:-1], z2 - DECK_T)
    else:
        _piers(mb, joints[1:-1], DECK_Z - DECK_T)
    _abutments(mb, L, DECK_Z - DECK_T)


def _tower(mb, y, top_z, single=False):
    """주탑: 단일(A형, 강조) 또는 H형"""
    base_z = RIVERBED_Z
    if single:
        for sx in (-1, 1):
            mb.beam((sx * 0.36, y, base_z), (sx * 0.05, y, top_z), 0.09)
        mb.box((0, y, top_z + 0.12), (0.16, 0.16, 0.28), M_MAIN)        # 주탑 머리
        mb.beam((-0.33, y, DECK_Z - DECK_T - 0.05), (0.33, y, DECK_Z - DECK_T - 0.05), 0.07)
        return [(-0.05, 0.05)]
    for sx in (-1, 1):
        mb.beam((sx * 0.30, y, base_z), (sx * 0.30, y, top_z), 0.08)
    mb.beam((-0.30, y, DECK_Z - DECK_T - 0.05), (0.30, y, DECK_Z - DECK_T - 0.05), 0.07)
    mb.beam((-0.30, y, top_z - 0.12), (0.30, y, top_z - 0.12), 0.06)
    return [(-0.30, 0.30)]


def geo_cable(mb, data, L):
    """사장교: 주탑 + 부채꼴 케이블"""
    towers = data.get("towers", 2)
    single = towers == 1
    top = DECK_Z + (TOWER_H_SINGLE if single else TOWER_H)
    if single:
        tys, reach = [0.0], L * 0.42
    else:
        tys = [-L / 2 + L * (i + 0.5) / towers * 0.8 + L * 0.1 for i in range(towers)]
        reach = L * 0.8 / towers * 0.48
    _deck(mb, L)
    mb.box((0, 0, DECK_Z - DECK_T - 0.04), (DECK_W * 0.6, L, 0.08), M_MAIN)
    n_cables = 7
    for ty in tys:
        legs = _tower(mb, ty, top, single)[0]
        for sy in (-1, 1):
            for i in range(1, n_cables + 1):
                z_anchor = top - 0.06 - 0.055 * (n_cables - i)        # 부채꼴: 꼭대기 부근 집중
                y_deck = ty + sy * reach * i / n_cables
                for sx, leg_x in ((-1, legs[0]), (1, legs[1])):
                    leg_at = leg_x if not single else sx * 0.05
                    mb.beam((leg_at, ty, z_anchor), (sx * DECK_W * 0.48, y_deck, DECK_Z), 0.014, M_STEEL)
    piers = [y for y in _span_joints(L, 4)[1:-1] if all(abs(y - t) > 0.4 for t in tys)]
    _piers(mb, piers, DECK_Z - DECK_T - 0.08)
    _abutments(mb, L, DECK_Z - DECK_T - 0.08)


def geo_suspension(mb, data, L):
    """현수교: 주탑 2개 + 포물선 주케이블 + 행어"""
    ty = L * 0.28
    top = DECK_Z + TOWER_H * 0.85
    _deck(mb, L)
    mb.box((0, 0, DECK_Z - DECK_T - 0.04), (DECK_W * 0.6, L, 0.08), M_MAIN)
    for y in (-ty, ty):
        _tower(mb, y, top)
    sag_z = DECK_Z + 0.14
    for sx in (-1, 1):
        x = sx * 0.30
        pts = []
        # 측경간: 앵커 → 주탑
        for k in range(7):
            u = k / 6
            y = -L / 2 + (L / 2 - ty) * u
            pts.append(Vector((x, y, DECK_Z + 0.05 + (top - DECK_Z - 0.05) * u ** 1.4)))
        # 주경간 포물선
        for k in range(1, 17):
            u = -1 + 2 * k / 16
            pts.append(Vector((x, ty * u, sag_z + (top - sag_z) * u * u)))
        # 반대편 측경간
        for k in range(1, 7):
            u = 1 - k / 6
            y = L / 2 - (L / 2 - ty) * u
            pts.append(Vector((x, y, DECK_Z + 0.05 + (top - DECK_Z - 0.05) * u ** 1.4)))
        mb.polyline(pts, 0.03, M_STEEL)
        for p in pts:
            if p.z - DECK_Z > 0.08 and abs(abs(p.y) - ty) > 0.05:
                mb.beam(p, (sx * DECK_W * 0.48, p.y, DECK_Z), 0.012, M_STEEL)
    _piers(mb, [-L / 4 * 0.5, L / 4 * 0.5], DECK_Z - DECK_T - 0.08)
    _abutments(mb, L, DECK_Z - DECK_T - 0.08)


STRUCTURE_BUILDERS = {
    "girder": geo_girder, "truss": geo_truss, "arch": geo_arch,
    "cable": geo_cable, "suspension": geo_suspension,
}


def bridge_materials(data, mats, override=None):
    """[주재(kind 색), 콘크리트, 강재, 하부상판] 재질 슬롯"""
    if override is not None:
        return [override, mats["concrete"], mats["steel"], override]
    kind = data.get("kind", "road")
    main = mats.get(kind, mats["road"])
    sub = mats["rail"] if kind == "both" else main
    return [main, mats["concrete"], mats["steel"], sub]


def build_bridge_mesh(data, name, mats, collection, length=BRIDGE_LENGTH, mat_override=None):
    builder = STRUCTURE_BUILDERS.get(data.get("structure"))
    if builder is None:
        print(f"[경고] 알 수 없는 구조 형식 '{data.get('structure')}' → girder 로 대체 ({data.get('name')})")
        builder = geo_girder
    mb = MeshBuilder()
    builder(mb, data, length)
    return mb.to_object(name, bridge_materials(data, mats, mat_override), collection)


def build_bridge(data, matrix, cols, mats):
    """다리 하나: 루트 Empty(위치·회전) + 구조물 메시. 루트를 반환"""
    col = cols["Bridges"]
    root = link(bpy.data.objects.new(f"Bridge_{data['name']}", None), col)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.3
    root.matrix_world = matrix
    obj = build_bridge_mesh(data, f"Mesh_{data['name']}", mats, col)
    obj.parent = root
    return root


# =============================================================================
# 8. 인포그래픽 요소 (막대, 라벨, 하이라이트)
# =============================================================================
def make_text(name, body, size, mat, collection, align_x="CENTER", align_y="BOTTOM", extrude=0.0):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    if FONT[0]:
        cu.font = FONT[0]
    cu.size = size
    cu.align_x = align_x
    cu.align_y = align_y
    cu.extrude = extrude
    cu.space_line = 0.95
    cu.materials.append(mat)
    obj = link(bpy.data.objects.new(name, cu), collection)
    no_shadow(obj)
    return obj


def build_label(text, parent, local_loc, size, mat, collection, camera, name):
    """3D 텍스트 라벨 – Track To 로 항상 카메라를 향함"""
    obj = make_text(name, text, size, mat, collection)
    obj.parent = parent
    obj.location = local_loc
    con = obj.constraints.new("TRACK_TO")
    con.target = camera
    con.track_axis = "TRACK_Z"
    con.up_axis = "UP_Y"
    return obj


def build_bar(data, root, side, cols, mats):
    """개통연도 비례 세로 막대 (다리 끝 강변 위)"""
    h = bar_height(data["opened"])
    mb = MeshBuilder()
    base = BANK_Z - 0.1
    mb.box((0, 0, base + h / 2), (BAR_SIZE, BAR_SIZE, h), 0)
    obj = mb.to_object(f"Bar_{data['name']}", [mats["bar"]], cols["Bridges"])
    obj.parent = root
    obj.location = (0, side * (RIVER_WIDTH / 2 + 0.6), 0)
    if BAR_MODE == "ERA":
        obj.color = (*era_color(data["opened"]), 1.0)
    else:
        obj.color = COLORS[data["kind"]]
    return obj, base + h


def build_highlight(data, root, caption, side, z_top, cols, mats, camera, x_off=0.0):
    """발광 링 + 지시선 + 콜아웃 텍스트"""
    mb = MeshBuilder()
    mb.torus((0, 0, 0.04), 1.05, 0.06, 0)
    mb.torus((0, 0, 0.04), 1.25, 0.025, 0)
    ring = mb.to_object(f"Ring_{data['name']}", [mats["glow"]], cols["Bridges"])
    ring.parent = root
    no_shadow(ring)

    y = side * (RIVER_WIDTH / 2 + 0.6)
    mb = MeshBuilder()
    mb.beam((x_off, y, BANK_Z), (x_off, y, z_top), 0.035, 0)
    mb.box((x_off, y, z_top), (0.14, 0.14, 0.14), 0)
    lead = mb.to_object(f"Leader_{data['name']}", [mats["glow"]], cols["Labels"])
    lead.parent = root
    no_shadow(lead)

    year = data.get("year_label", str(data["opened"]))
    return build_label(f"{caption}\n{data['name']} {year}", root, (x_off, y, z_top + 0.2),
                       CALLOUT_SIZE, mats["callout"], cols["Labels"], camera,
                       f"Callout_{data['name']}")


def highlight_list():
    first = min(BRIDGES, key=lambda b: b["opened"])
    last = max(BRIDGES, key=lambda b: b["opened"])
    items = [(first["name"], "★ 최초의 한강 다리"), (last["name"], "★ 가장 최근 개통")]
    if any(b["name"] == LONGEST_BRIDGE for b in BRIDGES):
        items.append((LONGEST_BRIDGE, "★ 최장 교량"))
    return items


# =============================================================================
# 9. 카메라 / 조명 / 월드
# =============================================================================
def bridge_frames(path):
    """강 곡선 위 등간격 위치·회전(접선에 수직) 계산"""
    n = len(BRIDGES)
    spacing = BRIDGE_SPACING
    if spacing is None or spacing * (n - 1) > path.length * 0.97:
        if spacing is not None:
            print("[경고] BRIDGE_SPACING 이 강 길이에 비해 커서 자동 간격으로 조정합니다.")
        spacing = path.length * 0.94 / (n - 1)
    start = (path.length - spacing * (n - 1)) / 2
    frames = []
    for i in range(n):
        p, tan, nrm = path.at(start + spacing * i)
        ang = math.atan2(tan.y, tan.x)
        frames.append(Matrix.Translation(p) @ Matrix.Rotation(ang, 4, "Z"))
    return frames, spacing


def label_side(i):
    return 1 if (not LABEL_STAGGER or i % 2 == 0) else -1


def callout_z(i):
    """콜아웃 높이: 북쪽 강변 이웃(±2) 막대 꼭대기보다 충분히 위"""
    near = [BANK_Z - 0.1 + bar_height(BRIDGES[j]["opened"])
            for j in range(max(0, i - 2), min(len(BRIDGES), i + 3)) if label_side(j) == 1]
    return max(near + [BANK_Z + 2.0]) + 2.0


def setup_camera(cols, path, frames):
    """Orthographic 아이소메트릭 카메라 – 장면 전체가 들어오도록 ortho_scale 자동 계산"""
    col = cols["Camera_Light"]
    rot = Euler([math.radians(a) for a in CAMERA_ROT_DEG], "XYZ").to_matrix()
    right, up, fwd = rot @ Vector((1, 0, 0)), rot @ Vector((0, 1, 0)), rot @ Vector((0, 0, -1))

    # 화면에 들어와야 할 점들: 받침판 8모서리 + 막대/라벨 꼭대기
    ymax, half_l = slab_extent(), RIVER_LENGTH / 2
    pts = [Vector((sx * half_l, sy * ymax, z)) for sx in (-1, 1) for sy in (-1, 1)
           for z in (BANK_Z + 0.4, SLAB_BOTTOM_Z)]
    hl = {n for n, _ in highlight_list()}
    for i, (b, m) in enumerate(zip(BRIDGES, frames)):
        top = BANK_Z + bar_height(b["opened"]) + 1.2
        pts.append(m @ Vector((0, label_side(i) * (RIVER_WIDTH / 2 + 0.6), top)))
        if b["name"] in hl:
            pts.append(m @ Vector((0, RIVER_WIDTH / 2 + 0.6, callout_z(i) + 1.6)))
    xs = [p.dot(right) for p in pts]
    ys = [p.dot(up) for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    aspect = RES_X / RES_Y
    scale = max(w, h * aspect) * FRAME_MARGIN
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

    cam_data = bpy.data.cameras.new("IsoCamera")
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.1
    cam_data.clip_end = CAMERA_DISTANCE * 3
    cam = link(bpy.data.objects.new("IsoCamera", cam_data), col)
    cam.rotation_euler = Euler([math.radians(a) for a in CAMERA_ROT_DEG], "XYZ")

    if ANIMATE:
        # 확대한 상태로 서→동 패닝. 시작/끝 중심은 강 곡선 위 지점
        scale *= ANIM_ZOOM
        pan = []
        for t in (0.13, 0.87):
            p, _, _ = path.at(path.length * t)
            c = right * p.dot(right) + up * (p.dot(up) + scale / aspect * 0.12)
            pan.append(c - fwd * CAMERA_DISTANCE)
        cam.location = pan[0]
        cam["pan"] = [list(pan[0]), list(pan[1])]
    else:
        cam.location = right * cx + up * cy - fwd * CAMERA_DISTANCE
    cam_data.ortho_scale = scale
    bpy.context.scene.camera = cam
    return cam


def setup_lighting(cols):
    """Sun 1개(부드러운 그림자) + 연한 하늘색 World (카메라에는 그라디언트 배경)"""
    scene = bpy.context.scene
    sun_data = bpy.data.lights.new("Sun", "SUN")
    sun_data.energy = SUN_ENERGY
    sun_data.angle = math.radians(SUN_ANGLE_DEG)
    sun_data.color = (1.0, 0.97, 0.92)
    if hasattr(sun_data, "use_shadow"):
        sun_data.use_shadow = True
    sun = link(bpy.data.objects.new("Sun", sun_data), cols["Camera_Light"])
    sun.rotation_euler = Euler([math.radians(a) for a in SUN_ROT_DEG], "XYZ")

    # World: 연한 하늘색 환경광
    world = bpy.data.worlds.new("HanRiver_World")
    scene.world = world
    if bpy.app.version < (5, 0, 0):
        world.use_nodes = True
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        nt.nodes.clear()
        bg = nt.nodes.new("ShaderNodeBackground")
        out = nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(bg.outputs[0], out.inputs["Surface"])
    bg.inputs["Color"].default_value = COLORS["sky_light"]
    bg.inputs["Strength"].default_value = WORLD_STRENGTH
    return sun


def build_backdrop(cam, cols):
    """배경 그라디언트: 카메라에 붙은 원거리 평면 (EEVEE 월드의 Window 좌표 미지원 대응)"""
    s, H = screen_size(cam)
    mat = _new_material("M_Backdrop")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = COLORS["sky_bottom"]
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = COLORS["sky_top"]
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])

    mesh = bpy.data.meshes.new("Backdrop")
    w, h = s * 0.55, H * 0.55
    mesh.from_pydata([(-w, -h, 0), (w, -h, 0), (w, h, 0), (-w, h, 0)], [], [(0, 1, 2, 3)])
    mesh.materials.append(mat)
    obj = link(bpy.data.objects.new("Backdrop", mesh), cols["Camera_Light"])
    attach_to_camera(obj, cam, (0, 0, -CAMERA_DISTANCE * 2.5))
    for attr in ("visible_diffuse", "visible_glossy", "visible_transmission", "visible_volume_scatter"):
        if hasattr(obj, attr):
            setattr(obj, attr, False)
    return obj


# =============================================================================
# 10. 타이틀 / 범례 (카메라에 부착 → 화면 고정)
# =============================================================================
def attach_to_camera(obj, cam, loc, rot=None, scale=1.0):
    obj.parent = cam
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.location = loc
    if rot is not None:
        obj.rotation_euler = rot.to_euler()
    obj.scale = (scale, scale, scale)
    no_shadow(obj)
    return obj


def screen_size(cam):
    s = cam.data.ortho_scale
    return s, s * RES_Y / RES_X


def build_titles(cam, cols, mats):
    s, H = screen_size(cam)
    col = cols["Labels"]
    first = min(BRIDGES, key=lambda b: b["opened"])
    last = max(BRIDGES, key=lambda b: b["opened"])
    x = s / 2 - s * 0.03
    t = make_text("Title", f"서울 한강의 다리 {len(BRIDGES)}", s * 0.036, mats["text"], col,
                  align_x="RIGHT", align_y="TOP")
    attach_to_camera(t, cam, (x, H / 2 - s * 0.03, -6))
    st = make_text("Subtitle", f"{first['opened']} {first['name']}  →  {last['opened']} {last['name']}",
                   s * 0.017, mats["text_soft"], col, align_x="RIGHT", align_y="TOP")
    attach_to_camera(st, cam, (x, H / 2 - s * 0.078, -6))
    note = make_text("Footnote", "※ 서→동(하류→상류) 순 배치 · 개통연도/구조 형식은 검증이 필요한 자료",
                     s * 0.0095, mats["text_soft"], col, align_x="RIGHT", align_y="TOP")
    attach_to_camera(note, cam, (x, H / 2 - s * 0.106, -6))


def build_legend(cam, cols, mats):
    """좌측 하단 범례: kind 색상 3종 + 연대 그라디언트 + 구조 형식 아이콘 5종"""
    s, H = screen_size(cam)
    col = cols["Legend"]
    u = s / 100.0
    pw, ph = 36 * u, 24 * u
    x0, y0 = -s / 2 + 1.5 * u, -H / 2 + 1.5 * u
    z_ui = -6.0

    mb = MeshBuilder()
    mb.box((pw / 2, ph / 2, 0), (pw, ph, 0.02), 0)
    panel = mb.to_object("Legend_Panel", [mats["panel"]], col)
    attach_to_camera(panel, cam, (x0, y0, z_ui - 1.0))

    def text(name, body, x, y, size, mat=mats["text"], ax="LEFT", ay="CENTER"):
        o = make_text(name, body, size, mat, col, align_x=ax, align_y=ay)
        attach_to_camera(o, cam, (x, y, z_ui))
        return o

    top = y0 + ph
    ax_, bx_ = x0 + 1.5 * u, x0 + 17.5 * u
    text("Legend_Header", "범례", ax_, top - 2.2 * u, 1.7 * u)

    # (A) 종류 색상
    y = top - 5.2 * u
    for k in ("road", "rail", "both"):
        mb = MeshBuilder()
        mb.box((0, 0, 0), (1.7 * u, 1.1 * u, 0.4 * u), 0)
        sw = mb.to_object(f"Legend_Swatch_{k}", [mats[k]], col)
        attach_to_camera(sw, cam, (ax_ + 0.85 * u, y, z_ui),
                         rot=Euler((math.radians(-25), math.radians(20), 0)).to_matrix())
        text(f"Legend_Kind_{k}", KIND_NAMES[k], ax_ + 2.6 * u, y, 1.15 * u)
        y -= 2.2 * u

    # (B) 막대 설명 + 연대 그라디언트
    y -= 0.6 * u
    desc = "막대 높이: 오래된 다리일수록 높음"
    text("Legend_BarDesc", desc, ax_, y, 0.9 * u, mats["text_soft"])
    y -= 2.0 * u
    if BAR_MODE == "ERA":
        y_min, y_max = year_range()
        n, strip_w = 20, 13.5 * u
        for i in range(n):
            mb = MeshBuilder()
            mb.box((0, 0, 0), (strip_w / n * 1.01, 1.0 * u, 0.2 * u), 0)
            seg = mb.to_object(f"Legend_Era_{i:02d}", [mats["bar"]], col)
            seg.color = (*era_color(y_min + (y_max - y_min) * (i + 0.5) / n), 1.0)
            attach_to_camera(seg, cam, (ax_ + strip_w * (i + 0.5) / n, y, z_ui))
        text("Legend_EraMin", str(y_min), ax_, y - 1.4 * u, 0.85 * u, mats["text_soft"])
        text("Legend_EraMax", str(y_max), ax_ + strip_w, y - 1.4 * u, 0.85 * u,
             mats["text_soft"], ax="RIGHT")
        text("Legend_EraTitle", "개통 연대", ax_ + strip_w / 2, y - 1.4 * u, 0.85 * u,
             mats["text_soft"], ax="CENTER")
    else:
        text("Legend_BarColor", "막대 색: 다리 종류", ax_, y, 0.9 * u, mats["text_soft"])

    # (C) 구조 형식 아이콘 (실제 다리와 같은 생성 함수를 축소 사용)
    text("Legend_StructHeader", "구조 형식", bx_, top - 2.2 * u, 1.3 * u)
    icon_rot = Matrix.Rotation(math.radians(-62), 3, "X") @ Matrix.Rotation(math.radians(-90), 3, "Z")
    icon_rot = Matrix.Rotation(math.radians(12), 3, "Y") @ icon_rot
    icon_len, icon_w = 3.0, 6.5 * u
    y = top - 5.6 * u
    for st, label in STRUCTURE_NAMES.items():
        data = dict(name=f"icon_{st}", structure=st, kind="road", spans=None,
                    towers=1 if st == "cable" else 2)
        if st == "truss":
            data["spans"] = 2
        if st == "arch":
            data["spans"] = 1
        icon = build_bridge_mesh(data, f"Legend_Icon_{st}", mats, col,
                                 length=icon_len, mat_override=mats["icon"])
        attach_to_camera(icon, cam, (bx_ + icon_w / 2, y - 0.9 * u, z_ui),
                         rot=icon_rot, scale=icon_w / icon_len)
        text(f"Legend_Struct_{st}", label, bx_ + icon_w + 1.2 * u, y, 1.15 * u)
        y -= 3.7 * u


# =============================================================================
# 11. 렌더 설정
# =============================================================================
def setup_render():
    scene = bpy.context.scene
    r = scene.render
    engine = None
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):     # 4.2~4.x: _NEXT, 5.x: BLENDER_EEVEE
        try:
            r.engine = eng
            engine = eng
            break
        except TypeError:
            continue
    r.resolution_x, r.resolution_y = RES_X, RES_Y
    r.resolution_percentage = 100
    r.film_transparent = False
    ee = scene.eevee
    for attr, val in (("taa_render_samples", RENDER_SAMPLES), ("use_shadows", True),
                      ("use_soft_shadows", True), ("shadow_ray_count", 2),
                      ("shadow_step_count", 8), ("use_gtao", True)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except (TypeError, AttributeError):
                pass
    vs = scene.view_settings
    view = None
    for vt in ("AgX", "Filmic"):
        try:
            vs.view_transform = vt
            view = vt
            break
        except TypeError:
            continue
    for look in (COLOR_LOOK, f"{view} - {COLOR_LOOK}", "None"):    # 5.x / 4.x 이름 차이
        try:
            vs.look = look
            break
        except TypeError:
            continue
    vs.exposure = 0.0
    scene.frame_start = 1
    scene.frame_end = FRAME_END
    return engine, view


# =============================================================================
# 12. 애니메이션
# =============================================================================
def animate(roots, cam):
    """개통연도 순으로 다리가 아래에서 솟아오르고, 카메라는 서→동 패닝"""
    scene = bpy.context.scene
    order = sorted(range(len(BRIDGES)), key=lambda i: (BRIDGES[i]["opened"], i))
    step = (ANIM_RISE_END - ANIM_START) / max(1, len(order))
    for rank, i in enumerate(order):
        root = roots[i]
        f0 = int(round(ANIM_START + rank * step))
        f1 = f0 + ANIM_RISE_FRAMES
        final = root.location.copy()
        root.location = final - Vector((0, 0, 3.0))
        root.scale = (0.001, 0.001, 0.001)
        root.keyframe_insert("location", frame=f0)
        root.keyframe_insert("scale", frame=f0)
        root.location = final
        root.scale = (1, 1, 1)
        root.keyframe_insert("location", frame=f1)
        root.keyframe_insert("scale", frame=f1)

    # 카메라 패닝 – 등속(LINEAR) 보간을 위해 기본 보간 설정을 잠시 바꿨다가 복원
    prefs = bpy.context.preferences.edit
    old_interp = prefs.keyframe_new_interpolation_type
    prefs.keyframe_new_interpolation_type = "LINEAR"
    try:
        p0, p1 = (Vector(v) for v in cam["pan"])
        cam.location = p0
        cam.keyframe_insert("location", frame=1)
        cam.location = p1
        cam.keyframe_insert("location", frame=FRAME_END)
    finally:
        prefs.keyframe_new_interpolation_type = old_interp
    scene.frame_set(FRAME_END)


# =============================================================================
# 13. 메인
# =============================================================================
FONT = (None, "")


def main():
    global FONT
    assert len(BRIDGES) > 1, "BRIDGES 데이터가 비어 있습니다."
    clear_scene()
    cols = make_collections()
    FONT = load_font()
    mats = make_materials()

    path = build_river(cols, mats)
    frames, spacing = bridge_frames(path)
    cam = setup_camera(cols, path, frames)
    setup_lighting(cols)

    roots = []
    for i, (data, m) in enumerate(zip(BRIDGES, frames)):
        root = build_bridge(data, m, cols, mats)
        side = label_side(i)
        _, top = build_bar(data, root, side, cols, mats)
        year = data.get("year_label", str(data["opened"]))
        build_label(f"{data['name']}\n{year}", root, (0, side * (RIVER_WIDTH / 2 + 0.6), top + 0.18),
                    LABEL_SIZE, mats["text"], cols["Labels"], cam, f"Label_{data['name']}")
        roots.append(root)

    # 하이라이트: 콜아웃은 항상 북쪽 강변(카메라 반대편 빈 공간)에, 주변 막대·라벨보다 높게
    name_to_idx = {b["name"]: i for i, b in enumerate(BRIDGES)}
    highlights = highlight_list()
    for name, caption in highlights:
        i = name_to_idx[name]
        side = 1
        z_top = callout_z(i)
        x_off = 0.45 if label_side(i) == side else 0.0     # 자기 라벨과 지시선이 겹치지 않게
        build_highlight(BRIDGES[i], roots[i], caption, side, z_top, cols, mats, cam, x_off)

    build_backdrop(cam, cols)
    build_titles(cam, cols, mats)
    build_legend(cam, cols, mats)
    engine, view = setup_render()
    if ANIMATE:
        animate(roots, cam)

    # ---- 생성 요약 ----
    kinds, structs = {}, {}
    for b in BRIDGES:
        kinds[b["kind"]] = kinds.get(b["kind"], 0) + 1
        structs[b["structure"]] = structs.get(b["structure"], 0) + 1
    y_min, y_max = year_range()
    print("=" * 60)
    print(" 서울 한강 다리 3D 인포그래픽 생성 완료")
    print("=" * 60)
    print(f" 다리 수        : {len(BRIDGES)}개  (개통 {y_min} ~ {y_max})")
    print(f" 종류별         : " + ", ".join(f"{KIND_NAMES[k]} {v}" for k, v in kinds.items()))
    print(f" 구조 형식별    : " + ", ".join(f"{STRUCTURE_NAMES[k]} {v}" for k, v in structs.items()))
    print(f" 강 곡선 길이   : {path.length:.1f} BU, 다리 간격 {spacing:.2f} BU")
    print(f" 하이라이트     : " + ", ".join(f"{n}({c.strip('★ ')})" for n, c in highlights))
    print(f" 막대 모드      : {BAR_MODE}")
    print(f" 폰트           : {FONT[1]}")
    print(f" 카메라         : ortho_scale {cam.data.ortho_scale:.1f}, 회전 {CAMERA_ROT_DEG}")
    print(f" 렌더           : {engine}, {RES_X}x{RES_Y}, 색관리 {view}")
    print(f" 애니메이션     : {'ON (' + str(FRAME_END) + '프레임)' if ANIMATE else 'OFF'}")
    for name in COLLECTION_NAMES:
        print(f" 컬렉션 {name:<13}: {len(bpy.data.collections[name].all_objects)}개 오브젝트")
    print("=" * 60)


if __name__ == "__main__":
    main()
