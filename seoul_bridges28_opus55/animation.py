# -*- coding: utf-8 -*-
"""
서울 한강 다리 3D 인포그래픽 — 애니메이션 + 렌더 설정 스크립트
Blender 4.2 LTS 이상 (5.x 호환)

사용법
  1) 다리 장면이 들어 있는 .blend 파일을 연다 (가능하면 먼저 저장해 둘 것)
  2) Scripting 탭에서 이 파일을 열고 Run Script
  3) 다시 실행해도 같은 결과가 나온다 (이 스크립트가 만든 키프레임만 지우고 다시 만든다)

주의
  - 오브젝트를 삭제하거나 새로 모델링하지 않는다.
    새로 만드는 것은 카메라 타깃(Empty)과, 없을 때만 만드는 연도 카운터 텍스트와 카메라뿐이다.
  - 이 스크립트가 애니메이션하는 속성(location, scale, hide_render 등)에
    사용자가 직접 넣은 키프레임이 있었다면 재실행 시 함께 지워진다.
"""

import bpy
import json
import math
import os
import re
from mathutils import Vector
from bpy.app.handlers import persistent

# ============================================================
# 설정 상수
# ============================================================
FPS = 30
FRAME_START = 0
FRAME_END = 600                 # 0~600f (약 20초)
RES_X, RES_Y = 1920, 1080

# 구간별 (시작, 끝) 프레임
TIMING = {
    "intro":     (0, 60),
    "river":     (60, 120),
    "main":      (120, 420),
    "highlight": (420, 540),
    "outro":     (540, 600),
}

# 용도별 (보간, 이징)
EASING = {
    "move": ("BEZIER", "AUTO"),       # 카메라 등 부드러운 이동
    "pop":  ("BACK", "EASE_OUT"),     # 다리가 튀어오르는 느낌
    "drop": ("CUBIC", "EASE_OUT"),    # 타이틀 낙하
    "fade": ("SINE", "EASE_IN_OUT"),  # 페이드
    "step": ("CONSTANT", "AUTO"),     # 표시/숨김 전환
}

# 대상 이름 (장면에 맞게 수정)
COLL_BRIDGES = "Bridges"
COLL_LABELS = "Labels"
COLL_RIVER = "River"
COLL_LEGEND = "Legend"
COLL_HIGHLIGHTS = "Highlights"          # 없으면 이름(RING_KEYS)으로 발광 링을 찾음
CAMERA_NAME = "Camera"
CAM_TARGET_NAME = "CamTarget"
COUNTER_NAME = "YearCounter"
TITLE_KEYS = ("title", "subtitle", "타이틀", "부제")   # 이름에 포함되면 타이틀로 취급
RING_KEYS = ("ring", "링", "glow")                     # 이름에 포함되면 발광 링으로 취급
HIGHLIGHT_KEYS = ["한강철교", "고덕토평대교", "월드컵대교"]  # 하이라이트 순서

FONT_PATH = r"C:\Windows\Fonts\malgunbd.ttf"
FONT_FALLBACK = r"C:\Windows\Fonts\malgun.ttf"

# 연출 수치
RISE_DEPTH = 3.0        # 다리가 솟아오르기 시작하는 깊이 (BU)
RISE_FRAMES = 18        # 솟아오르는 데 걸리는 프레임
START_SCALE = 0.6       # 등장 시작 스케일 비율
GAP_PER_YEAR = 1.0      # 연도 1년 차이당 등장 간격 프레임
GAP_MIN, GAP_MAX = 4, 20
LABEL_DELAY = round(0.3 * FPS)   # 다리 등장 후 라벨 페이드인까지 (0.3초)
FADE_FRAMES = 12
TITLE_DROP = 3.0        # 타이틀이 내려오기 시작하는 높이 (BU)
MAIN_ZOOM = 0.75        # 메인 구간 줌 (1.0 = 전체 샷)
HL_ZOOM = 0.32          # 하이라이트 줌
PAN_POINTS = 5          # 메인 구간 카메라 패닝 경유점 수
WEST_EAST_AXIS = 0      # 서→동 방향 월드 축 (0=X, 1=Y)
RIVER_REVERSE = False   # 강 커브가 동→서로 그려져 있으면 True
SCALE_SAFE_DIST = 2.0   # 원점이 형상 중심에서 이 거리보다 멀면 스케일 애니메이션 생략

