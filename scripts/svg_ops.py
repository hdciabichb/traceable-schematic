#!/usr/bin/env python3
"""Source-preserving operations on an *existing* editable SVG.

Commands:
  edit   Apply scoped edits by existing element id with old-value guards.
  audit  Inventory ids, texts, connectors, markers, legend-vs-usage checks.
  ports  Check where directed connectors really start/end (root viewBox units).

Standard library only. No browser needed: geometry is read from the SVG tree.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
ET.register_namespace("sodipodi", "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd")

TEXT_TAGS = {"text", "tspan"}
SHAPE_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "use"}


class SvgIssue(Exception):
    pass


def local(tag):
    return tag.split("}", 1)[-1] if isinstance(tag, str) else ""


def load(path):
    try:
        return ET.parse(str(path))
    except ET.ParseError as exc:
        raise SvgIssue(f"SVG 解析失败 {path}: {exc}") from exc


def write(tree, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(str(path), encoding="utf-8", xml_declaration=True)
    return path


def sha256(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


def by_id(root):
    mapping = {}
    duplicates = []
    for node in root.iter():
        identifier = node.get("id")
        if identifier:
            if identifier in mapping:
                duplicates.append(identifier)
            mapping[identifier] = node
    return mapping, duplicates


# --------------------------------------------------------------------------
# transforms and geometry (root viewBox units)
# --------------------------------------------------------------------------

def parse_transform(value):
    """Return 2x3 matrix [a,b,c,d,e,f] for translate/scale/matrix/rotate chains."""
    matrix = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    if not value:
        return matrix

    def multiply(m1, m2):
        a1, b1, c1, d1, e1, f1 = m1
        a2, b2, c2, d2, e2, f2 = m2
        return [
            a1 * a2 + c1 * b2,
            b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2,
            b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1,
            b1 * e2 + d1 * f2 + f1,
        ]

    for name, raw in re.findall(r"(translate|scale|matrix|rotate)\s*\(([^)]*)\)", value):
        numbers = [float(x) for x in re.split(r"[,\s]+", raw.strip()) if x]
        if name == "translate":
            step = [1, 0, 0, 1, numbers[0] if numbers else 0, numbers[1] if len(numbers) > 1 else 0]
        elif name == "scale":
            sx = numbers[0] if numbers else 1
            sy = numbers[1] if len(numbers) > 1 else sx
            step = [sx, 0, 0, sy, 0, 0]
        elif name == "rotate":
            angle = math.radians(numbers[0] if numbers else 0)
            cx = numbers[1] if len(numbers) > 2 else 0
            cy = numbers[2] if len(numbers) > 2 else 0
            cos, sin = math.cos(angle), math.sin(angle)
            step = [cos, sin, -sin, cos, cx - cx * cos + cy * sin, cy - cx * sin - cy * cos]
        else:
            step = numbers[:6] + [0, 0, 0, 1, 0, 0][len(numbers):6]
            step = [float(x) for x in (numbers + [1, 0, 0, 1, 0, 0])[:6]]
        matrix = multiply(matrix, step)
    return matrix


def apply(matrix, x, y):
    a, b, c, d, e, f = matrix
    return a * x + c * y + e, b * x + d * y + f


def parent_map(root):
    return {child: parent for parent in root.iter() for child in parent}


def element_matrix(node, parents):
    matrix = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    chain = []
    current = node
    while current is not None:
        chain.append(current)
        current = parents.get(current)
    for item in reversed(chain):
        matrix = _mul(matrix, parse_transform(item.get("transform")))
    return matrix


def _mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return [
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    ]


def float_attr(node, name, default=0.0):
    raw = node.get(name)
    if raw is None:
        return default
    try:
        return float(re.sub(r"[a-zA-Z%]+$", "", raw.strip()))
    except ValueError:
        return default


def points_of(node):
    raw = node.get("points") or ""
    numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", raw)]
    return list(zip(numbers[0::2], numbers[1::2]))


def raw_bbox(node, parents):
    tag = local(node.tag)
    if tag == "rect":
        x, y = float_attr(node, "x"), float_attr(node, "y")
        w, h = float_attr(node, "width"), float_attr(node, "height")
        pts = [(x, y), (x + w, y + h)]
    elif tag in {"circle", "ellipse"}:
        cx, cy = float_attr(node, "cx"), float_attr(node, "cy")
        rx = float_attr(node, "r") if tag == "circle" else float_attr(node, "rx")
        ry = float_attr(node, "r") if tag == "circle" else float_attr(node, "ry")
        pts = [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    elif tag == "line":
        pts = [(float_attr(node, "x1"), float_attr(node, "y1")), (float_attr(node, "x2"), float_attr(node, "y2"))]
    elif tag in {"polyline", "polygon"}:
        pts = points_of(node) or [(0, 0)]
    elif tag == "path":
        numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", node.get("d") or "")]
        pts = list(zip(numbers[0::2], numbers[1::2])) or [(0, 0)]
    elif tag in {"text", "tspan"}:
        leaves = [child for child in node if local(child.tag) == "tspan"] if tag == "text" else []
        if not leaves:
            leaves = [node]
        pts = []
        for leaf in leaves:
            x = float_attr(leaf, "x", float_attr(node, "x", 0.0))
            y = float_attr(leaf, "y", float_attr(node, "y", 0.0))
            size = float_attr(leaf, "font-size") or float_attr(node, "font-size", 0.0) or 16.0
            text = "".join(leaf.itertext())
            width = sum(size * (1.0 if ord(ch) > 0x2E80 else 0.56) for ch in text)
            anchor = leaf.get("text-anchor") or node.get("text-anchor", "start")
            x0 = x - width / 2 if anchor == "middle" else (x - width if anchor == "end" else x)
            pts.extend([(x0, y - size * 0.62), (x0 + width, y + size * 0.62)])
    else:
        pts = []
        for child in node:
            child_box = raw_bbox(child, parents)
            if child_box:
                pts.extend([(child_box[0], child_box[1]), (child_box[2], child_box[3])])
        if not pts and node.get("x") and node.get("y"):
            x, y = float_attr(node, "x"), float_attr(node, "y")
            pts = [(x, y), (x, y)]
        if not pts:
            return None
    if not pts:
        return None
    (x1, y1), (x2, y2) = pts[0], pts[-1] if len(pts) > 1 else pts[0]
    xs = [p[0] for p in pts] + [x1, x2]
    ys = [p[1] for p in pts] + [y1, y2]
    return min(xs), min(ys), max(xs), max(ys)


def root_bbox(node, parents):
    """Bounding box of node in root coordinates (ignores own transform for shapes)."""
    tag = local(node.tag)
    box = raw_bbox(node, parents)
    if not box:
        return None
    matrix = element_matrix(node, parents)
    corners = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
    mapped = [apply(matrix, x, y) for x, y in corners]
    xs = [p[0] for p in mapped]
    ys = [p[1] for p in mapped]
    return min(xs), min(ys), max(xs), max(ys)


def connector_endpoints(node, parents):
    """(start, end) of a connector in root coordinates."""
    tag = local(node.tag)
    if tag == "line":
        pts = [(float_attr(node, "x1"), float_attr(node, "y1")), (float_attr(node, "x2"), float_attr(node, "y2"))]
    elif tag in {"polyline", "polygon"}:
        pts = points_of(node)
    elif tag == "path":
        numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", node.get("d") or "")]
        pts = list(zip(numbers[0::2], numbers[1::2]))
    else:
        pts = []
    if len(pts) < 2:
        return None
    matrix = element_matrix(node, parents)
    return apply(matrix, *pts[0]), apply(matrix, *pts[-1])


def marker_refs(node):
    refs = {}
    for key in ("marker-start", "marker-mid", "marker-end"):
        value = node.get(key)
        if value:
            match = re.search(r"url\(#([^)]+)\)", value)
            refs[key] = match.group(1) if match else value
    style = node.get("style") or ""
    for key in ("marker-start", "marker-mid", "marker-end"):
        match = re.search(key + r"\s*:\s*url\(#([^)]+)\)", style)
        if match and key not in refs:
            refs[key] = match.group(1)
    return refs


# --------------------------------------------------------------------------
# edit
# --------------------------------------------------------------------------

def text_nodes(node):
    """Visible <text> descendants; <title>/<desc> metadata is excluded."""
    if local(node.tag) == "text":
        return [node]
    return [child for child in node.iter() if local(child.tag) == "text"]


def element_text(node):
    visible = text_nodes(node)
    if not visible:
        return norm("".join(node.itertext()))
    return norm(" ".join(" ".join(child.itertext()) for child in visible))


def set_element_text(node, value):
    """Replace the visible text, keeping a single tspan when one exists."""
    tsps = [child for child in node if local(child.tag) == "tspan"]
    if local(node.tag) == "tspan":
        node.text = value
        return
    if tsps:
        first = tsps[0]
        first.text = value
        for child in tsps[1:]:
            node.remove(child)
        if node.text and not node.text.strip():
            node.text = None
        return
    node.text = value


def apply_edits(source, plan, target, log_path):
    """Programmatic core of `edit`: returns the log dict, raises SvgIssue on any guard failure."""
    source, target, log_path = Path(source), Path(target), Path(log_path)
    if source.resolve() == target.resolve():
        raise SvgIssue("不得覆盖原稿：输出必须写到另一个文件，保留原始来源。")
    tree = load(source)
    root = tree.getroot()
    nodes, duplicates = by_id(root)
    if duplicates:
        raise SvgIssue("SVG 中存在重复 id，无法安全定位：" + ", ".join(sorted(set(duplicates))))
    edits = plan.get("edits", plan if isinstance(plan, list) else [])
    protected = list(plan.get("protected", [])) if isinstance(plan, dict) else []
    before_snapshot = {pid: ET.tostring(nodes[pid], encoding="unicode") for pid in protected if pid in nodes}
    missing_protected = [pid for pid in protected if pid not in nodes]
    if missing_protected:
        raise SvgIssue("protected 引用了不存在的 id：" + ", ".join(missing_protected))
    parents = parent_map(root)
    log = []
    for index, edit in enumerate(edits):
        identifier = edit.get("id")
        if identifier not in nodes:
            raise SvgIssue(f"edits[{index}] 引用了不存在的 id：{identifier}")
        node = nodes[identifier]
        field = edit.get("field", "text")
        old = edit.get("old")
        new = edit.get("new")
        if new is None:
            raise SvgIssue(f"edits[{index}] 缺少 new")
        actual_before = element_text(node) if field == "text" else (node.get(field) or "")
        if old is None:
            raise SvgIssue(f"edits[{index}] 缺少 old（必须给出原值才能确认改的是同一对象）")
        if field == "text":
            visible = text_nodes(node)
            if local(node.tag) not in TEXT_TAGS:
                if len(visible) != 1:
                    raise SvgIssue(f"edits[{index}] id={identifier} 含 {len(visible)} 个文本对象，请直接指向具体 text/tspan 的 id")
                node = visible[0]
                actual_before = element_text(node)
            if norm(str(old)) != norm(actual_before):
                raise SvgIssue(f"edits[{index}] 原值与文件不符 id={identifier}: 期望 {old!r}，实际 {actual_before!r}")
            set_element_text(node, str(new))
        else:
            if str(old) != actual_before:
                raise SvgIssue(f"edits[{index}] 原值与文件不符 id={identifier} field={field}: 期望 {old!r}，实际 {actual_before!r}")
            node.set(field, str(new))
        bbox = root_bbox(node, parents)
        log.append({
            "index": index,
            "id": identifier,
            "field": field,
            "old": old,
            "new": new,
            "source": edit.get("source", ""),
            "reason": edit.get("reason", ""),
            "bbox_root": [round(v, 2) for v in bbox] if bbox else None,
            "status": "applied",
        })
    for pid, snapshot in before_snapshot.items():
        if ET.tostring(nodes[pid], encoding="unicode") != snapshot:
            raise SvgIssue(f"被保护对象被改动：{pid}")
    write(tree, target)
    report = {
        "schema_version": "1.0",
        "source": str(source),
        "output": str(target),
        "source_sha256": sha256(source),
        "output_sha256": sha256(target),
        "viewBox": root.get("viewBox"),
        "protected": protected,
        "protected_unchanged": True,
        "change_count": len(log),
        "changes": log,
        "note": "改后必须重新导出预览；未列出的对象保持原 ID 与几何。",
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def edit_command(args):
    report = apply_edits(args.svg, json.loads(Path(args.plan).read_text(encoding="utf-8")), args.out, args.log)
    print(json.dumps({"status": "edited", "changes": report["change_count"], "out": str(args.out), "log": args.log}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------
# scale-bar: numeric edits driven by a real axis (data -> y/height)
# --------------------------------------------------------------------------

def _decimal(value):
    from decimal import Decimal

    return Decimal(str(value))


def _interp_y(ticks, value):
    """Map a data value to a y coordinate on a linear axis given by ticks."""
    points = sorted(((_decimal(item[0]), float(item[1])) for item in ticks), key=lambda pair: pair[0])
    if len(points) < 2:
        raise SvgIssue("ticks 至少需要两个 [数据值, y] 点")
    for (v1, y1), (v2, y2) in zip(points, points[1:]):
        if v2 == v1:
            raise SvgIssue("ticks 中出现重复数据值")
        if y1 == y2:
            raise SvgIssue("ticks 中两条刻度 y 相同，无法确定比例")
    values = [pair[0] for pair in points]
    if value < values[0] or value > values[-1]:
        raise SvgIssue(f"数值 {value} 超出刻度范围 [{values[0]}, {values[-1]}]，不做外推")
    for (v1, y1), (v2, y2) in zip(points, points[1:]):
        if v1 <= value <= v2:
            ratio = float((value - v1) / (v2 - v1))
            return y1 + (y2 - y1) * ratio
    raise SvgIssue("无法在 ticks 中定位数值")


def _fmt(number):
    text = f"{float(number):.2f}".rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def scale_bar_command(args):
    source, target = Path(args.svg), Path(args.out)
    if source.resolve() == target.resolve():
        raise SvgIssue("不得覆盖原稿：请输出到另一个文件。")
    tree = load(source)
    root = tree.getroot()
    nodes, duplicates = by_id(root)
    if duplicates:
        raise SvgIssue("SVG 中存在重复 id：" + ", ".join(sorted(set(duplicates))))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    protected = list(plan.get("protected", []))
    before = {pid: ET.tostring(nodes[pid], encoding="unicode") for pid in protected if pid in nodes}
    missing = [pid for pid in protected if pid not in nodes]
    if missing:
        raise SvgIssue("protected 引用了不存在的 id：" + ", ".join(missing))
    parents = parent_map(root)
    log = []
    for index, edit in enumerate(plan.get("edits", [])):
        identifier = edit.get("id")
        if identifier not in nodes:
            raise SvgIssue(f"edits[{index}] 引用了不存在的 id：{identifier}")
        node = nodes[identifier]
        tag = local(node.tag)
        if tag not in {"rect"}:
            raise SvgIssue(f"edits[{index}] 目标 {identifier} 是 <{tag}>，scale-bar 只支持 rect 柱形")
        old = edit.get("old")
        if not isinstance(old, dict) or "y" not in old or "height" not in old:
            raise SvgIssue(f"edits[{index}] 必须给出 old={{'y': 原值, 'height': 原值}}")
        actual = {"y": node.get("y") or "", "height": node.get("height") or ""}
        if _fmt_compare(actual["y"], old["y"]) is False or _fmt_compare(actual["height"], old["height"]) is False:
            raise SvgIssue(f"edits[{index}] 原值与文件不符 id={identifier}: 期望 y={old['y']!r},height={old['height']!r}；实际 y={actual['y']!r},height={actual['height']!r}")
        value = _decimal(edit["value"])
        ticks = edit.get("ticks")
        if not ticks:
            raise SvgIssue(f"edits[{index}] 缺少 ticks=[[数据值, y], ...]")
        baseline = float(edit["baseline"])
        new_y = _interp_y(ticks, value)
        new_height = baseline - new_y
        if new_height <= 0:
            raise SvgIssue(f"edits[{index}] 计算得到 height={new_height:.2f} ≤ 0（baseline={baseline}，new_y={new_y:.2f}），请检查 ticks 方向与基线")
        node.set("y", _fmt(new_y))
        node.set("height", _fmt(new_height))
        box = root_bbox(node, parents)
        log.append({
            "index": index, "id": identifier, "field": "bar",
            "value": str(value), "ticks": ticks, "baseline": baseline,
            "old": {"y": actual["y"], "height": actual["height"]},
            "new": {"y": node.get("y"), "height": node.get("height")},
            "source": edit.get("source", ""), "reason": edit.get("reason", ""),
            "bbox_root": [round(v, 2) for v in box] if box else None,
            "status": "applied",
        })
    for pid, snapshot in before.items():
        if ET.tostring(nodes[pid], encoding="unicode") != snapshot:
            raise SvgIssue(f"被保护对象被改动：{pid}")
    write(tree, target)
    report = {
        "schema_version": "1.0", "source": str(source), "output": str(target),
        "source_sha256": sha256(source), "output_sha256": sha256(target),
        "protected": protected, "protected_unchanged": True,
        "change_count": len(log), "changes": log,
        "note": "线性轴 y = interp(value; ticks)，height = baseline − y；不适用于对数轴或堆叠图，须按实际坐标重算。",
    }
    Path(args.log).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "scaled", "changes": len(log), "out": str(target), "log": args.log}, ensure_ascii=False))
    return 0


def _fmt_compare(actual, expected):
    """Compare numeric strings tolerant of formatting (120 vs 120.0) but exact when non-numeric."""
    try:
        return abs(float(actual) - float(expected)) < 1e-9 and str(expected) != ""
    except (TypeError, ValueError):
        return actual == str(expected)


# --------------------------------------------------------------------------
# audit / ports
# --------------------------------------------------------------------------

def svg_inventory(path):
    tree = load(path)
    root = tree.getroot()
    if local(root.tag) != "svg":
        raise SvgIssue("根元素不是 <svg>")
    nodes, duplicates = by_id(root)
    parents = parent_map(root)

    def owner_id(node):
        current = node
        while current is not None:
            if current.get("id"):
                return current.get("id")
            current = parents.get(current)
        return None

    texts, connectors, shapes = [], [], []
    for node in root.iter():
        tag = local(node.tag)
        identifier = node.get("id")
        parent_id = owner_id(parents.get(node)) if parents.get(node) is not None else None
        if tag == "text":
            box = root_bbox(node, parents)
            texts.append({"id": identifier, "owner_id": parent_id, "text": element_text(node),
                          "bbox": [round(v, 2) for v in box] if box else None})
        if tag in {"line", "polyline", "polygon", "path"}:
            refs = marker_refs(node)
            endpoints = connector_endpoints(node, parents)
            if refs or (tag in {"line", "polyline"} and endpoints and _is_connector_like(node, parents)):
                connectors.append({
                    "id": identifier,
                    "owner_id": parent_id,
                    "tag": tag,
                    "start": [round(v, 2) for v in endpoints[0]] if endpoints else None,
                    "end": [round(v, 2) for v in endpoints[1]] if endpoints else None,
                    "markers": refs,
                    "source_hint": node.get("data-source") or (parents.get(node).get("data-source") if parents.get(node) is not None else None),
                    "target_hint": node.get("data-target") or (parents.get(node).get("data-target") if parents.get(node) is not None else None),
                })
        if tag in SHAPE_TAGS:
            box = root_bbox(node, parents)
            color = node.get("fill") or ""
            shapes.append({"id": identifier, "owner_id": parent_id, "tag": tag, "fill": color,
                           "stroke": node.get("stroke") or "",
                           "bbox": [round(v, 2) for v in box] if box else None})
    markers = sorted({m for c in connectors for m in c["markers"].values()})
    defined = sorted(m.get("id") for m in root.iter() if local(m.tag) == "marker" and m.get("id"))
    issues = []
    for name in markers:
        if name not in defined:
            issues.append({"code": "marker_undefined", "message": f"连接器引用未定义的 marker：{name}"})
    for name in defined:
        if name not in markers:
            issues.append({"code": "marker_unused", "message": f"定义了但没有任何连接器使用的 marker：{name}"})
    fills = sorted({shape["fill"] for shape in shapes if shape["fill"] and shape["fill"] not in ("none", "#FFFFFF", "white")})
    strokes = sorted({shape["stroke"] for shape in shapes if shape["stroke"] and shape["stroke"] not in ("none", "#FFFFFF", "white")})
    return {
        "file": str(path),
        "sha256": sha256(path),
        "viewBox": root.get("viewBox"),
        "width": root.get("width"),
        "height": root.get("height"),
        "ids": {k: local(v.tag) for k, v in nodes.items()},
        "duplicate_ids": sorted(set(duplicates)),
        "texts": texts,
        "connectors": connectors,
        "shapes": shapes,
        "fill_colors_used": fills,
        "stroke_colors_used": strokes,
        "markers_defined": defined,
        "markers_used": markers,
        "issues": issues,
    }


def _is_connector_like(node, parents):
    style = node.get("style") or ""
    if "marker" in style:
        return True
    parent = parents.get(node)
    if parent is not None and parent.get("id", "").startswith(("relation", "edge", "connector")):
        return True
    if node.get("data-source") or node.get("data-relation-type"):
        return True
    return node.get("stroke") not in (None, "none") and node.get("fill") in (None, "none") and local(node.tag) in {"line", "polyline"}


def audit_command(args):
    report = svg_inventory(args.svg)
    if args.ports:
        expectations = json.loads(Path(args.ports).read_text(encoding="utf-8"))
        report["ports"] = check_ports(args.svg, expectations)
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "texts": len(report["texts"]),
        "connectors": len(report["connectors"]),
        "markers_defined": report["markers_defined"],
        "duplicate_ids": report["duplicate_ids"],
        "issues": report["issues"],
        "ports": [{"id": p["id"], "status": p["status"]} for p in report.get("ports", []) if "id" in p],
    }, ensure_ascii=False))
    return 0


def check_ports(svg_path, expectations):
    tree = load(svg_path)
    root = tree.getroot()
    nodes, duplicates = by_id(root)
    if duplicates:
        raise SvgIssue("SVG 中存在重复 id：" + ", ".join(sorted(set(duplicates))))
    parents = parent_map(root)
    results = []
    for item in expectations:
        identifier = item.get("id")
        tolerance = float(item.get("tolerance", 3.0))
        entry = {"id": identifier, "source": item.get("source", ""), "tolerance": tolerance}
        node = nodes.get(identifier)
        if node is None:
            entry.update(status="missing_connector", detail=f"找不到连接器 id={identifier}")
            results.append(entry)
            continue
        connector_node = node
        if local(node.tag) not in {"line", "polyline", "path"}:
            descendants = [child for child in node.iter() if local(child.tag) in {"line", "polyline", "path"}]
            if descendants:
                connector_node = max(descendants, key=lambda child: len(points_of(child)) if local(child.tag) in {"polyline", "polygon"} else 1)
        endpoints = connector_endpoints(connector_node, parents)
        if not endpoints:
            entry.update(status="not_a_connector", detail="该对象不是可测量端点的 line/polyline/path，且组内没有连接器")
            results.append(entry)
            continue
        node = connector_node
        start, end = endpoints
        refs = marker_refs(node)
        if "marker-end" in refs:
            tail, tip = start, end
        elif "marker-start" in refs:
            tail, tip = end, start
        else:
            # Explicit symbol geometry (no <marker>): a sibling/descendant element
            # with class="relation-symbol" inside the same connector group marks
            # the arrow tip at the path end.
            symbol = None
            parent = parents.get(node)
            if parent is not None:
                for descendant in parent.iter():
                    if (descendant.get("class") or "") == "relation-symbol":
                        symbol = descendant.get("data-marker") or "arrow"
                        break
            if symbol:
                tail = start
                depth = 0.0 if symbol == "bar" else (11.0 if symbol == "open" else 12.0)
                points = points_of(connector_node) if local(connector_node.tag) in {"polyline", "polygon"} else []
                if depth and len(points) >= 2:
                    matrix = element_matrix(connector_node, parents)
                    p0, p1 = apply(matrix, *points[-2]), apply(matrix, *points[-1])
                    length = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) or 1.0
                    tip = (end[0] + (p1[0] - p0[0]) / length * depth, end[1] + (p1[1] - p0[1]) / length * depth)
                else:
                    tip = end
            else:
                tail, tip = None, None
        entry["observed"] = {"start": [round(v, 2) for v in start], "end": [round(v, 2) for v in end], "markers": refs}

        def anchor_point(spec):
            if not isinstance(spec, dict):
                return None
            target = nodes.get(spec.get("id"))
            if target is None:
                return None
            box = root_bbox(target, parents)
            if not box:
                return None
            u, v = spec.get("anchor", [0.5, 0.5])
            return (box[0] + u * (box[2] - box[0]), box[1] + v * (box[3] - box[1]))

        from_point = anchor_point(item.get("from"))
        to_point = anchor_point(item.get("to"))
        problems = []
        if from_point is None:
            problems.append("from 锚点无法定位")
        if to_point is None:
            problems.append("to 锚点无法定位")
        if tail is not None and from_point is not None:
            d_from = math.hypot(tail[0] - from_point[0], tail[1] - from_point[1])
            entry["distance_from"] = round(d_from, 2)
            if d_from > tolerance:
                problems.append(f"起点距 from 锚点 {d_from:.1f} > 容差 {tolerance}")
        if tip is not None and to_point is not None:
            d_to = math.hypot(tip[0] - to_point[0], tip[1] - to_point[1])
            entry["distance_to"] = round(d_to, 2)
            if d_to > tolerance:
                problems.append(f"箭头端点距 to 锚点 {d_to:.1f} > 容差 {tolerance}")
        if tail is None:
            problems.append("没有 marker-start/marker-end，无法从几何判断方向（可能是路径绘制的箭头，需目视）")
        entry["status"] = "pass" if not problems else "review"
        if problems:
            entry["detail"] = "；".join(problems)
        results.append(entry)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    edit = sub.add_parser("edit", help="按已存在 id 做带原值守卫的局部修改，保留其余对象")
    edit.add_argument("svg")
    edit.add_argument("plan")
    edit.add_argument("out")
    edit.add_argument("--log", required=True)
    edit.set_defaults(function=edit_command)
    scale_bar = sub.add_parser("scale-bar", help="按真实数据与线性刻度重算 rect 柱高（带原值守卫）")
    scale_bar.add_argument("svg")
    scale_bar.add_argument("plan")
    scale_bar.add_argument("out")
    scale_bar.add_argument("--log", required=True)
    scale_bar.set_defaults(function=scale_bar_command)
    audit = sub.add_parser("audit", help="清点 SVG 的 id、文字、连接器与 marker")
    audit.add_argument("svg")
    audit.add_argument("--out")
    audit.add_argument("--ports", help="端口期望 JSON；核查箭头实际起终点")
    audit.set_defaults(function=audit_command)
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except SvgIssue as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