# 렌더 출력
OUTPUT_DIR = "//render/"
FRAMES_SUBDIR = "frames"
MP4_NAME = "hanriver_bridges.mp4"
MP4_SCENE_NAME = "HanRiver_MP4"
RENDER_NOW = False      # True면 설정 후 바로 PNG 시퀀스 렌더 시작
MAKE_MP4 = False        # True면 PNG 시퀀스로 MP4 인코딩용 씬을 구성 (RENDER_NOW와 함께면 인코딩까지)

REG_KEY = "_hanriver_anim_registry"   # 이 스크립트가 만든 키프레임 기록 (씬 커스텀 프로퍼티)

# ============================================================
# 키프레임 레지스트리 / 헬퍼
# ============================================================
_registry = {}   # "TYPE|이름|data_path" -> 키프레임 넣기 전 원래 값
_stats = {"objects": set(), "keys": 0}


def _resolve(ref):
    """(타입, 이름) -> 실제 ID 데이터"""
    t, n = ref
    if t == "OBJECT":
        return bpy.data.objects.get(n)
    if t == "CURVE":
        return bpy.data.curves.get(n)
    if t == "LIGHT":
        return bpy.data.lights.get(n)
    if t == "CAMERA":
        return bpy.data.cameras.get(n)
    if t == "MATNT":
        m = bpy.data.materials.get(n)
        return m.node_tree if m else None
    if t == "WORLDNT":
        w = bpy.data.worlds.get(n)
        return w.node_tree if w else None
    return None


def ref_obj(o):
    return ("OBJECT", o.name)


def _get_prop(idb, path):
    v = idb.path_resolve(path)
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return [float(x) for x in v]
    except TypeError:
        return v


def _set_prop(idb, path, value, index=-1):
    if "." in path:
        parent_path, attr = path.rsplit(".", 1)
        parent = idb.path_resolve(parent_path)
    else:
        parent, attr = idb, path
    if index >= 0:
        getattr(parent, attr)[index] = value
    else:
        setattr(parent, attr, value)


def fcurve_collections(idb):
    """4.2~4.3(레거시 액션)과 4.4+/5.x(레이어드 액션, 슬롯) 모두에서 fcurve 컬렉션을 돌려준다."""
    ad = getattr(idb, "animation_data", None)
    if ad is None or ad.action is None:
        return []
    act = ad.action
    slot = getattr(ad, "action_slot", None)
    if slot is not None and hasattr(act, "layers"):
        try:
            from bpy_extras import anim_utils
            cb = anim_utils.action_get_channelbag_for_slot(act, slot)
            if cb is not None:
                return [cb.fcurves]
        except (ImportError, AttributeError):
            pass
    if hasattr(act, "fcurves"):
        return [act.fcurves]
    return []


def _apply_interp(idb, path, frame, interp, easing):
    for fcs in fcurve_collections(idb):
        for fc in fcs:
            if fc.data_path != path:
                continue
            for kp in fc.keyframe_points:
                if abs(kp.co.x - frame) < 0.01:
                    kp.interpolation = interp
                    if interp not in ("CONSTANT", "LINEAR", "BEZIER"):
                        kp.easing = easing
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()


def key(ref, data_path, frame, value, interp="BEZIER", easing="EASE_OUT", index=-1):
    """모든 키프레임은 이 함수로 넣는다. 첫 키 전에 원래 값을 레지스트리에 기록한다."""
    idb = _resolve(ref)
    if idb is None:
        return False
    k = f"{ref[0]}|{ref[1]}|{data_path}"
    if k not in _registry:
        _registry[k] = _get_prop(idb, data_path)
    _set_prop(idb, data_path, value, index)
    try:
        ok = idb.keyframe_insert(data_path=data_path, index=index, frame=frame)
    except (TypeError, RuntimeError) as e:
        print(f"  [경고] 키프레임 실패 {ref} {data_path}: {e}")
        return False
    _apply_interp(idb, data_path, frame, interp, easing)
    if ref[0] == "OBJECT":
        _stats["objects"].add(ref[1])
    _stats["keys"] += 1
    return ok


def ekey(ref, path, frame, value, style):
    interp, easing = EASING[style]
    return key(ref, path, frame, value, interp, easing)


def clear_script_keys():
    """이전 실행에서 만든 키프레임만 지우고, 속성을 원래 값으로 되돌린다."""
    scene = bpy.context.scene
    raw = scene.get(REG_KEY)
    if not raw:
        return 0
    try:
        reg = json.loads(raw)
    except ValueError:
        return 0
    removed = 0
    for k, base in reg.items():
        t, n, path = k.split("|", 2)
        idb = _resolve((t, n))
        if idb is None:
            continue
        for fcs in fcurve_collections(idb):
            for fc in [f for f in fcs if f.data_path == path]:
                fcs.remove(fc)
                removed += 1
        try:
            _set_prop(idb, path, base)
        except Exception as e:  # 경로가 사라진 경우 등
            print(f"  [경고] 원래 값 복원 실패 {k}: {e}")
    del scene[REG_KEY]
    # 이전 카운터 핸들러 제거
    for h in list(bpy.app.handlers.frame_change_pre):
        if getattr(h, "__name__", "") == "hanriver_counter_handler":
            bpy.app.handlers.frame_change_pre.remove(h)
    return removed


def save_registry():
    bpy.context.scene[REG_KEY] = json.dumps(_registry, ensure_ascii=False)


# ============================================================
# 공통 유틸
# ============================================================
GEOM_TYPES = {"MESH", "CURVE", "FONT", "SURFACE", "META"}


def obj_center(o):
    """오브젝트(와 자식)의 월드 바운딩박스 중심"""
    objs = [x for x in [o] + list(o.children_recursive) if x.type in GEOM_TYPES]
    if not objs:
        return o.matrix_world.translation.copy()
    pts = [x.matrix_world @ Vector(c) for x in objs for c in x.bound_box]
    return sum(pts, Vector()) / len(pts)


def xy_dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def scale_safe(o):
    """원점이 형상 중심 근처일 때만 스케일 애니메이션 (원점이 원점(0,0,0)에 있으면 다리가 날아감)"""
    return xy_dist(o.matrix_world.translation, obj_center(o)) <= SCALE_SAFE_DIST


def parse_year(v):
    m = re.search(r"(\d{4})", str(v))
    return int(m.group(1)) if m else None


def coll_objects(name, scene):
    c = bpy.data.collections.get(name)
    if c is None:
        print(f"  [경고] 컬렉션 '{name}' 없음 — 건너뜀")
        return []
    return [o for o in c.all_objects if o.name in scene.objects]


def top_level(objs):
    s = set(objs)
    return [o for o in objs if o.parent not in s]


def reveal(o, frame):
    """frame 전에는 숨기고 frame부터 보이게 (자식 포함)"""
    if frame <= FRAME_START:
        return
    for x in [o] + list(o.children_recursive):
        r = ref_obj(x)
        for p in ("hide_render", "hide_viewport"):
            ekey(r, p, FRAME_START, True, "step")
            ekey(r, p, frame, False, "step")


def ensure_unique_materials(o):
    """머티리얼 애니메이션이 다른 오브젝트에 번지지 않게, 공유 머티리얼은 복사해서 쓴다."""
    for slot in o.material_slots:
        m = slot.material
        if m is None or m.users <= 1:
            continue
        nm = m.copy()
        nm.name = f"{m.name}_{o.name}"[:63]
        if nm.node_tree and nm.node_tree.animation_data:
            nm.node_tree.animation_data_clear()
        slot.material = nm


def _find_input(nt, node_type, socket_name):
    for n in nt.nodes:
        if n.type == node_type:
            i = n.inputs.find(socket_name)
            if i >= 0:
                return f'nodes["{n.name}"].inputs[{i}].default_value'
    return None


def alpha_paths(o):
    out = []
    for slot in o.material_slots:
        m = slot.material
        if m and m.node_tree:
            p = _find_input(m.node_tree, "BSDF_PRINCIPLED", "Alpha")
            if p:
                out.append((("MATNT", m.name), p))
    return out


def emission_paths(o):
    out = []
    for slot in o.material_slots:
        m = slot.material
        if m and m.node_tree:
            p = (_find_input(m.node_tree, "BSDF_PRINCIPLED", "Emission Strength")
                 or _find_input(m.node_tree, "EMISSION", "Strength"))
            if p:
                out.append((("MATNT", m.name), p))
    return out


def fade_in(o, frame, dur, group):
    """머티리얼 Alpha 페이드인. Principled가 없으면 스케일 팝으로 대체."""
    reveal(o, frame)
    ensure_unique_materials(o)
    paths = alpha_paths(o)
    if paths:
        for r, p in paths:
            base = _get_prop(_resolve(r), p)
            ekey(r, p, frame, 0.0, "fade")
            ekey(r, p, frame + dur, base, "fade")
    elif o.parent not in group and scale_safe(o):
        base = tuple(o.scale)
        ekey(ref_obj(o), "scale", frame, tuple(s * 0.001 for s in base), "pop")
        ekey(ref_obj(o), "scale", frame + dur, base, "pop")


# ============================================================
# 대상 찾기
# ============================================================
class Unit:
    """다리 한 개 (여러 오브젝트로 이뤄질 수 있음)"""

    def __init__(self, objs, year, name):
        self.objs = objs
        self.year = year
        self.name = name
        self.frame = None

    @property
    def center(self):
        cs = [obj_center(o) for o in self.objs]
        return sum(cs, Vector()) / len(cs)

    def matches(self, key_text):
        names = [self.name] + [o.name for o in self.objs] + [str(o.get("name", "")) for o in self.objs]
        return any(key_text in s for s in names)


def find_targets():
    scene = bpy.context.scene
    t = {}

    rings = [o for o in coll_objects(COLL_HIGHLIGHTS, scene)] if bpy.data.collections.get(COLL_HIGHLIGHTS) else []
    rings += [o for o in scene.objects
              if any(k in o.name.lower() for k in RING_KEYS) and o not in rings]
    t["rings"] = rings

    t["titles"] = [o for o in scene.objects if o.type == "FONT" and o.name != COUNTER_NAME
                   and any(k in o.name.lower() for k in TITLE_KEYS)]
    excluded = set(rings) | set(t["titles"])

    # 다리 단위 묶기
    bridge_objs = [o for o in top_level(coll_objects(COLL_BRIDGES, scene)) if o not in excluded]
    with_year = [o for o in bridge_objs if "opened" in o and parse_year(o["opened"])]
    units = []
    if with_year:
        by_obj = {}
        for o in with_year:
            u = Unit([o], parse_year(o["opened"]), str(o.get("name", o.name)))
            units.append(u)
            by_obj[o] = u
        # 연도 없는 부속 오브젝트(연도 막대 등)는 가장 가까운 다리에 붙인다
        for o in bridge_objs:
            if o in by_obj:
                continue
            c = obj_center(o)
            nearest = min(units, key=lambda u: xy_dist(u.center, c))
            nearest.objs.append(o)
        units.sort(key=lambda u: (u.year, u.name))
    else:
        if bridge_objs:
            print("  [안내] 다리에 obj['opened']가 없어 이름 순서로 등장시킵니다")
        for o in sorted(bridge_objs, key=lambda x: x.name):
            units.append(Unit([o], None, o.name))
    t["units"] = units

    t["labels"] = [o for o in coll_objects(COLL_LABELS, scene)
                   if o not in excluded and o.name != COUNTER_NAME]
    t["river"] = [o for o in coll_objects(COLL_RIVER, scene) if o not in excluded]
    t["legend"] = [o for o in coll_objects(COLL_LEGEND, scene) if o not in excluded]
    t["lights"] = [o for o in scene.objects if o.type == "LIGHT"]
    return t


# ============================================================
# 카메라 리그
# ============================================================
class CamRig:
    def __init__(self, targets):
        scene = bpy.context.scene
        cam = scene.camera or bpy.data.objects.get(CAMERA_NAME)
        pts = [u.center for u in targets["units"]] + [obj_center(o) for o in targets["river"]]
        if not pts:
            pts = [Vector((0, 0, 0))]
        center = sum(pts, Vector()) / len(pts)
        extent = max([xy_dist(p, center) for p in pts] + [10.0]) * 2

        if cam is None or cam.type != "CAMERA":
            cd = bpy.data.cameras.new(CAMERA_NAME)
            cd.type = "ORTHO"
            cd.ortho_scale = extent * 1.15
            cam = bpy.data.objects.new(CAMERA_NAME, cd)
            scene.collection.objects.link(cam)
            cam.location = center + Vector((-1, -1, 0.9)).normalized() * extent * 1.5
            print("  [안내] 카메라가 없어 새로 만들었습니다")
        scene.camera = cam
        self.cam = cam

        target = bpy.data.objects.get(CAM_TARGET_NAME)
        if target is None:
            target = bpy.data.objects.new(CAM_TARGET_NAME, None)
            target.empty_display_size = 1.0
            (cam.users_collection[0] if cam.users_collection else scene.collection).objects.link(target)
            # 현재 카메라가 보고 있는 지점(시선과 장면 평면의 교점)에 타깃을 둬서 구도를 유지
            d = cam.matrix_world.to_quaternion() @ Vector((0, 0, -1))
            loc = cam.matrix_world.translation
            if abs(d.z) > 1e-4:
                hit = loc + d * ((center.z - loc.z) / d.z)
            else:
                hit = center
            target.location = hit
        self.target = target

        con = next((c for c in cam.constraints if c.name == "HR_TrackTo"), None)
        if con is None:
            con = cam.constraints.new("TRACK_TO")
            con.name = "HR_TrackTo"
        con.target = target
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"

        self.base_target = target.location.copy()
        self.offset = cam.location - target.location
        self.ortho = cam.data.type == "ORTHO"
        self.base_zoom = cam.data.ortho_scale if self.ortho else cam.data.lens
        self.counter = None
        self.counter_base = None   # (화면 위쪽 높이, 스케일)

    def half_height(self):
        d = self.cam.data
        if self.ortho:
            return d.ortho_scale / 2 * (RES_Y / RES_X)
        return 10.0 * math.tan(d.angle_y / 2)

    def view(self, frame, target_pos, factor):
        """타깃 위치 + 줌을 함께 키프레임. 카메라는 타깃과 같이 움직여서 회전이 변하지 않는다."""
        tp = Vector(target_pos)
        ekey(ref_obj(self.target), "location", frame, tuple(tp), "move")
        ekey(ref_obj(self.cam), "location", frame, tuple(tp + self.offset), "move")
        cref = ("CAMERA", self.cam.data.name)
        if self.ortho:
            ekey(cref, "ortho_scale", frame, self.base_zoom * factor, "move")
        else:
            ekey(cref, "lens", frame, self.base_zoom / factor, "move")
        # 카운터 텍스트는 카메라 자식이므로 줌에 맞춰 크기·위치를 같이 보정
        if self.counter is not None:
            h, s = self.counter_base
            r = ref_obj(self.counter)
            ekey(r, "location", frame, (0.0, h * 0.78 * factor, -10.0), "move")
            ekey(r, "scale", frame, (s * factor,) * 3, "move")


# ============================================================
# 애니메이션 구간
# ============================================================
def anim_intro(t):
    s, e = TIMING["intro"]
    # 검은 화면에서 밝아짐: 월드 배경 + 조명
    w = bpy.context.scene.world
    if w and w.node_tree:
        p = _find_input(w.node_tree, "BACKGROUND", "Strength")
        if p:
            r = ("WORLDNT", w.name)
            base = _get_prop(w.node_tree, p)
            ekey(r, p, s, 0.0, "fade")
            ekey(r, p, s + 45, base, "fade")
    for lo in t["lights"]:
        r = ("LIGHT", lo.data.name)
        base = lo.data.energy
        ekey(r, "energy", s, 0.0, "fade")
        ekey(r, "energy", s + 45, base, "fade")
    # 타이틀: 위에서 내려오며 스케일 0→1
    for o in t["titles"]:
        r = ref_obj(o)
        loc, sc = Vector(o.location), tuple(o.scale)
        f0 = s + 10
        reveal(o, f0)
        ekey(r, "location", f0, tuple(loc + Vector((0, 0, TITLE_DROP))), "drop")
        ekey(r, "location", e - 5, tuple(loc), "drop")
        ekey(r, "scale", f0, tuple(v * 0.001 for v in sc), "drop")
        ekey(r, "scale", e - 5, sc, "drop")


def anim_river(t):
    s, e = TIMING["river"]
    for o in t["river"]:
        cu = o.data if o.type == "CURVE" else None
        if cu and (cu.bevel_depth > 0 or cu.extrude > 0 or cu.bevel_mode == "OBJECT"):
            r = ("CURVE", cu.name)
            if RIVER_REVERSE:
                ekey(r, "bevel_factor_start", s, 1.0, "fade")
                ekey(r, "bevel_factor_start", e, 0.0, "fade")
            else:
                ekey(r, "bevel_factor_end", s, 0.0, "fade")
                ekey(r, "bevel_factor_end", e, 1.0, "fade")
        else:
            # 메시(커브를 변환한 강, 둔치, 강북/강남 텍스트)는 페이드인
            fade_in(o, s, e - s, set(t["river"]))


def anim_bridges(t):
    s, e = TIMING["main"]
    units = t["units"]
    if not units:
        return []
    start = s + 5
    avail = e - start - RISE_FRAMES - LABEL_DELAY - FADE_FRAMES
    gaps = []
    for i in range(1, len(units)):
        a, b = units[i - 1].year, units[i].year
        diff = (b - a) if (a is not None and b is not None) else 0
        gaps.append(min(max(diff * GAP_PER_YEAR, GAP_MIN), GAP_MAX))
    factor = min(1.0, avail / sum(gaps)) if gaps and sum(gaps) > 0 else 1.0
    if factor < 1.0:
        print(f"  [안내] 등장 간격을 메인 구간에 맞추려고 {factor:.2f}배로 줄였습니다")
    f = float(start)
    for i, u in enumerate(units):
        if i > 0:
            f += gaps[i - 1] * factor
        u.frame = round(f)
        for o in u.objs:
            r = ref_obj(o)
            reveal(o, u.frame)
            loc = Vector(o.location)
            ekey(r, "location", u.frame, tuple(loc - Vector((0, 0, RISE_DEPTH))), "pop")
            ekey(r, "location", u.frame + RISE_FRAMES, tuple(loc), "move")
            if scale_safe(o):
                sc = tuple(o.scale)
                ekey(r, "scale", u.frame, tuple(v * START_SCALE for v in sc), "pop")
                ekey(r, "scale", u.frame + RISE_FRAMES, sc, "move")
    return units


def anim_labels(t):
    units = [u for u in t["units"] if u.frame is not None]
    group = set(t["labels"])
    for o in t["labels"]:
        u = None
        if "bridge" in o:
            u = next((x for x in units if x.matches(str(o["bridge"]))), None)
        if u is None and units:
            c = obj_center(o)
            u = min(units, key=lambda x: xy_dist(x.center, c))
        f = (u.frame + LABEL_DELAY) if u else TIMING["main"][0]
        fade_in(o, f, FADE_FRAMES, group)


def _load_font():
    for p in (FONT_PATH, FONT_FALLBACK):
        if os.path.exists(p):
            try:
                return bpy.data.fonts.load(p, check_existing=True)
            except RuntimeError:
                pass
    print("  [경고] 한글 폰트를 찾지 못해 기본 폰트를 씁니다 (숫자만 표시하므로 문제 없음)")
    return None


@persistent
def hanriver_counter_handler(scene, depsgraph=None):
    """프레임이 바뀔 때마다 카운터 텍스트를 현재 다리 연도로 갱신 (렌더 중에도 동작)"""
    obj = bpy.data.objects.get(scene.get("_hr_counter_obj", ""))
    frames = scene.get("_hr_counter_frames")
    years = scene.get("_hr_counter_years")
    if obj is None or obj.type != "FONT" or not frames:
        return
    cur = scene.frame_current
    year = years[0]
    for fr, y in zip(frames, years):
        if cur >= fr:
            year = y
        else:
            break
    txt = str(year)
    if obj.data.body != txt:
        obj.data.body = txt


def setup_counter_handler(t, rig):
    scene = bpy.context.scene
    sched = [(u.frame, u.year) for u in t["units"] if u.frame is not None and u.year is not None]
    if not sched:
        print("  [안내] 연도 정보가 없어 카운터를 만들지 않습니다")
        return None
    obj = bpy.data.objects.get(COUNTER_NAME)
    if obj is None:
        cu = bpy.data.curves.new(COUNTER_NAME, "FONT")
        cu.align_x = "CENTER"
        cu.align_y = "CENTER"
        font = _load_font()
        if font:
            cu.font = font
        obj = bpy.data.objects.new(COUNTER_NAME, cu)
        scene.collection.objects.link(obj)
        mat = bpy.data.materials.get("YearCounterMat") or bpy.data.materials.new("YearCounterMat")
        if not mat.node_tree:
            mat.use_nodes = True     # 4.x에서만 필요 (5.x는 항상 노드 사용)
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (1, 1, 1, 1)
            for nm, v in (("Emission Color", (1, 1, 1, 1)), ("Emission Strength", 0.8)):
                if bsdf.inputs.find(nm) >= 0:
                    bsdf.inputs[nm].default_value = v
        cu.materials.append(mat)
    if obj.type != "FONT":
        print(f"  [경고] '{COUNTER_NAME}'가 텍스트가 아니라서 카운터를 건너뜁니다")
        return None
    obj.data.body = str(sched[0][1])
    # 카메라에 붙여 항상 화면 상단에 보이게
    obj.parent = rig.cam
    obj.matrix_parent_inverse.identity()
    obj.rotation_euler = (0, 0, 0)
    h = rig.half_height()
    rig.counter = obj
    rig.counter_base = (h, h * 0.14)
    obj.location = (0, h * 0.78, -10.0)
    obj.scale = (h * 0.14,) * 3
    reveal(obj, TIMING["main"][0])

    scene["_hr_counter_obj"] = obj.name
    scene["_hr_counter_frames"] = [int(f) for f, _ in sched]
    scene["_hr_counter_years"] = [int(y) for _, y in sched]
    # frame_change_pre: 텍스트 body 변경이 같은 프레임 렌더에 반영되는 시점
    bpy.app.handlers.frame_change_pre.append(hanriver_counter_handler)
    hanriver_counter_handler(scene)
    return obj


def anim_camera(t, rig):
    s_main, e_main = TIMING["main"]
    rig.view(FRAME_START, rig.base_target, 1.0)
    rig.view(s_main, rig.base_target, 1.0)          # 인트로·강 구간은 전체 샷 유지
    units = [u for u in t["units"] if u.frame is not None]
    if not units:
        return
    # 서→동 경유점: 다리 중심을 축 방향으로 정렬하고 분위수 위치를 이웃과 평균내 매끄럽게
    pts = sorted((u.center for u in units), key=lambda p: p[WEST_EAST_AXIS])
    n = max(2, min(PAN_POINTS, len(pts)))
    way = []
    for i in range(n):
        idx = round(i * (len(pts) - 1) / (n - 1))
        nb = pts[max(0, idx - 1): idx + 2]
        p = sum(nb, Vector()) / len(nb)
        way.append(Vector((p.x, p.y, rig.base_target.z)))
    f0, f1 = s_main + 20, e_main - 10
    for i, p in enumerate(way):
        rig.view(round(f0 + (f1 - f0) * i / (n - 1)), p, MAIN_ZOOM)


def anim_highlights(t, rig):
    s, e = TIMING["highlight"]
    found = []
    for k in HIGHLIGHT_KEYS:
        u = next((x for x in t["units"] if x.matches(k)), None)
        if u is None:
            print(f"  [경고] 하이라이트 다리 '{k}'를 찾지 못해 건너뜁니다")
        else:
            found.append(u)
    if not found:
        return
    seg = (e - s) // len(found)
    # 링은 가장 가까운 하이라이트 다리에 배정
    ring_map = {id(u): [] for u in found}
    for ring in t["rings"]:
        c = obj_center(ring)
        u = min(found, key=lambda x: xy_dist(x.center, c))
        ring_map[id(u)].append(ring)
    for i, u in enumerate(found):
        fs = s + i * seg
        c = u.center
        tp = (c.x, c.y, rig.base_target.z)
        rig.view(fs + 12, tp, HL_ZOOM)
        rig.view(fs + seg - 6, tp, HL_ZOOM)
        for ring in ring_map[id(u)]:
            reveal(ring, fs + 8)
            ensure_unique_materials(ring)
            for r, p in emission_paths(ring):
                ekey(r, p, fs + 8, 0.0, "fade")
                ekey(r, p, fs + 18, 5.0, "fade")
                ekey(r, p, fs + 30, 2.0, "fade")


def anim_outro(t, rig):
    s, e = TIMING["outro"]
    hold = e - 30                                   # 마지막 30f 정지
    rig.view(hold, rig.base_target, 1.0)
    rig.view(e, rig.base_target, 1.0)
    group = set(t["legend"])
    for o in t["legend"]:
        fade_in(o, s + 5, 15, group)


# ============================================================
# 렌더 설정
# ============================================================
def _abs_output_dir():
    if OUTPUT_DIR.startswith("//") and not bpy.data.filepath:
        d = os.path.join(os.path.expanduser("~"), "hanriver_render")
        print(f"  [안내] .blend가 저장되지 않아 출력 폴더를 {d} 로 바꿉니다")
        return d
    return bpy.path.abspath(OUTPUT_DIR)


def _set_engine(scene):
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):   # 4.2~4.x / 5.x
        try:
            scene.render.engine = eng
            return eng
        except TypeError:
            continue
    return scene.render.engine


def _set_media(ims, media):
    if hasattr(ims, "media_type"):   # 5.x
        try:
            ims.media_type = media
        except TypeError:
            pass


def set_ffmpeg(scene, filepath):
    ims = scene.render.image_settings
    _set_media(ims, "VIDEO")
    ims.file_format = "FFMPEG"
    ff = scene.render.ffmpeg
    ff.format = "MPEG4"
    ff.codec = "H264"
    ff.constant_rate_factor = "HIGH"
    ff.ffmpeg_preset = "GOOD"
    try:
        ff.audio_codec = "NONE"
    except TypeError:
        pass
    scene.render.filepath = filepath


def setup_render():
    scene = bpy.context.scene
    r = scene.render
    eng = _set_engine(scene)
    r.fps, r.fps_base = FPS, 1.0
    r.resolution_x, r.resolution_y, r.resolution_percentage = RES_X, RES_Y, 100
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END
    if hasattr(r, "use_motion_blur"):
        r.use_motion_blur = True
        r.motion_blur_shutter = 0.5
    elif hasattr(scene.eevee, "use_motion_blur"):
        scene.eevee.use_motion_blur = True
        scene.eevee.motion_blur_shutter = 0.5
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        pass
    r.use_lock_interface = True       # 렌더 중 핸들러가 데이터를 바꿀 때 안전

    out = _abs_output_dir()
    frames_dir = os.path.join(out, FRAMES_SUBDIR)
    os.makedirs(frames_dir, exist_ok=True)
    ims = r.image_settings
    _set_media(ims, "IMAGE")
    ims.file_format = "PNG"
    ims.color_mode = "RGB"
    r.filepath = os.path.join(frames_dir, "frame_")
    r.use_file_extension = True
    r.use_overwrite = False           # 이미 렌더된 프레임은 건너뜀 → 끊겨도 이어서 렌더
    r.use_placeholder = True
    return eng, out, frames_dir


def build_mp4_scene(frames_dir, out_dir):
    """PNG 시퀀스를 비디오 시퀀서에 올려 MP4로 인코딩하는 별도 씬"""
    files = sorted(f for f in os.listdir(frames_dir) if f.lower().endswith(".png"))
    if not files:
        print(f"  [안내] {frames_dir} 에 PNG가 없어 MP4 씬은 렌더 후 다시 실행하세요")
        return None
    src = bpy.context.scene
    old = bpy.data.scenes.get(MP4_SCENE_NAME)
    if old:
        bpy.data.scenes.remove(old)
    sc = bpy.data.scenes.new(MP4_SCENE_NAME)
    se = sc.sequence_editor_create()
    strips = getattr(se, "strips", None)
    if strips is None:
        strips = se.sequences          # 4.2~4.3
    st = strips.new_image(name="frames", filepath=os.path.join(frames_dir, files[0]),
                          channel=1, frame_start=1)
    for f in files[1:]:
        st.elements.append(f)
    sc.frame_start, sc.frame_end = 1, len(files)
    sc.render.fps, sc.render.fps_base = src.render.fps, 1.0
    sc.render.resolution_x, sc.render.resolution_y = RES_X, RES_Y
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "Standard"   # PNG에 이미 AgX가 적용됐으므로 이중 적용 방지
    set_ffmpeg(sc, os.path.join(out_dir, MP4_NAME))
    return sc


# ============================================================
# 실행
# ============================================================
def main():
    print("\n=== 한강 다리 애니메이션 설정 ===")
    removed = clear_script_keys()
    if removed:
        print(f"  이전 실행 키프레임 {removed}개 채널 제거, 원래 값 복원")
    _registry.clear()
    _stats["objects"].clear()
    _stats["keys"] = 0

    t = find_targets()
    print(f"  대상: 다리 {len(t['units'])}개, 라벨 {len(t['labels'])}, 강 {len(t['river'])}, "
          f"범례 {len(t['legend'])}, 타이틀 {len(t['titles'])}, 링 {len(t['rings'])}, 조명 {len(t['lights'])}")

    rig = CamRig(t)
    anim_intro(t)
    anim_river(t)
    anim_bridges(t)
    anim_labels(t)
    setup_counter_handler(t, rig)
    anim_camera(t, rig)
    anim_highlights(t, rig)
    anim_outro(t, rig)
    eng, out, frames_dir = setup_render()
    save_registry()

    scene = bpy.context.scene
    scene.frame_set(FRAME_START)

    print("  구간별 프레임:")
    for k, (a, b) in TIMING.items():
        print(f"    {k:<10} {a:>4} ~ {b:<4}f")
    for u in t["units"]:
        if u.frame is not None:
            print(f"    - {u.frame:>4}f  {u.year or '----'}  {u.name}")
    print(f"  애니메이션 적용 오브젝트 {len(_stats['objects'])}개, 키프레임 {_stats['keys']}개")
    print(f"  엔진 {eng}, 출력 {frames_dir}")

    if RENDER_NOW:
        print("  PNG 시퀀스 렌더 시작...")
        bpy.ops.render.render(animation=True)
    if MAKE_MP4:
        sc = build_mp4_scene(frames_dir, out)
        if sc and RENDER_NOW:
            print("  MP4 인코딩 시작...")
            bpy.ops.render.render(animation=True, scene=sc.name)
        elif sc:
            print(f"  MP4 씬 '{sc.name}' 준비 완료 — 그 씬에서 Render Animation 하면 인코딩됩니다")
    print("=== 완료 ===\n")


if __name__ == "__main__":
    main()