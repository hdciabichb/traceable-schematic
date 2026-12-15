#!/usr/bin/env python3
"""Deterministic, evidence-linked scientific relationship schematics.

Python 3.10+ standard library is sufficient for validation, SVG, diff and result
packaging. PNG/PDF/EPS/TIFF export uses an available local backend.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import warnings
import zlib

TOOL_NAME = "traceable-schematic"
TOOL_VERSION = "2.2.0"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm"}
INCOMPLETE_CODES = {
    "evidence_missing",
    "evidence_reference",
    "source_missing",
    "quote_mismatch",
    "source_sha256_mismatch",
}
PALETTE = {
    "background": "#FFFFFF",
    "text": "#1A1A1A",
    "muted": "#666666",
    "stimulus": "#E69F00",
    "receptor": "#56B4E9",
    "protein": "#009E73",
    "process": "#0072B2",
    "outcome": "#D55E00",
    "uncertain": "#CC79A7",
    "default": "#0072B2",
}
RELATIONS = {
    "activates": {"directed": True, "marker": "arrow", "dash": "", "label": "激活", "color": "#0072B2"},
    "inhibits": {"directed": True, "marker": "bar", "dash": "", "label": "抑制", "color": "#D55E00"},
    "phosphorylates": {"directed": True, "marker": "arrow", "dash": "", "label": "磷酸化", "color": "#009E73"},
    "transports": {"directed": True, "marker": "arrow", "dash": "", "label": "转运", "color": "#0072B2"},
    "produces": {"directed": True, "marker": "arrow", "dash": "", "label": "生成", "color": "#0072B2"},
    "precedes": {"directed": True, "marker": "open", "dash": "", "label": "先于", "color": "#666666"},
    "binds": {"directed": False, "marker": "", "dash": "", "label": "结合", "color": "#009E73"},
    "associated_with": {"directed": False, "marker": "", "dash": "6 4", "label": "关联", "color": "#666666"},
    "unknown": {"directed": True, "marker": "open", "dash": "5 4", "label": "关系未定", "color": "#CC79A7"},
}
STATUSES = {"supported", "uncertain", "conflicted"}

# CJK-capable families probed in order only when the configured family cannot
# cover a character. Names are platform-typical only; availability is detected
# at run time and recorded, never assumed.
CJK_FONT_CANDIDATES = (
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Noto Sans SC",
    "PingFang SC",
    "Hiragino Sans GB",
    "SimHei",
    "WenQuanYi Zen Hei",
    "Arial Unicode MS",
)

FALLBACK_FONT_CANDIDATES = ("DejaVu Sans", "Liberation Sans", "Arial")
FONT_PROBE_SAMPLE = "科学示意 α β γ ± ~ ↑ ↓ ×"


class ToolError(Exception):
    pass


def canonical_json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def data_hash(data):
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def normalize_text(value):
    """Normalise text before quote matching, tolerating real PDF artefacts.

    Ligatures (ﬁ/ﬃ), non-breaking or thin spaces, soft hyphens and end-of-line
    hyphenation all appear in extracted paper text; comparing raw strings would
    reject a quote a human can see verbatim on the page.
    """
    text = unicodedata.normalize("NFKC", value or "")
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", text)
    # A soft hyphen marks a word broken across lines: join without the hyphen.
    text = re.sub(r"\u00ad\s*\n\s*", "", text)
    text = text.replace("\u00ad", "")
    # A real hyphen at a line break is part of the word: keep it, drop the break.
    text = re.sub(r"-\s*\n\s*", "-", text)
    return re.sub(r"\s+", " ", text).strip()


def mix_with_white(color, fraction=0.86):
    color = color.lstrip("#")
    if len(color) != 6:
        return "#F4F7FA"
    rgb = [int(color[i:i + 2], 16) for i in (0, 2, 4)]
    pale = [round(channel * (1 - fraction) + 255 * fraction) for channel in rgb]
    return "#" + "".join(f"{channel:02X}" for channel in pale)


def char_width(character):
    if character == "\t":
        return 1.2
    if unicodedata.east_asian_width(character) in {"W", "F"}:
        return 1.0
    if character.isspace():
        return 0.30
    if character.isupper():
        return 0.66
    if character.isdigit():
        return 0.56
    if character in "iljtf.,:;!|'":
        return 0.30
    return 0.54


def text_width(text, font_size):
    return sum(char_width(character) for character in text) * font_size


def tokenize_for_wrap(text):
    tokens = []
    latin = ""
    for character in text:
        if unicodedata.east_asian_width(character) in {"W", "F"}:
            if latin:
                tokens.append(latin)
                latin = ""
            tokens.append(character)
        elif character.isspace():
            if latin:
                tokens.append(latin)
                latin = ""
            tokens.append(" ")
        else:
            latin += character
    if latin:
        tokens.append(latin)
    return tokens


NO_LINE_START = set("）】」』〉》，。、；：！？%‰℃”’,.;:!?)]}")
NO_LINE_END = set("（【「『〈《“‘([{")


def apply_line_break_rules(lines):
    """Keep closing punctuation off the start of a line and openers off the end."""
    fixed = []
    for line in lines:
        line = line.rstrip()
        if fixed and line and line[0] in NO_LINE_START:
            trailing = line[0]
            line = line[1:]
            fixed[-1] = fixed[-1] + trailing
            if not line:
                continue
        fixed.append(line)
        if len(line) > 1 and line[-1] in NO_LINE_END:
            fixed[-1] = line[:-1].rstrip()
            fixed.append(line[-1])
    return [line for line in fixed if line]


def wrap_paragraph(text, font_size, max_width):
    if not text:
        return [""]
    if text_width(text, font_size) <= max_width:
        return [text]
    lines, current = [], ""
    for token in tokenize_for_wrap(text):
        candidate = current + token
        if current and text_width(candidate.strip(), font_size) > max_width:
            hangs = token[:1] in NO_LINE_START
            if hangs and current.strip():
                current = candidate
                continue
            lines.append(current.strip())
            current = "" if token.isspace() else token
        else:
            current = candidate
    if current.strip():
        lines.append(current.strip())
    return apply_line_break_rules(lines) or [text]


def wrap_text(text, font_size, max_width):
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        lines.extend(wrap_paragraph(paragraph, font_size, max_width))
    return lines


def issue(collection, code, message, path=""):
    item = {"code": code, "message": message}
    if path:
        item["path"] = path
    collection.append(item)


def _matplotlib_fonts():
    """Return (available family list, font path per family) or (None, None)."""
    try:
        from matplotlib import font_manager
    except Exception:
        return None, None
    mapping = {}
    try:
        for entry in font_manager.fontManager.ttflist:
            mapping.setdefault(entry.name, entry.fname)
    except Exception:
        return None, None
    return sorted(mapping), mapping


def family_covers(family, mapping, sample):
    """True when every character of ``sample`` has a glyph in ``family``."""
    if not mapping or family not in mapping:
        return False
    try:
        from matplotlib.ft2font import FT2Font
    except Exception:
        return True
    try:
        font = FT2Font(mapping[family])
        return all(font.get_char_index(ord(character)) for character in sample)
    except Exception:
        return True


def resolve_font_stack(spec):
    """Ordered fallback stack: configured families first, then glyph fallbacks.

    The stack is used by the Matplotlib backend (per-glyph fallback) and is
    recorded in the manifest so a substituted font is never silent.
    """
    configured = str(spec.get("canvas", {}).get("font_family", "Arial, DejaVu Sans, sans-serif"))
    requested = [part.strip() for part in configured.split(",") if part.strip() and part.strip() != "sans-serif"]
    families, mapping = _matplotlib_fonts()
    details = {
        "configured": requested,
        "available_families": len(families) if families else 0,
        "cjk_capable": [],
        "substituted": [],
        "unresolved": [],
    }
    if families is None:
        return ["DejaVu Sans"], details, None
    stack = []
    for family in requested:
        if family in mapping:
            if family not in stack:
                stack.append(family)
        else:
            details["unresolved"].append(family)
    for family in CJK_FONT_CANDIDATES:
        if family in mapping and family_covers(family, mapping, FONT_PROBE_SAMPLE):
            details["cjk_capable"].append(family)
            if family not in stack:
                stack.append(family)
    for family in FALLBACK_FONT_CANDIDATES:
        if family in mapping and family not in stack:
            stack.append(family)
    if not stack:
        stack = ["DejaVu Sans"]
    covering = [family for family in stack if family_covers(family, mapping, FONT_PROBE_SAMPLE)]
    if covering and covering[0] != requested[0]:
        details["substituted"] = covering[:1]
    details["stack"] = stack
    return stack, details, mapping


def _run_probe(command):
    try:
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    except (OSError, ValueError):
        return None
    return completed


_BACKEND_CACHE = {}


def backend_available(name):
    """Probe a backend by actually importing or invoking it.

    ``find_spec`` alone reports CairoSVG as available on machines where the
    native Cairo library is missing, which used to fail only at export time.
    """
    if name in _BACKEND_CACHE:
        return _BACKEND_CACHE[name]
    available = False
    if name == "cairosvg":
        try:
            import cairosvg  # noqa: F401

            available = True
        except Exception:
            available = False
    elif name == "matplotlib":
        try:
            import matplotlib  # noqa: F401

            available = True
        except Exception:
            available = False
    elif name == "pymupdf":
        try:
            import fitz  # noqa: F401

            available = True
        except Exception:
            available = False
    elif name in {"inkscape", "rsvg-convert"}:
        available = shutil.which(name) is not None
    elif name == "convert":
        # Several systems ship an unrelated `convert` binary (e.g. Windows
        # filesystem convert.exe), so the ImageMagick banner is required.
        executable = shutil.which("convert")
        if executable:
            completed = _run_probe([executable, "-version"])
            banner = (completed.stdout or b"") + (completed.stderr or b"") if completed else b""
            available = b"ImageMagick" in banner
    _BACKEND_CACHE[name] = available
    return available


def backend_priority(fmt, requested="auto"):
    priorities = {
        # SVG-faithful renderers first, then Matplotlib (which embeds the real
        # resolved fonts), then MuPDF, which substitutes serif base-14 fonts for
        # Latin text and is therefore only a last resort for PDF.
        "png": ["cairosvg", "inkscape", "rsvg-convert", "matplotlib", "pymupdf", "convert"],
        "pdf": ["cairosvg", "inkscape", "rsvg-convert", "matplotlib", "pymupdf", "convert"],
        "eps": ["inkscape", "matplotlib"],
        "tiff": ["matplotlib", "convert"],
    }
    if requested != "auto":
        return [requested]
    return priorities[fmt]


def read_source_text(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return path.read_text(encoding="utf-8"), "direct_text"
    if suffix == ".pdf":
        executable = shutil.which("pdftotext")
        if executable:
            completed = subprocess.run(
                [executable, "-layout", str(path), "-"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                return completed.stdout.decode("utf-8", "replace"), "pdftotext"
        if importlib.util.find_spec("fitz") is not None:
            try:
                import fitz

                document = fitz.open(str(path))
                try:
                    pages = [page.get_text("text") for page in document]
                finally:
                    document.close()
                if any(text.strip() for text in pages):
                    return "\n\u000c\n".join(pages), "pymupdf_text"
            except Exception:
                pass
        if importlib.util.find_spec("pypdf") is not None:
            try:
                from pypdf import PdfReader

                reader = PdfReader(str(path))
                pages = [(page.extract_text() or "") for page in reader.pages]
                if any(text.strip() for text in pages):
                    return "\n\u000c\n".join(pages), "pypdf"
            except Exception:
                pass
        return None, "pdf_text_extractor_unavailable"
    return None, "non_text_source_requires_visual_review"


def source_path(spec_path, record):
    value = record.get("path", "")
    path = Path(value)
    return path if path.is_absolute() else Path(spec_path).resolve().parent / path


def unique_records(records, label, errors):
    mapping = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            issue(errors, "schema", f"{label}[{index}] 必须是对象。", f"{label}[{index}]")
            continue
        identifier = record.get("id")
        if not isinstance(identifier, str) or not ID_RE.match(identifier):
            issue(errors, "schema", f"{label}[{index}].id 须匹配 {ID_RE.pattern}。", f"{label}[{index}].id")
            continue
        if identifier in mapping:
            issue(errors, "duplicate_id", f"{label} 中 ID 重复：{identifier}", f"{label}[{index}].id")
        else:
            mapping[identifier] = record
    return mapping


def check_evidence_refs(record, label, evidence_map, errors):
    references = record.get("evidence_ids")
    if not isinstance(references, list) or not references:
        issue(errors, "evidence_missing", f"{label} 缺少 evidence_ids。", f"{label}.evidence_ids")
        return
    for reference in references:
        if reference not in evidence_map:
            issue(errors, "evidence_reference", f"{label} 引用了不存在的证据 {reference}。", f"{label}.evidence_ids")


KIND_LABELS = {
    "stimulus": "刺激/配体",
    "receptor": "受体",
    "protein": "蛋白",
    "process": "过程",
    "outcome": "效应/结果",
    "uncertain": "未决",
    "default": "其他实体",
}


def legend_layout(spec, width=0, margin=70, top=0):
    """Build the legend as primitives shared by the SVG and Matplotlib backends.

    The legend is derived from what the canvas actually draws: relation types in
    use, entity kinds/colours in use, then any explicit ``legend.entries``.
    """
    legend = spec.get("legend") or {}
    model = {"show": legend.get("show", True), "title": legend.get("title", "图例"), "items": [], "height": 24, "sections": []}
    if not model["show"]:
        return model
    relation_types = []
    for relation in spec.get("relations", []):
        key = (relation.get("type", "unknown"), relation.get("status", "supported"))
        if key not in relation_types:
            relation_types.append(key)
    kinds = []
    if legend.get("kind_legend", True):
        seen = {}
        for entity in spec.get("entities", []):
            kind = entity.get("kind", "default")
            color = entity.get("color", PALETTE.get(kind, PALETTE["default"]))
            key = (kind, color)
            seen[key] = seen.get(key, 0) + 1
        kinds = [{"kind": key[0], "color": key[1], "count": count} for key, count in seen.items()]
    entries = []
    for entry in legend.get("entries", []) or []:
        if not isinstance(entry, dict) or not entry.get("label"):
            continue
        entries.append({"label": str(entry.get("label")), "color": entry.get("color", PALETTE["muted"]), "style": entry.get("style", "swatch"), "note": str(entry.get("note", "")), "dash": entry.get("dash", "")})
    relation_rows = [relation_types[index:index + 3] for index in range(0, len(relation_types), 3)]
    kind_rows = [kinds[index:index + 4] for index in range(0, len(kinds), 4)]
    entry_rows = [entries[index:index + 3] for index in range(0, len(entries), 3)]
    height = 46 + 34 * len(relation_rows) + 30 * len(kind_rows) + 30 * len(entry_rows) + 8
    model["height"] = height
    model["sections"] = {"relations": relation_rows, "kinds": kind_rows, "entries": entry_rows}
    cell_width = max(1.0, (width - 2 * margin) / 3.0)
    if width:
        y = top + 46
        model["items"].append({"kind": "title", "x": margin, "y": top + 22, "text": model["title"]})
        for row in relation_rows:
            for column, pair in enumerate(row):
                relation_type, status = pair
                model["items"].append({
                    "kind": "relation",
                    "relation_type": relation_type,
                    "status": status,
                    "x": margin + column * cell_width,
                    "y": y,
                })
            y += 34
        for row in kind_rows:
            for column, item in enumerate(row):
                model["items"].append({
                    "kind": "swatch",
                    "x": margin + column * (max(1.0, (width - 2 * margin) / 4.0)),
                    "y": y,
                    "color": item["color"],
                    "label": f"{KIND_LABELS.get(item['kind'], item['kind'])}（{item['count']}）",
                })
            y += 30
        for row in entry_rows:
            for column, item in enumerate(row):
                model["items"].append({
                    "kind": "line" if item["style"] == "line" else "swatch",
                    "x": margin + column * cell_width,
                    "y": y,
                    "color": item["color"],
                    "dash": item["dash"],
                    "label": item["label"] + (f"｜{item['note']}" if item["note"] else ""),
                })
            y += 30
    return model


def legend_height(spec):
    return legend_layout(spec)["height"]


def initial_layers(spec, entities, relations):
    layers = {}
    for entity in entities:
        if "layer" in entity:
            try:
                layers[entity["id"]] = max(0, int(entity["layer"]))
            except (TypeError, ValueError):
                layers[entity["id"]] = 0
    directed = [r for r in relations if RELATIONS.get(r.get("type"), RELATIONS["unknown"])["directed"]]
    indegree = {entity["id"]: 0 for entity in entities}
    adjacency = {entity["id"]: [] for entity in entities}
    predecessors = {entity["id"]: [] for entity in entities}
    for relation in directed:
        source, target = relation.get("source"), relation.get("target")
        if source in adjacency and target in indegree and source != target:
            adjacency[source].append(target)
            predecessors[target].append(source)
            indegree[target] += 1
    queue = sorted([node for node, degree in indegree.items() if degree == 0])
    visited = set()
    while queue:
        node = queue.pop(0)
        visited.add(node)
        if node not in layers:
            candidates = [layers[p] + 1 for p in predecessors[node] if p in layers]
            layers[node] = max(candidates, default=0)
        for target in sorted(adjacency[node]):
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
                queue.sort()
    cyclic = sorted(set(indegree) - visited)
    for node in cyclic:
        if node not in layers:
            candidates = [layers[p] + 1 for p in predecessors[node] if p in layers and p != node]
            layers[node] = max(candidates, default=0)
    return layers, cyclic


def border_connection(first, second):
    sx = first["x"] + first["w"] / 2
    sy = first["y"] + first["h"] / 2
    tx = second["x"] + second["w"] / 2
    ty = second["y"] + second["h"] / 2
    dx, dy = tx - sx, ty - sy
    if abs(dx) >= abs(dy):
        if dx >= 0:
            return (first["x"] + first["w"], sy), (second["x"], ty), "horizontal"
        return (first["x"], sy), (second["x"] + second["w"], ty), "horizontal"
    if dy >= 0:
        return (sx, first["y"] + first["h"]), (tx, second["y"]), "vertical"
    return (sx, first["y"]), (tx, second["y"] + second["h"]), "vertical"


def simplify_points(points):
    result = []
    for point in points:
        point = (round(float(point[0]), 3), round(float(point[1]), 3))
        if not result or point != result[-1]:
            result.append(point)
    return result


def polyline_midpoint(points):
    if len(points) < 2:
        return points[0] if points else (0, 0)
    lengths = [math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)]
    halfway = sum(lengths) / 2
    traversed = 0
    for index, length in enumerate(lengths):
        if traversed + length >= halfway and length > 0:
            ratio = (halfway - traversed) / length
            x = points[index][0] + ratio * (points[index + 1][0] - points[index][0])
            y = points[index][1] + ratio * (points[index + 1][1] - points[index][1])
            return x, y
        traversed += length
    return points[-1]


def column_height(column, node_gap):
    if not column:
        return 0.0
    total = sum(box["h"] for box in column)
    for index in range(len(column) - 1):
        total += stack_gap(column[index], column, index, node_gap)
    return total


def stack_gap(box, column, index, node_gap):
    """Extra vertical breathing space where a group boundary falls.

    Without it, a containment box that starts mid-column overlaps the node
    sitting just above it, which is one of the listed failure modes
    (containment drawn as if it were a sibling).
    """
    if index + 1 >= len(column):
        return 0.0
    following = column[index + 1]
    if box.get("group_owner") != following.get("group_owner"):
        return node_gap + 26.0
    return node_gap


def barycenter_order(by_layer, boxes, relations, layer_ids, sweeps=6):
    """Order each layer by the mean position of its neighbours (crossing reduction).

    Only used when the author has not pinned ``order`` on any node of that
    layer, so an explicit order always wins over the heuristic.
    """
    position = {}
    for layer in layer_ids:
        column = sorted(by_layer[layer], key=lambda box: (box["order"], box["id"]))
        by_layer[layer] = column
        for index, box in enumerate(column):
            position[box["id"]] = index
    neighbours = {identifier: set() for identifier in position}
    for relation in relations:
        source, target = relation.get("source"), relation.get("target")
        if source in neighbours and target in neighbours and source != target:
            neighbours[source].add(target)
            neighbours[target].add(source)
    pinned = {
        layer: any(box["order"] for box in by_layer[layer]) for layer in layer_ids
    }
    for sweep in range(sweeps):
        sequence = layer_ids if sweep % 2 == 0 else list(reversed(layer_ids))
        for layer in sequence:
            if pinned[layer]:
                continue
            column = by_layer[layer]
            scored = []
            for index, box in enumerate(column):
                neighbours_here = [position[other] for other in neighbours.get(box["id"], ()) if other in position]
                mean = (sum(neighbours_here) / len(neighbours_here)) if neighbours_here else float(index)
                scored.append((mean, index, box))
            scored.sort(key=lambda item: (item[0], item[1]))
            by_layer[layer] = [item[2] for item in scored]
            for index, item in enumerate(scored):
                position[item[2]["id"]] = index
    return by_layer


def compute_layout(spec):
    entities = [e for e in spec.get("entities", []) if isinstance(e, dict) and e.get("id")]
    relations = [r for r in spec.get("relations", []) if isinstance(r, dict)]
    groups = [g for g in spec.get("groups", []) if isinstance(g, dict) and g.get("id")]

    canvas = spec.get("canvas", {})
    width, height = float(canvas.get("width", 1200)), float(canvas.get("height", 700))
    font_size = float(canvas.get("font_size", 18))
    layout = spec.get("layout", {})
    margin = float(layout.get("margin", 70))
    mode = layout.get("mode", "layered")
    if mode not in {"layered", "manual"}:
        raise ToolError("layout.mode 仅支持 layered 或 manual。")
    layers, cyclic = initial_layers(spec, entities, relations)
    owner = {}
    for group in groups:
        for member in group.get("member_ids", []):
            if member not in owner or group.get("parent_id"):
                owner[member] = group["id"]
    boxes = {}
    for entity in entities:
        entity_font = float(entity.get("font_size", font_size))
        box_width = float(entity.get("width", 180))
        lines = wrap_text(entity.get("label", entity["id"]), entity_font, max(20, box_width - 24))
        required_height = max(48, len(lines) * entity_font * 1.28 + 24)
        box_height = float(entity.get("height", max(72, required_height)))
        boxes[entity["id"]] = {
            "id": entity["id"],
            "x": float(entity.get("x", 0)),
            "y": float(entity.get("y", 0)),
            "w": box_width,
            "h": box_height,
            "lines": lines,
            "font_size": entity_font,
            "required_height": required_height,
            "layer": layers.get(entity["id"], 0),
            "order": entity.get("order", 0),
            "group_owner": owner.get(entity["id"]),
        }
    if mode == "layered":
        by_layer = {}
        for identifier, box in boxes.items():
            by_layer.setdefault(box["layer"], []).append(box)
        direction = layout.get("direction", "LR")
        top = max(92 + (56 if groups else 0), margin + 28)
        bottom = height - legend_height(spec) - 32
        available_height = max(1, bottom - top)
        if direction == "LR":
            layer_ids = sorted(by_layer)
            by_layer = barycenter_order(by_layer, boxes, relations, layer_ids)
            widths = [max(box["w"] for box in by_layer[layer]) for layer in layer_ids]
            fixed = sum(widths)
            gap = (width - 2 * margin - fixed) / max(1, len(layer_ids) - 1)
            if len(layer_ids) == 1:
                gap = 0
            x = margin
            if fixed > width - 2 * margin:
                raise ToolError("画布宽度不足：请增大画布、减少每层节点宽度或拆分子图。")
            node_gap = float(layout.get("node_gap", 48))
            align = layout.get("align", "center")
            for layer_index, layer in enumerate(layer_ids):
                column = by_layer[layer]
                slack = 0.0 if align == "top" else max(0, (available_height - column_height(column, node_gap)) / 2)
                y = top + slack
                for index, box in enumerate(column):
                    box["x"], box["y"] = x, y
                    y += box["h"] + stack_gap(box, column, index, node_gap)
                x += widths[layer_index] + gap
        elif direction == "TB":
            layer_ids = sorted(by_layer)
            heights = [max(box["h"] for box in by_layer[layer]) for layer in layer_ids]
            fixed = sum(heights)
            gap = (available_height - fixed) / max(1, len(layer_ids) - 1)
            if len(layer_ids) == 1:
                gap = 0
            if fixed > available_height:
                raise ToolError("画布高度不足：请增大画布、减少节点高度或拆分子图。")
            y = top
            for layer_index, layer in enumerate(layer_ids):
                row = sorted(by_layer[layer], key=lambda b: (b["order"], b["id"]))
                total = sum(box["w"] for box in row) + float(layout.get("node_gap", 48)) * (len(row) - 1)
                if total > width - 2 * margin:
                    raise ToolError("画布宽度不足：同一层节点无法容纳。")
                x = margin + max(0, (width - 2 * margin - total) / 2)
                for box in row:
                    box["x"], box["y"] = x, y
                    x += box["w"] + float(layout.get("node_gap", 48))
                y += heights[layer_index] + gap
        else:
            raise ToolError("layout.direction 仅支持 LR 或 TB。")
    else:
        for entity in entities:
            if "x" not in entity or "y" not in entity:
                raise ToolError(f"manual 布局要求实体 {entity['id']} 同时提供 x 和 y。")
    group_boxes = {}
    all_groups = {group["id"]: group for group in groups}
    pending = dict(all_groups)
    for _ in range(len(pending) + 1):
        progressed = False
        for identifier, group in list(pending.items()):
            children = [child_id for child_id, child in all_groups.items() if child.get("parent_id") == identifier]
            if any(child_id in pending for child_id in children):
                continue
            member_boxes = [boxes[m] for m in group.get("member_ids", []) if m in boxes]
            member_boxes.extend(group_boxes[child_id] for child_id in children if child_id in group_boxes)
            if not member_boxes:
                group_boxes[identifier] = {"x": margin, "y": 100, "w": 100, "h": 60}
            else:
                pad = float(group.get("padding", 22))
                x1 = min(box["x"] for box in member_boxes) - pad
                y1 = min(box["y"] for box in member_boxes) - pad - 28
                x2 = max(box["x"] + box["w"] for box in member_boxes) + pad
                y2 = max(box["y"] + box["h"] for box in member_boxes) + pad
                group_boxes[identifier] = {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1}
            del pending[identifier]
            progressed = True
        if not pending or not progressed:
            break
    edges = {}
    for relation in relations:
        source, target = relation.get("source"), relation.get("target")
        if source not in boxes or target not in boxes:
            continue
        start, end, orientation = border_connection(boxes[source], boxes[target])
        waypoints = relation.get("waypoints", [])
        if waypoints:
            points = [start] + [tuple(point) for point in waypoints] + [end]
        elif math.isclose(start[0], end[0]) or math.isclose(start[1], end[1]):
            points = [start, end]
        elif orientation == "horizontal":
            middle = (start[0] + end[0]) / 2
            points = [start, (middle, start[1]), (middle, end[1]), end]
        else:
            middle = (start[1] + end[1]) / 2
            points = [start, (start[0], middle), (end[0], middle), end]
        points = simplify_points(points)
        edges[relation.get("id", f"{source}-{target}")] = {
            "points": points,
            "label_point": polyline_label_point(points),
            "source": source,
            "target": target,
        }
    routed_channels = []
    long_edges = []
    if mode == "layered" and layout.get("direction", "LR") == "LR":
        content_bottom = max((box["y"] + box["h"] for box in boxes.values()), default=120)
        legend_top = height - legend_height(spec) - 12
        long_edges = [
            relation for relation in relations
            if relation.get("source") in boxes and relation.get("target") in boxes
            and not relation.get("waypoints")
            and abs(boxes[relation["target"]]["layer"] - boxes[relation["source"]]["layer"]) >= 2
        ]
        long_edges.sort(key=lambda relation: (abs(boxes[relation["target"]]["layer"] - boxes[relation["source"]]["layer"]), str(relation.get("id", ""))))
        step = 26.0
        room = legend_top - 14 - content_bottom
        if long_edges:
            step = max(18.0, min(step, room / len(long_edges)))
        if long_edges and room >= 18.0 * len(long_edges):
            per_source = {}
            for relation in long_edges:
                per_source.setdefault(relation["source"], []).append(relation.get("id", ""))
            for index, relation in enumerate(long_edges):
                source, target = boxes[relation["source"]], boxes[relation["target"]]
                siblings = per_source[relation["source"]]
                offset = (siblings.index(relation.get("id", "")) - (len(siblings) - 1) / 2) * 26.0
                exit_x = source["x"] + source["w"] / 2 + offset
                exit_x = min(max(exit_x, source["x"] + 14), source["x"] + source["w"] - 14)
                channel = content_bottom + 20 + index * step
                corridor = target["x"] - 14
                if corridor <= margin + 6:
                    corridor = target["x"] + target["w"] + 14
                    entry = (target["x"] + target["w"], target["y"] + target["h"] / 2)
                else:
                    entry = (target["x"], target["y"] + target["h"] / 2)
                points = simplify_points([
                    (exit_x, source["y"] + source["h"]),
                    (exit_x, channel),
                    (corridor, channel),
                    (corridor, entry[1]),
                    entry,
                ])
                edge = edges[relation.get("id", f"{relation['source']}-{relation['target']}")]
                edge["points"] = points
                edge["label_point"] = polyline_label_point(points)
                edge["channel_y"] = round(channel, 2)
                routed_channels.append(relation.get("id"))
    return {
        "width": width,
        "height": height,
        "margin": margin,
        "boxes": boxes,
        "group_boxes": group_boxes,
        "edges": edges,
        "cyclic_nodes": cyclic,
        "ungrouped_groups": sorted(pending),
        "long_edge_channels": routed_channels,
        "long_edge_candidates": len(long_edges),
        "legend_height": legend_height(spec),
    }


def rectangles_overlap(first, second, tolerance=0.5):
    return not (
        first["x"] + first["w"] <= second["x"] + tolerance
        or second["x"] + second["w"] <= first["x"] + tolerance
        or first["y"] + first["h"] <= second["y"] + tolerance
        or second["y"] + second["h"] <= first["y"] + tolerance
    )


def orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_cross(a, b, c, d):
    o1, o2, o3, o4 = orientation(a, b, c), orientation(a, b, d), orientation(c, d, a), orientation(c, d, b)
    return (o1 * o2 < -1e-6) and (o3 * o4 < -1e-6)


def resolve_canvas(spec):
    """Fit the canvas height to the drawn content when asked.

    ``canvas.height`` may be ``"auto"`` (or ``layout.fit_canvas: true``). The
    fitted value is written back into the spec so that ``figure.scene.json``
    reproduces exactly the delivered figure instead of hiding a magic number.
    """
    canvas = spec.get("canvas")
    if not isinstance(canvas, dict):
        return spec, None
    fit = canvas.get("height") == "auto" or canvas.get("width") == "auto" or spec.get("layout", {}).get("fit_canvas")
    if not fit:
        return spec, None
    probe = copy.deepcopy(spec)
    original = canvas.get("height")
    spec.setdefault("layout", {})["align"] = "top"
    probe.setdefault("canvas", {})["height"] = 4000
    probe.setdefault("layout", {})["fit_canvas"] = False
    layout = compute_layout(probe)
    if spec.get("layout", {}).get("mode") == "manual":
        bottom = max([box["y"] + box["h"] for box in layout["boxes"].values()]
                     + [box["y"] + box["h"] for box in layout["group_boxes"].values()] + [140])
        height = math.ceil((bottom + 40 + legend_height(spec)) / 10.0) * 10
        spec["canvas"]["height"] = height
        return spec, {"from": original if original != "auto" else "auto", "to": height, "estimated_content": round(bottom, 2)}
    gap = float(spec.get("layout", {}).get("node_gap", 48))
    layers = {}
    for box in layout["boxes"].values():
        layers.setdefault(box["layer"], []).append(box)
    direction = spec.get("layout", {}).get("direction", "LR")
    if direction == "TB":
        content = sum(max(box["h"] for box in column) for column in layers.values()) + gap * max(0, len(layers) - 1)
    else:
        content = max(
            (sum(box["h"] for box in column) + gap * max(0, len(column) - 1) for column in layers.values()),
            default=0,
        )
    group_padding = 60 if layout["group_boxes"] else 0
    top_pad = 92 + (56 if spec.get("groups") else 0)
    candidates = int(layout.get("long_edge_candidates") or 0)
    height = math.ceil((top_pad + content + legend_height(spec) + 34 + 26 * candidates) / 10.0) * 10
    # Fixed point: the measured content bottom depends on the canvas height
    # (columns are centred), so grow until the routed channels really fit.
    for _ in range(6):
        probe["canvas"]["height"] = height
        try:
            measured = compute_layout(probe)
        except ToolError:
            height += 40
            continue
        content_bottom = max((box["y"] + box["h"] for box in measured["boxes"].values()), default=top_pad)
        legend_top = height - legend_height(spec) - 12
        need = content_bottom + 18.0 * candidates + 16
        if legend_top >= need:
            break
        height += math.ceil((need - legend_top) / 10.0) * 10
    # Then trim the surplus left by vertical centring, but never below what the
    # content and legend actually need.
    for _ in range(8):
        smaller = height - 20
        probe["canvas"]["height"] = smaller
        try:
            measured = compute_layout(probe)
        except ToolError:
            break
        content_bottom = max((box["y"] + box["h"] for box in measured["boxes"].values()), default=top_pad)
        legend_top = smaller - legend_height(spec) - 12
        if legend_top - (content_bottom + 18.0 * candidates + 16) < 0:
            break
        if any(box["y"] < 0 for box in measured["boxes"].values()):
            break
        height = smaller
    spec["canvas"]["height"] = height
    details = {"from": original if original != "auto" else "auto", "to": height, "estimated_content": round(content, 2)}
    return spec, details


def content_bounds(layout):
    boxes = list(layout["boxes"].values()) + list(layout["group_boxes"].values())
    if not boxes:
        return None
    return {
        "x1": min(box["x"] for box in boxes),
        "y1": min(box["y"] for box in boxes),
        "x2": max(box["x"] + box["w"] for box in boxes),
        "y2": max(box["y"] + box["h"] for box in boxes),
    }


def audit_layout(layout):
    errors, warnings = [], []
    width, height = layout["width"], layout["height"]
    for identifier, box in layout["boxes"].items():
        if box["x"] < 0 or box["y"] < 0 or box["x"] + box["w"] > width or box["y"] + box["h"] > height:
            issue(errors, "out_of_canvas", f"实体 {identifier} 超出画布。", f"entities.{identifier}")
        if box["h"] + 0.1 < box["required_height"]:
            issue(errors, "text_overflow", f"实体 {identifier} 的指定高度不足以容纳文字。", f"entities.{identifier}.height")
        for line in box["lines"]:
            # Closing punctuation is allowed to hang into the margin instead of
            # starting a new line, so it is excluded from the overflow measure.
            measured = text_width(line.rstrip("".join(NO_LINE_START)), box["font_size"])
            if measured > box["w"] - 20 + 8:
                issue(errors, "text_overflow", f"实体 {identifier} 存在疑似文字溢出。", f"entities.{identifier}.label")
    for identifier, box in layout["group_boxes"].items():
        if box["x"] < 0 or box["y"] < 0 or box["x"] + box["w"] > width or box["y"] + box["h"] > height:
            issue(errors, "out_of_canvas", f"分组 {identifier} 超出画布。", f"groups.{identifier}")
        if box["y"] < 82:
            issue(warnings, "group_title_collision", f"分组 {identifier} 的标题区过于靠近图题，请检查遮挡。", f"groups.{identifier}")
    identifiers = sorted(layout["boxes"])
    overlaps = []
    for index, first in enumerate(identifiers):
        for second in identifiers[index + 1:]:
            if rectangles_overlap(layout["boxes"][first], layout["boxes"][second]):
                overlaps.append([first, second])
                issue(errors, "node_overlap", f"实体框重叠：{first} / {second}。", "entities")
    crossings = []
    edge_items = sorted(layout["edges"].items())
    for first_index, (first_id, first_edge) in enumerate(edge_items):
        for second_id, second_edge in edge_items[first_index + 1:]:
            if {first_edge["source"], first_edge["target"]} & {second_edge["source"], second_edge["target"]}:
                continue
            for index in range(len(first_edge["points"]) - 1):
                for other in range(len(second_edge["points"]) - 1):
                    if segments_cross(first_edge["points"][index], first_edge["points"][index + 1], second_edge["points"][other], second_edge["points"][other + 1]):
                        crossings.append([first_id, second_id])
                        break
                if crossings and crossings[-1] == [first_id, second_id]:
                    break
    for pair in crossings:
        issue(warnings, "edge_crossing", f"无共同端点的连线交叉：{pair[0]} / {pair[1]}；建议调整布局或 waypoints。", "relations")
    if layout["cyclic_nodes"]:
        issue(warnings, "cycle_layout", "检测到反馈环；自动分层已保留关系，必要时应显式指定 layer/waypoints。", "relations")
    if layout["ungrouped_groups"]:
        issue(errors, "group_cycle", "分组存在循环 parent_id 或无法计算边界。", "groups")
    bounds = content_bounds(layout)
    if bounds and layout.get("legend_height") is not None:
        gap_below = height - layout["legend_height"] - bounds["y2"]
        if gap_below > 140:
            issue(warnings, "whitespace_excess", f"图面内容与图例之间空出 {gap_below:.0f} 单位；建议设置 canvas.height 为 \"auto\" 或缩小画布，避免大面积留白。", "canvas.height")
    return errors, warnings, {"node_overlaps": overlaps, "edge_crossings": crossings, "cyclic_nodes": layout["cyclic_nodes"], "content_bounds": bounds}


def validate_spec(spec, spec_path):
    errors, warnings = [], []
    if not isinstance(spec, dict):
        return {"valid": False, "errors": [{"code": "schema", "message": "根节点必须是对象。"}], "warnings": []}, None
    if spec.get("schema_version") != "1.0":
        issue(errors, "schema", "schema_version 必须为 '1.0'。", "schema_version")
    if spec.get("export", {}).get("color_mode", "RGB") != "RGB":
        issue(errors, "schema", "当前确定性导出仅支持 RGB；CMYK 等目标须使用外部印前流程另行核验。", "export.color_mode")
    for index, annotation in enumerate(spec.get("annotations", [])):
        if annotation.get("position") == "absolute" and ("x" not in annotation or "y" not in annotation):
            issue(errors, "schema", "absolute 注释必须同时提供 x 与 y。", f"annotations[{index}]")
    sources = unique_records(spec.get("sources", []), "sources", errors)
    evidence = unique_records(spec.get("evidence", []), "evidence", errors)
    entities = unique_records(spec.get("entities", []), "entities", errors)
    relations = unique_records(spec.get("relations", []), "relations", errors)
    groups = unique_records(spec.get("groups", []), "groups", errors)
    if not entities:
        issue(errors, "schema", "至少需要一个实体。", "entities")
    for identifier, record in entities.items():
        if not str(record.get("label", "")).strip():
            issue(errors, "schema", f"实体 {identifier} 缺少 label。", f"entities.{identifier}.label")
        check_evidence_refs(record, f"实体 {identifier}", evidence, errors)
    for identifier, record in relations.items():
        source, target = record.get("source"), record.get("target")
        if source not in entities or target not in entities:
            issue(errors, "relation_endpoint", f"关系 {identifier} 的端点不存在：{source} -> {target}。", f"relations.{identifier}")
        if record.get("type") not in RELATIONS:
            issue(errors, "schema", f"关系 {identifier} 使用未知类型 {record.get('type')}。", f"relations.{identifier}.type")
        if record.get("status", "supported") not in STATUSES:
            issue(errors, "schema", f"关系 {identifier} 的 status 无效。", f"relations.{identifier}.status")
        if record.get("status") in {"uncertain", "conflicted"} and not record.get("uncertainty"):
            issue(warnings, "uncertainty_note_missing", f"关系 {identifier} 应在 uncertainty 中说明未决原因。", f"relations.{identifier}.uncertainty")
        check_evidence_refs(record, f"关系 {identifier}", evidence, errors)
    for identifier, record in groups.items():
        members = record.get("member_ids")
        if not isinstance(members, list) or not members:
            issue(errors, "schema", f"分组 {identifier} 至少需要 member_ids 中的一项。", f"groups.{identifier}.member_ids")
        else:
            for member in members:
                if member not in entities:
                    issue(errors, "relation_endpoint", f"分组 {identifier} 的成员不存在：{member}。", f"groups.{identifier}.member_ids")
        if record.get("parent_id") and record["parent_id"] not in groups:
            issue(errors, "relation_endpoint", f"分组 {identifier} 的 parent_id 不存在。", f"groups.{identifier}.parent_id")
        check_evidence_refs(record, f"分组 {identifier}", evidence, errors)
    legend = spec.get("legend") or {}
    used_colors = set()
    used_kinds = set()
    for entity in entities.values():
        used_kinds.add(entity.get("kind", "default"))
        used_colors.add(entity.get("color", PALETTE.get(entity.get("kind", "default"), PALETTE["default"])))
    for group in groups.values():
        used_colors.add(group.get("color", PALETTE["muted"]))
    for relation in relations.values():
        used_colors.add(relation_visual(relation)["color"])
    if legend.get("show", True):
        if legend.get("kind_legend", True) is False and len(used_kinds) > 1:
            issue(warnings, "legend_category_missing", "图中使用了多种实体类别，但关闭了类别图例；颜色将没有解释。", "legend.kind_legend")
        for index, entry in enumerate(legend.get("entries", []) or []):
            if not isinstance(entry, dict) or not entry.get("label"):
                issue(warnings, "legend_entry_incomplete", f"legend.entries[{index}] 缺少 label，将被忽略。", f"legend.entries[{index}]")
                continue
            if entry.get("color") and entry["color"] not in used_colors:
                issue(warnings, "legend_entry_unused", f"legend.entries[{index}] 的颜色 {entry['color']} 未在图中使用；图例与图面不符。", f"legend.entries[{index}].color")
    else:
        if len(used_kinds) > 1:
            issue(warnings, "legend_hidden", "关闭图例但图中有多种颜色/类别，读者无法解码颜色含义。", "legend.show")
    canvas = spec.get("canvas", {})
    try:
        canvas_width = float(canvas.get("width", 1200))
        width_mm = float(spec.get("export", {}).get("width_mm", 180))
        scale = 72.0 * width_mm / 25.4 / canvas_width
        sizes = [float(canvas.get("font_size", 18)), float(canvas.get("relation_font_size", 14)), float(canvas.get("annotation_font_size", 12))]
        sizes.extend(float(entity.get("font_size", canvas.get("font_size", 18))) for entity in entities.values())
        smallest = min(sizes)
        if smallest * scale < 5.0:
            issue(warnings, "print_density_low", f"按 {width_mm} mm 印刷宽度计算，最小字号约 {smallest * scale:.1f} pt（低于 5 pt）；缩印后不可读。请增大字号、减少节点或改为分图。", "export.width_mm")
    except (TypeError, ValueError):
        issue(warnings, "print_density_unchecked", "画布或导出尺寸不是数值，无法估算印刷字号。", "export")
    evidence_audit = []
    source_text_cache = {}
    for identifier, record in evidence.items():
        source_id = record.get("source_id")
        entry = {
            "evidence_id": identifier,
            "source_id": source_id,
            "locator": record.get("locator", ""),
            "quote": record.get("quote", ""),
            "quote_check": "not_checked",
        }
        if source_id not in sources:
            issue(errors, "evidence_reference", f"证据 {identifier} 的 source_id 不存在。", f"evidence.{identifier}.source_id")
            entry["detail"] = "source_id 不存在"
            evidence_audit.append(entry)
            continue
        source = sources[source_id]
        path = source_path(spec_path, source)
        entry["source_path"] = str(path)
        if not record.get("locator"):
            issue(errors, "schema", f"证据 {identifier} 缺少页码、段落、表格单元格或图区等 locator。", f"evidence.{identifier}.locator")
        if not str(record.get("quote", "")).strip():
            issue(errors, "schema", f"证据 {identifier} 缺少支持科学内容的原文 quote。", f"evidence.{identifier}.quote")
        if not path.is_file():
            issue(errors, "source_missing", f"证据 {identifier} 的来源文件不存在：{path}", f"sources.{source_id}.path")
            entry["detail"] = "source_missing"
            evidence_audit.append(entry)
            continue
        digest = file_hash(path)
        entry["sha256"] = digest
        if source.get("sha256") and source["sha256"] != digest:
            issue(errors, "source_sha256_mismatch", f"来源 {source_id} 的 SHA-256 与记录不符。", f"sources.{source_id}.sha256")
        cache_key = str(path)
        if cache_key not in source_text_cache:
            source_text_cache[cache_key] = read_source_text(path)
        text, method = source_text_cache[cache_key]
        entry["extraction"] = method
        if text is None:
            entry["quote_check"] = "not_checked"
            entry["detail"] = method
            issue(warnings, "source_not_checked", f"证据 {identifier} 未能自动核对原文：{method}；须保留定位并人工查看来源。", f"evidence.{identifier}")
        elif normalize_text(record.get("quote", "")) in normalize_text(text):
            entry["quote_check"] = "verified"
        else:
            entry["quote_check"] = "mismatch"
            entry["detail"] = "规范化空白后未找到 quote"
            issue(errors, "quote_mismatch", f"证据 {identifier} 的 quote 未在来源原文中找到；请核对引文与版本。", f"evidence.{identifier}.quote")
        evidence_audit.append(entry)
    layout = None
    layout_summary = {}
    try:
        layout = compute_layout(spec)
        layout_errors, layout_warnings, layout_summary = audit_layout(layout)
        errors.extend(layout_errors)
        warnings.extend(layout_warnings)
    except ToolError as exc:
        issue(errors, "layout", str(exc), "layout")
    for index, annotation in enumerate(spec.get("annotations", [])):
        if annotation.get("position") not in {"panel", "group"}:
            continue
        reference = annotation.get("group_id") or annotation.get("target_id")
        if not reference:
            issue(errors, "schema", f"panel 注释 annotations[{index}] 需要 group_id 或 target_id。", f"annotations[{index}]")
        elif layout is not None and reference not in layout["group_boxes"] and reference not in layout["boxes"]:
            issue(errors, "annotation_target", f"panel 注释引用不存在的分组/实体：{reference}；该子图编号不会出现在图上。", f"annotations[{index}]")
    audit = {
        "schema_version": "1.0",
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "valid": not errors,
        "spec_sha256": data_hash(spec),
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "sources": len(sources),
            "evidence": len(evidence),
            "entities": len(entities),
            "relations": len(relations),
            "groups": len(groups),
        },
        "evidence_audit": evidence_audit,
        "layout_audit": layout_summary,
    }
    return audit, layout


def group_depth(group, groups):
    parents = {item.get("id"): item.get("parent_id") for item in groups}
    depth, current, seen = 0, group.get("parent_id"), set()
    while current and current not in seen:
        seen.add(current)
        depth += 1
        current = parents.get(current)
    return depth


def relation_visual(relation):
    style = dict(RELATIONS.get(relation.get("type"), RELATIONS["unknown"]))
    status = relation.get("status", "supported")
    if status in {"uncertain", "conflicted"}:
        style["dash"] = "5 4"
        style["color"] = PALETTE["uncertain"] if status == "uncertain" else "#D55E00"
    return style


def relation_legend_label(relation_type, status="supported"):
    label = RELATIONS.get(relation_type, RELATIONS["unknown"])["label"]
    if status == "uncertain":
        return label + "（不确定）"
    if status == "conflicted":
        return label + "（来源冲突）"
    return label


def relation_label(relation):
    style = RELATIONS.get(relation.get("type"), RELATIONS["unknown"])
    label = relation.get("label") or style["label"]
    status = relation.get("status", "supported")
    if status == "uncertain" and "不确定" not in label and "?" not in label:
        label += "（不确定）"
    if status == "conflicted" and "冲突" not in label:
        label += "（来源冲突）"
    return label


def esc(value):
    return html.escape(str(value), quote=True)


def svg_text_lines(x, y, lines, font_size, color, anchor="middle", weight="400", extra="", element_id=None):
    id_attr = f' id="{esc(element_id)}"' if element_id else ""
    spans = []
    line_height = font_size * 1.28
    for index, line in enumerate(lines):
        line_y = y + (index - (len(lines) - 1) / 2) * line_height
        spans.append(f'<tspan x="{x:.2f}" y="{line_y:.2f}">{esc(line)}</tspan>')
    return (
        f'<text{id_attr} text-anchor="{anchor}" dominant-baseline="central" font-size="{font_size:.2f}" '
        f'font-weight="{weight}" fill="{color}" {extra}>' + "".join(spans) + "</text>"
    )


def marker_geometry(points, marker, color, stroke_width=2.2, group_id=""):
    """Draw activation/inhibition/sequence symbols as explicit geometry.

    SVG ``<marker>`` elements are ignored by several SVG renderers (MuPDF,
    some editors), which silently turns an inhibition bar into a plain line.
    Explicit polygons keep the symbol identical in every backend.
    """
    if not marker or len(points) < 2:
        return points, []
    (x0, y0), (x1, y1) = points[-2], points[-1]
    dx, dy = x1 - x0, y1 - y0
    distance = math.hypot(dx, dy)
    if distance < 1e-6:
        return points, []
    ux, uy = dx / distance, dy / distance
    px, py = -uy, ux
    attributes = f' class="relation-symbol" data-marker="{marker}"'
    if group_id:
        attributes += f' data-relation="{esc(group_id)}"'
    if marker == "bar":
        half = 7.0
        width = max(2.2, stroke_width * 1.1)
        element = f'<line{attributes} x1="{x1 - half * px:.2f}" y1="{y1 - half * py:.2f}" x2="{x1 + half * px:.2f}" y2="{y1 + half * py:.2f}" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="butt"/>'
        return points, [element]
    if marker == "open":
        depth, half = 11.0, 5.0
        bx, by = x1 - depth * ux, y1 - depth * uy
        width = max(1.6, stroke_width * 0.85)
        element = f'<polyline{attributes} points="{bx + half * px:.2f},{by + half * py:.2f} {x1:.2f},{y1:.2f} {bx - half * px:.2f},{by - half * py:.2f}" fill="none" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
        return points[:-1] + [(bx, by)], [element]
    depth, half = 12.0, 5.5
    bx, by = x1 - depth * ux, y1 - depth * uy
    element = f'<polygon{attributes} points="{x1:.2f},{y1:.2f} {bx + half * px:.2f},{by + half * py:.2f} {bx - half * px:.2f},{by - half * py:.2f}" fill="{color}" stroke="none"/>'
    return points[:-1] + [(bx, by)], [element]


def polyline_label_point(points, font_size=14.0):
    """Place a relation label beside the longest segment, away from the corner.

    Midpoint-of-path labels land on the elbow of an orthogonal connector and
    cross the line; choosing the outward side of the longest segment keeps the
    label in clear space while staying adjacent to its own connector.
    """
    if len(points) < 2:
        return points[0] if points else (0.0, 0.0)
    best = None
    for index in range(len(points) - 1):
        first, second = points[index], points[index + 1]
        length = math.hypot(second[0] - first[0], second[1] - first[1])
        if best is None or length > best[0]:
            best = (length, first, second)
    _, first, second = best
    dx, dy = second[0] - first[0], second[1] - first[1]
    if math.hypot(dx, dy) < 1e-6:
        return first
    ux, uy = dx / math.hypot(dx, dy), dy / math.hypot(dx, dy)
    px, py = -uy, ux
    middle = ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)
    offset = max(12.0, font_size * 0.85)
    candidates = [(middle[0] + px * offset, middle[1] + py * offset), (middle[0] - px * offset, middle[1] - py * offset)]
    others = [point for point in points if point not in (first, second)]
    if not others:
        return candidates[0]
    return max(candidates, key=lambda candidate: min(math.hypot(candidate[0] - point[0], candidate[1] - point[1]) for point in others))


def render_svg(spec, layout, incomplete=False):
    width, height = layout["width"], layout["height"]
    canvas = spec.get("canvas", {})
    background = canvas.get("background", "#FFFFFF")
    font_family = canvas.get("font_family", "Arial, DejaVu Sans, sans-serif")
    text_color = canvas.get("text_color", PALETTE["text"])
    title_font_size = float(canvas.get("title_font_size", 28))
    relation_font_size = float(canvas.get("relation_font_size", 14))
    legend_font_size = float(canvas.get("legend_font_size", 14))
    annotation_font_size = float(canvas.get("annotation_font_size", 12))
    relation_line_width = float(canvas.get("relation_line_width", 2.2))
    node_line_width = float(canvas.get("node_line_width", 2.0))
    group_line_width = float(canvas.get("group_line_width", 1.4))
    export = spec.get("export", {})
    width_mm = float(export.get("width_mm", 180))
    height_mm = width_mm * height / width
    spec_digest = data_hash(spec)
    metadata = {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "spec_sha256": spec_digest,
        "entities": {e["id"]: e.get("evidence_ids", []) for e in spec.get("entities", [])},
        "relations": {r["id"]: r.get("evidence_ids", []) for r in spec.get("relations", [])},
        "groups": {g["id"]: g.get("evidence_ids", []) for g in spec.get("groups", [])},
        "sources": spec.get("sources", []),
        "evidence": spec.get("evidence", []),
    }
    colors = sorted({relation_visual(relation)["color"] for relation in spec.get("relations", [])})
    output = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{width_mm:.4f}mm" height="{height_mm:.4f}mm" viewBox="0 0 {width:g} {height:g}" role="img" aria-labelledby="figure-title figure-desc" font-family="{esc(font_family)}">',
        f'<title id="figure-title">{esc(spec.get("title", "Scientific schematic"))}</title>',
        f'<desc id="figure-desc">{esc(spec.get("description", "Evidence-linked scientific relationship schematic"))}</desc>',
        f'<metadata id="source-map">{esc(canonical_json(metadata))}</metadata>',
    ]
    output.extend([
        f'<g id="layer-background" inkscape:groupmode="layer" inkscape:label="Background"><rect x="0" y="0" width="{width:g}" height="{height:g}" fill="{background}"/></g>',
        '<g id="layer-title" inkscape:groupmode="layer" inkscape:label="Title">',
        svg_text_lines(width / 2, 42, wrap_text(spec.get("title", ""), title_font_size, width - 2 * layout["margin"]), title_font_size, text_color, weight="600", element_id="figure-caption"),
        "</g>",
        '<g id="layer-groups" inkscape:groupmode="layer" inkscape:label="Containment groups">',
    ])
    all_groups = spec.get("groups", [])
    groups = sorted(all_groups, key=lambda group: (group_depth(group, all_groups), group.get("id", "")))
    for group in groups:
        box = layout["group_boxes"].get(group.get("id"))
        if not box:
            continue
        color = group.get("color", PALETTE["muted"])
        output.append(f'<g id="group-{esc(group["id"])}" data-evidence="{esc(" ".join(group.get("evidence_ids", [])))}">')
        output.append(f'<title>{esc(group.get("label", group["id"]))}</title>')
        output.append(f'<rect x="{box["x"]:.2f}" y="{box["y"]:.2f}" width="{box["w"]:.2f}" height="{box["h"]:.2f}" rx="8" fill="{mix_with_white(color, 0.94)}" stroke="{color}" stroke-width="{group_line_width:g}" stroke-dasharray="6 4"/>')
        output.append(svg_text_lines(box["x"] + 12, box["y"] + 16, [group.get("label", group["id"])], 15, text_color, anchor="start", weight="600", element_id=f"group-{group['id']}-label"))
        output.append("</g>")
    output.extend(["</g>", '<g id="layer-edges" inkscape:groupmode="layer" inkscape:label="Relationships">'])
    for relation in spec.get("relations", []):
        edge = layout["edges"].get(relation.get("id"))
        if not edge:
            continue
        style = relation_visual(relation)
        color = style["color"]
        relation_id = str(relation.get("id", ""))
        line_points, symbols = marker_geometry(edge["points"], style["marker"], color, relation_line_width, relation_id)
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in line_points)
        dash = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
        output.append(f'<g id="relation-{esc(relation["id"])}" data-source="{esc(relation.get("source", ""))}" data-target="{esc(relation.get("target", ""))}" data-relation-type="{esc(relation.get("type", "unknown"))}" data-status="{esc(relation.get("status", "supported"))}" data-evidence="{esc(" ".join(relation.get("evidence_ids", [])))}">')
        output.append(f'<title>{esc(relation.get("source", ""))} {esc(relation_label(relation))} {esc(relation.get("target", ""))}</title>')
        output.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="{relation_line_width:g}" stroke-linecap="round" stroke-linejoin="round"{dash}/>')
        output.extend(symbols)
        output.append("</g>")
    output.extend(["</g>", '<g id="layer-nodes" inkscape:groupmode="layer" inkscape:label="Entities">'])
    for entity in spec.get("entities", []):
        box = layout["boxes"].get(entity.get("id"))
        if not box:
            continue
        color = entity.get("color", PALETTE.get(entity.get("kind", "default"), PALETTE["default"]))
        output.append(f'<g id="node-{esc(entity["id"])}" data-label="{esc(entity.get("label", ""))}" data-kind="{esc(entity.get("kind", "default"))}" data-evidence="{esc(" ".join(entity.get("evidence_ids", [])))}">')
        output.append(f'<title>{esc(entity.get("label", entity["id"]))}</title>')
        output.append(f'<rect x="{box["x"]:.2f}" y="{box["y"]:.2f}" width="{box["w"]:.2f}" height="{box["h"]:.2f}" rx="8" fill="{entity.get("fill", mix_with_white(color))}" stroke="{color}" stroke-width="{node_line_width:g}"/>')
        output.append(svg_text_lines(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2, box["lines"], box["font_size"], text_color, weight="500", element_id=f"node-{entity['id']}-label"))
        output.append("</g>")
    output.extend(["</g>", '<g id="layer-edge-labels" inkscape:groupmode="layer" inkscape:label="Relationship labels">'])
    for relation in spec.get("relations", []):
        edge = layout["edges"].get(relation.get("id"))
        if not edge:
            continue
        label = relation_label(relation)
        x, y = edge["label_point"]
        label_width = text_width(label, relation_font_size) + 12
        label_height = relation_font_size * 1.7
        output.append(f'<g id="relation-label-{esc(relation["id"])}">')
        output.append(f'<rect x="{x - label_width / 2:.2f}" y="{y - label_height / 2:.2f}" width="{label_width:.2f}" height="{label_height:.2f}" rx="3" fill="{background}"/>')
        output.append(svg_text_lines(x, y, [label], relation_font_size, relation_visual(relation)["color"], weight="500", element_id=f"relation-{relation['id']}-label"))
        output.append("</g>")
    output.extend(["</g>", '<g id="layer-legend" inkscape:groupmode="layer" inkscape:label="Legend and notes">'])
    model = legend_layout(spec, width, layout["margin"], height - legend_height(spec))
    if model["show"]:
        block_height = model["height"]
        top = height - block_height
        output.append(f'<rect x="0" y="{top:.2f}" width="{width:g}" height="{block_height}" fill="{background}" stroke="#DDDDDD"/>')
        for item in model["items"]:
            if item["kind"] == "title":
                output.append(svg_text_lines(item["x"], item["y"], [item["text"]], legend_font_size + 1, text_color, anchor="start", weight="600"))
            elif item["kind"] == "relation":
                style = relation_visual({"type": item["relation_type"], "status": item.get("status", "supported")})
                sample_points, symbols = marker_geometry(
                    [(item["x"], item["y"]), (item["x"] + 54, item["y"])],
                    style["marker"], style["color"], relation_line_width, f"legend-{item['relation_type']}")
                dash = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
                sample = " ".join(f"{px:.2f},{py:.2f}" for px, py in sample_points)
                output.append(f'<polyline points="{sample}" fill="none" stroke="{style["color"]}" stroke-width="{relation_line_width:g}" stroke-linecap="round"{dash}/>')
                output.extend(symbols)
                output.append(svg_text_lines(item["x"] + 66, item["y"], [relation_legend_label(item["relation_type"], item.get("status", "supported"))], legend_font_size, text_color, anchor="start"))
            elif item["kind"] == "swatch":
                output.append(f'<rect x="{item["x"]:.2f}" y="{item["y"] - 7:.2f}" width="22" height="14" rx="3" fill="{mix_with_white(item["color"])}" stroke="{item["color"]}" stroke-width="1.8"/>')
                output.append(svg_text_lines(item["x"] + 30, item["y"], [item["label"]], legend_font_size - 1, text_color, anchor="start"))
            elif item["kind"] == "line":
                dash = f' stroke-dasharray="{item["dash"]}"' if item["dash"] else ""
                output.append(f'<line x1="{item["x"]:.2f}" y1="{item["y"]:.2f}" x2="{item["x"] + 22:.2f}" y2="{item["y"]:.2f}" stroke="{item["color"]}" stroke-width="{relation_line_width:g}"{dash}/>')
                output.append(svg_text_lines(item["x"] + 30, item["y"], [item["label"]], legend_font_size - 1, text_color, anchor="start"))
    for annotation in spec.get("annotations", []):
        if annotation.get("position", "bottom_left") == "bottom_left":
            output.append(svg_text_lines(layout["margin"], height - 12, [annotation.get("text", "")], annotation_font_size, PALETTE["muted"], anchor="start"))
        elif annotation.get("position") in {"panel", "group"}:
            reference = annotation.get("group_id") or annotation.get("target_id")
            target = layout["group_boxes"].get(reference) or layout["boxes"].get(reference)
            if target:
                label = annotation.get("text", "")
                size = float(annotation.get("font_size", 22))
                anchor = annotation.get("anchor", "start")
                x = target["x"] + float(annotation.get("dx", 0))
                y = target["y"] - float(annotation.get("dy", 12))
                halo = f'stroke="{background}" stroke-width="5" paint-order="stroke" stroke-linejoin="round"'
                output.append(f'<g id="panel-label-{esc(annotation.get("id", reference))}">')
                output.append(svg_text_lines(x, y, [label], size, annotation.get("color", text_color), anchor=anchor, weight=annotation.get("weight", "700"), extra=halo))
                output.append("</g>")
        elif annotation.get("position") == "absolute":
            font_size = float(annotation.get("font_size", 14))
            max_width = float(annotation.get("max_width", width - 2 * layout["margin"]))
            lines = wrap_text(annotation.get("text", ""), font_size, max_width)
            output.append(svg_text_lines(float(annotation.get("x", 0)), float(annotation.get("y", 0)), lines, font_size, annotation.get("color", text_color), anchor=annotation.get("anchor", "start"), weight=annotation.get("weight", "400")))
    if incomplete:
        output.append(svg_text_lines(width / 2, 78, ["DRAFT — SOURCE GAPS / 来源缺口草稿"], 16, "#D55E00", weight="700"))
    output.extend(["</g>", "</svg>"])
    return "\n".join(output) + "\n"


def validate_command(args):
    spec = load_json(args.spec)
    spec, canvas_fit = resolve_canvas(spec)
    audit, _ = validate_spec(spec, args.spec)
    if canvas_fit:
        audit["canvas_fit"] = canvas_fit
    write_json(args.audit, audit)
    print(json.dumps({"valid": audit["valid"], "errors": len(audit["errors"]), "warnings": len(audit["warnings"]), "audit": str(args.audit)}, ensure_ascii=False))
    return 0 if audit["valid"] else 1


def draw_matplotlib(spec, layout, fmt, output_path, width_mm, dpi):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.path import Path as MplPath
    from matplotlib.patches import FancyBboxPatch, PathPatch, Polygon, Rectangle

    stack, font_details, mapping = resolve_font_stack(spec)
    resolved_families = [family for family in stack if mapping is None or family in mapping]
    resolved_files = [mapping[family] for family in resolved_families] if mapping else []
    if not resolved_families:
        resolved_families = ["DejaVu Sans"]
        resolved_files = []
    # A *list* of families (not "sans-serif") enables per-glyph fallback, so a
    # CJK character in an Arial label still finds a font that has the glyph.
    matplotlib.rcParams["font.family"] = resolved_families
    matplotlib.rcParams["font.sans-serif"] = resolved_families
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    width, height = layout["width"], layout["height"]
    height_mm = width_mm * height / width
    figure = plt.figure(figsize=(width_mm / 25.4, height_mm / 25.4))
    axis = figure.add_axes([0, 0, 1, 1])
    axis.set_xlim(0, width)
    axis.set_ylim(height, 0)
    axis.axis("off")
    background = spec.get("canvas", {}).get("background", "#FFFFFF")
    text_color = spec.get("canvas", {}).get("text_color", PALETTE["text"])
    title_font_size = float(spec.get("canvas", {}).get("title_font_size", 28))
    relation_font_size = float(spec.get("canvas", {}).get("relation_font_size", 14))
    legend_font_size = float(spec.get("canvas", {}).get("legend_font_size", 14))
    annotation_font_size = float(spec.get("canvas", {}).get("annotation_font_size", 12))
    relation_line_width = float(spec.get("canvas", {}).get("relation_line_width", 2.2))
    node_line_width = float(spec.get("canvas", {}).get("node_line_width", 2.0))
    group_line_width = float(spec.get("canvas", {}).get("group_line_width", 1.4))
    axis.add_patch(Rectangle((0, 0), width, height, facecolor=background, edgecolor="none"))
    font_scale = min(width_mm / 25.4 * 72 / width, height_mm / 25.4 * 72 / height)

    def add_text(x, y, text, size, color=text_color, ha="center", weight="normal"):
        axis.text(x, y, text, fontsize=size * font_scale, color=color, ha=ha, va="center", fontweight=weight, linespacing=1.28)

    add_text(width / 2, 42, "\n".join(wrap_text(spec.get("title", ""), title_font_size, width - 2 * layout["margin"])), title_font_size, weight="semibold")
    all_groups = spec.get("groups", [])
    for group in sorted(all_groups, key=lambda item: (group_depth(item, all_groups), item.get("id", ""))):
        box = layout["group_boxes"].get(group.get("id"))
        if not box:
            continue
        color = group.get("color", PALETTE["muted"])
        axis.add_patch(FancyBboxPatch((box["x"], box["y"]), box["w"], box["h"], boxstyle="round,pad=0,rounding_size=8", facecolor=mix_with_white(color, 0.94), edgecolor=color, linewidth=group_line_width * font_scale, linestyle="--"))
        add_text(box["x"] + 12, box["y"] + 16, group.get("label", group["id"]), 15, ha="left", weight="semibold")
    for relation in spec.get("relations", []):
        edge = layout["edges"].get(relation.get("id"))
        if not edge:
            continue
        style = relation_visual(relation)
        points = edge["points"]
        path = MplPath(points, [MplPath.MOVETO] + [MplPath.LINETO] * (len(points) - 1))
        axis.add_patch(PathPatch(path, facecolor="none", edgecolor=style["color"], linewidth=relation_line_width * font_scale, linestyle="--" if style["dash"] else "-", capstyle="round", joinstyle="round"))
        if style["marker"] and len(points) >= 2:
            end = points[-1]
            previous = points[-2]
            dx, dy = end[0] - previous[0], end[1] - previous[1]
            length = math.hypot(dx, dy)
            if length:
                ux, uy = dx / length, dy / length
                px, py = -uy, ux
                if style["marker"] == "bar":
                    axis.plot([end[0] - 7 * px, end[0] + 7 * px], [end[1] - 7 * py, end[1] + 7 * py], color=style["color"], linewidth=2.4 * font_scale, solid_capstyle="butt")
                else:
                    base = (end[0] - 12 * ux, end[1] - 12 * uy)
                    triangle = [end, (base[0] + 5 * px, base[1] + 5 * py), (base[0] - 5 * px, base[1] - 5 * py)]
                    if style["marker"] == "open":
                        axis.plot([triangle[1][0], end[0], triangle[2][0]], [triangle[1][1], end[1], triangle[2][1]], color=style["color"], linewidth=1.8 * font_scale)
                    else:
                        axis.add_patch(Polygon(triangle, closed=True, facecolor=style["color"], edgecolor=style["color"]))
    for entity in spec.get("entities", []):
        box = layout["boxes"].get(entity.get("id"))
        if not box:
            continue
        color = entity.get("color", PALETTE.get(entity.get("kind", "default"), PALETTE["default"]))
        axis.add_patch(FancyBboxPatch((box["x"], box["y"]), box["w"], box["h"], boxstyle="round,pad=0,rounding_size=8", facecolor=entity.get("fill", mix_with_white(color)), edgecolor=color, linewidth=node_line_width * font_scale))
        add_text(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2, "\n".join(box["lines"]), box["font_size"], weight="medium")
    for relation in spec.get("relations", []):
        edge = layout["edges"].get(relation.get("id"))
        if not edge:
            continue
        x, y = edge["label_point"]
        add_text(x, y, relation_label(relation), relation_font_size, color=relation_visual(relation)["color"], weight="medium")
        # A white backing is drawn separately to mask the connector.
        texts = axis.texts[-1:]
        for text in texts:
            text.set_bbox({"facecolor": background, "edgecolor": "none", "pad": 2.0})
    model = legend_layout(spec, width, layout["margin"], height - legend_height(spec))
    if model["show"]:
        block_height = model["height"]
        top = height - block_height
        axis.add_patch(Rectangle((0, top), width, block_height, facecolor=background, edgecolor="#DDDDDD", linewidth=0.7 * font_scale))
        for item in model["items"]:
            if item["kind"] == "title":
                add_text(item["x"], item["y"], item["text"], legend_font_size + 1, ha="left", weight="semibold")
            elif item["kind"] == "relation":
                style = relation_visual({"type": item["relation_type"], "status": item.get("status", "supported")})
                points, _ = marker_geometry([(item["x"], item["y"]), (item["x"] + 54, item["y"])], style["marker"], style["color"], relation_line_width)
                axis.plot([p[0] for p in points], [p[1] for p in points], color=style["color"], linewidth=relation_line_width * font_scale, linestyle="--" if style["dash"] else "-")
                if style["marker"] == "bar":
                    axis.plot([item["x"] + 54, item["x"] + 54], [item["y"] - 7, item["y"] + 7], color=style["color"], linewidth=2.4 * font_scale)
                elif style["marker"]:
                    axis.add_patch(Polygon([(item["x"] + 54, item["y"]), (item["x"] + 42, item["y"] - 5), (item["x"] + 42, item["y"] + 5)], closed=True, facecolor=style["color"] if style["marker"] == "arrow" else background, edgecolor=style["color"], linewidth=1.4 * font_scale))
                add_text(item["x"] + 66, item["y"], relation_legend_label(item["relation_type"], item.get("status", "supported")), legend_font_size, ha="left")
            elif item["kind"] == "swatch":
                axis.add_patch(FancyBboxPatch((item["x"], item["y"] - 7), 22, 14, boxstyle="round,pad=0,rounding_size=3", facecolor=mix_with_white(item["color"]), edgecolor=item["color"], linewidth=1.8 * font_scale))
                add_text(item["x"] + 30, item["y"], item["label"], legend_font_size - 1, ha="left")
            elif item["kind"] == "line":
                axis.plot([item["x"], item["x"] + 22], [item["y"], item["y"]], color=item["color"], linewidth=relation_line_width * font_scale, linestyle="--" if item["dash"] else "-")
                add_text(item["x"] + 30, item["y"], item["label"], legend_font_size - 1, ha="left")
    for annotation in spec.get("annotations", []):
        if annotation.get("position", "bottom_left") == "bottom_left":
            add_text(layout["margin"], height - 12, annotation.get("text", ""), annotation_font_size, color=PALETTE["muted"], ha="left")
        elif annotation.get("position") in {"panel", "group"}:
            reference = annotation.get("group_id") or annotation.get("target_id")
            target = layout["group_boxes"].get(reference) or layout["boxes"].get(reference)
            if target:
                anchor = {"start": "left", "end": "right", "middle": "center"}.get(annotation.get("anchor", "start"), "left")
                add_text(target["x"] + float(annotation.get("dx", 0)), target["y"] - float(annotation.get("dy", 12)), annotation.get("text", ""), float(annotation.get("font_size", 22)), color=annotation.get("color", text_color), ha=anchor, weight="bold")
                for text in axis.texts[-1:]:
                    text.set_bbox({"facecolor": background, "edgecolor": "none", "pad": 1.5})
        elif annotation.get("position") == "absolute":
            font_size = float(annotation.get("font_size", 14))
            max_width = float(annotation.get("max_width", width - 2 * layout["margin"]))
            lines = wrap_text(annotation.get("text", ""), font_size, max_width)
            anchor = {"start": "left", "end": "right", "middle": "center"}.get(annotation.get("anchor", "start"), annotation.get("anchor", "left"))
            add_text(float(annotation.get("x", 0)), float(annotation.get("y", 0)), "\n".join(lines), font_size, color=annotation.get("color", text_color), ha=anchor, weight=annotation.get("weight", "normal"))
    metadata = {"Title": spec.get("title", "Scientific schematic"), "Creator": TOOL_NAME + " " + TOOL_VERSION}
    if fmt == "png":
        metadata = {"Title": metadata["Title"], "Software": metadata["Creator"]}
    elif fmt == "tiff":
        metadata = {}
    save_options = {"facecolor": background, "edgecolor": "none"}
    if metadata:
        save_options["metadata"] = metadata
    if fmt == "tiff":
        save_options["pil_kwargs"] = {"compression": "tiff_lzw", "dpi": (dpi, dpi)}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        figure.savefig(output_path, format=fmt, dpi=dpi, **save_options)
    plt.close(figure)
    missing_glyphs = sorted({str(item.message) for item in caught if "missing from font" in str(item.message)})
    return {
        "configured_font_families": font_details["configured"],
        "resolved_font_families": resolved_families,
        "resolved_font_files": resolved_files,
        "font_substituted": font_details["substituted"],
        "cjk_capable_families": font_details["cjk_capable"][:4],
        "missing_glyph_warnings": len(missing_glyphs),
        "glyph_gaps": missing_glyphs[:6],
    }


def export_one(backend, fmt, svg_path, output_path, spec, layout, width_mm, dpi, pixel_width, pixel_height):
    details = {}
    if backend == "cairosvg":
        import cairosvg
        if fmt == "png":
            cairosvg.svg2png(url=str(svg_path), write_to=str(output_path), output_width=pixel_width, output_height=pixel_height)
        elif fmt == "pdf":
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(output_path))
        else:
            raise ToolError(f"CairoSVG 不支持 {fmt}。")
    elif backend == "pymupdf":
        import fitz

        document = fitz.open(str(svg_path))
        try:
            if fmt == "png":
                page = document[0]
                zoom = pixel_width / page.rect.width
                pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                pixmap.save(str(output_path))
                details = {"renderer": "mupdf", "render_dpi": round(zoom * 72, 2)}
            elif fmt == "pdf":
                Path(output_path).write_bytes(document.convert_to_pdf())
                details = {"renderer": "mupdf", "vector": True}
            else:
                raise ToolError(f"PyMuPDF 后端不支持 {fmt}。")
        finally:
            document.close()
    elif backend == "matplotlib":
        details = draw_matplotlib(spec, layout, fmt, str(output_path), width_mm, dpi)
    elif backend == "inkscape":
        executable = shutil.which("inkscape")
        command = [executable, str(svg_path), f"--export-type={fmt}", f"--export-filename={output_path}"]
        if fmt == "png":
            command.extend([f"--export-width={pixel_width}", f"--export-height={pixel_height}"])
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if completed.returncode:
            raise ToolError(completed.stderr.decode("utf-8", "replace")[:500])
    elif backend == "rsvg-convert":
        executable = shutil.which("rsvg-convert")
        command = [executable, "-f", fmt, "-o", str(output_path)]
        if fmt == "png":
            command.extend(["-w", str(pixel_width), "-h", str(pixel_height)])
        command.append(str(svg_path))
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if completed.returncode:
            raise ToolError(completed.stderr.decode("utf-8", "replace")[:500])
    elif backend == "convert":
        executable = shutil.which("convert")
        command = [executable, "-background", "white", "-density", str(dpi), str(svg_path)]
        if fmt == "png":
            command.extend(["-resize", f"{pixel_width}x{pixel_height}!"])
        command.append(str(output_path))
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if completed.returncode:
            raise ToolError(completed.stderr.decode("utf-8", "replace")[:500])
    else:
        raise ToolError(f"未知导出后端 {backend}。")
    if not Path(output_path).is_file() or Path(output_path).stat().st_size == 0:
        raise ToolError("后端未生成非空文件。")
    return details


def set_png_dpi(path, dpi):
    path = Path(path)
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ToolError("不是有效 PNG。")
    offset = 8
    chunks = []
    found = False
    ppm = round(dpi / 0.0254)
    payload = struct.pack(">IIB", ppm, ppm, 1)
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        body = data[offset + 8:offset + 8 + length]
        if kind == b"pHYs":
            body = payload
            found = True
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        chunks.append(struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc))
        if kind == b"IHDR" and not found:
            crc = zlib.crc32(b"pHYs" + payload) & 0xFFFFFFFF
            chunks.append(struct.pack(">I", len(payload)) + b"pHYs" + payload + struct.pack(">I", crc))
            found = True
        offset += 12 + length
    path.write_bytes(data[:8] + b"".join(chunks))


def png_dimensions(path):
    data = Path(path).read_bytes()[:24]
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ToolError("PNG 签名或 IHDR 无效。")
    return struct.unpack(">II", data[16:24])


def normalize_png_dimensions(path, expected_width, expected_height, dpi):
    size_changed = png_dimensions(path) != (expected_width, expected_height)
    data = Path(path).read_bytes()
    rgb_changed = len(data) > 25 and data[25] != 2
    if not size_changed and not rgb_changed:
        return False
    try:
        from PIL import Image
    except ImportError as exc:
        raise ToolError("PNG 尺寸或 RGB 色彩类型需要归一化，但 Pillow 不可用。") from exc
    with Image.open(path) as image:
        if size_changed:
            image = image.resize((expected_width, expected_height), Image.Resampling.LANCZOS)
        if image.mode != "RGB":
            if "A" in image.getbands():
                rgba = image.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
                image = rgb
            else:
                image = image.convert("RGB")
        image.save(path, format="PNG", dpi=(dpi, dpi))
    return size_changed


def normalize_tiff_dimensions(path, expected_width, expected_height, dpi):
    try:
        from PIL import Image
    except ImportError:
        return False
    with Image.open(path) as image:
        changed = image.size != (expected_width, expected_height)
        if changed:
            image = image.resize((expected_width, expected_height), Image.Resampling.LANCZOS)
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        image.save(path, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
    return changed


def artifact_record(path, output_dir, role, editable=False):
    path = Path(path)
    record = {
        "path": str(path.relative_to(output_dir)),
        "format": path.suffix.lower().lstrip("."),
        "role": role,
        "editable": editable,
        "bytes": path.stat().st_size,
        "sha256": file_hash(path),
    }
    if path.suffix.lower() == ".png":
        width, height = png_dimensions(path)
        record["pixel_width"], record["pixel_height"] = width, height
    elif path.suffix.lower() in {".tif", ".tiff"} and importlib.util.find_spec("PIL"):
        from PIL import Image
        with Image.open(path) as image:
            record["pixel_width"], record["pixel_height"] = image.size
            measured_dpi = image.info.get("dpi")
            record["dpi"] = [float(value) for value in measured_dpi] if measured_dpi else None
    return record


def png_dpi(path):
    data = Path(path).read_bytes()
    offset = 8
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        if kind == b"pHYs" and length == 9:
            x_ppm, y_ppm, unit = struct.unpack(">IIB", data[offset + 8:offset + 17])
            if unit == 1:
                return x_ppm * 0.0254, y_ppm * 0.0254
        offset += 12 + length
    return None


def verify_artifact(path, fmt, expected_pixels=None, expected_dpi=None, expected_page_mm=None):
    path = Path(path)
    result = {"path": str(path), "format": fmt, "exists": path.is_file(), "checks": []}
    if not path.is_file() or path.stat().st_size == 0:
        result["valid"] = False
        result["checks"].append("missing_or_empty")
        return result
    if fmt == "svg":
        import xml.etree.ElementTree as ET
        try:
            root = ET.parse(path).getroot()
            ns = {"svg": "http://www.w3.org/2000/svg"}
            texts = root.findall(".//svg:text", ns)
            layers = root.findall(".//svg:g[@inkscape:groupmode='layer']", {"svg": "http://www.w3.org/2000/svg", "inkscape": "http://www.inkscape.org/namespaces/inkscape"})
            result["checks"].append(f"text_elements={len(texts)}")
            result["checks"].append(f"editable_layers={len(layers)}")
            result["valid"] = len(texts) > 0 and len(layers) >= 5
        except Exception as exc:
            result["valid"] = False
            result["checks"].append(f"xml_error={exc}")
    elif fmt == "png":
        try:
            width, height = png_dimensions(path)
            result["checks"].append(f"dimensions={width}x{height}")
            result["valid"] = not expected_pixels or (width, height) == expected_pixels
            if expected_pixels and (width, height) != expected_pixels:
                result["checks"].append(f"expected={expected_pixels[0]}x{expected_pixels[1]}")
            measured_dpi = png_dpi(path)
            if expected_dpi:
                result["checks"].append(f"dpi={measured_dpi}")
                if not measured_dpi or any(abs(value - expected_dpi) > 1 for value in measured_dpi):
                    result["valid"] = False
        except ToolError as exc:
            result["valid"] = False
            result["checks"].append(str(exc))
    elif fmt == "pdf":
        data = path.read_bytes()
        result["valid"] = data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:]
        result["checks"].append("pdf_header_and_eof")
        executable = shutil.which("pdfinfo")
        if executable and expected_page_mm:
            completed = subprocess.run([executable, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            text = completed.stdout.decode("utf-8", "replace")
            match = re.search(r"Page size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", text)
            if match:
                measured = (float(match.group(1)) / 72 * 25.4, float(match.group(2)) / 72 * 25.4)
                result["page_size_mm"] = measured
                result["checks"].append(f"page_size_mm={measured[0]:.3f}x{measured[1]:.3f}")
                if any(abs(measured[index] - expected_page_mm[index]) > 0.2 for index in (0, 1)):
                    result["valid"] = False
            else:
                result["checks"].append("page_size_not_checked")
        if "page_size_mm" not in result and expected_page_mm:
            try:
                import fitz
                with fitz.open(str(path)) as doc:
                    rect = doc[0].rect
                measured = (rect.width / 72 * 25.4, rect.height / 72 * 25.4)
                result["page_size_mm"] = measured
                result["checks"].append(f"page_size_mm={measured[0]:.3f}x{measured[1]:.3f}")
                if any(abs(measured[index] - expected_page_mm[index]) > 0.5 for index in (0, 1)):
                    result["valid"] = False
            except Exception:
                result["checks"].append("page_size_not_checked")
        fonts = shutil.which("pdffonts")
        if fonts:
            completed = subprocess.run([fonts, str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            lines = completed.stdout.decode("utf-8", "replace").splitlines()
            result["font_audit"] = [line.strip() for line in lines[2:] if line.strip()]
    elif fmt == "tiff":
        try:
            from PIL import Image
            with Image.open(path) as image:
                measured_size = image.size
                measured_dpi = image.info.get("dpi")
                result["checks"].append(f"dimensions={measured_size[0]}x{measured_size[1]}")
                result["checks"].append(f"dpi={measured_dpi}")
                result["valid"] = not expected_pixels or measured_size == expected_pixels
                if expected_dpi and (not measured_dpi or any(abs(value - expected_dpi) > 1 for value in measured_dpi)):
                    result["valid"] = False
        except ImportError:
            result["valid"] = True
            result["checks"].append("nonempty_file; detailed_tiff_audit_requires_Pillow")
    else:
        result["valid"] = True
        result["checks"].append("nonempty_file")
    return result


def verify_svg_symbols(svg_text, spec):
    """Every directed relation must carry a real, renderable symbol element."""
    missing = []
    checked = 0
    for relation in spec.get("relations", []):
        style = relation_visual(relation)
        if not style["marker"]:
            continue
        checked += 1
        if f'data-relation="{relation.get("id", "")}"' not in svg_text:
            missing.append(str(relation.get("id", "")))
    return {"valid": not missing, "checked": checked, "missing": missing}


def load_preset(name):
    """Load a journal preset from ``assets/presets.json`` (width, dpi, formats)."""
    if not name:
        return {}
    path = Path(__file__).resolve().parent.parent / "assets" / "presets.json"
    if not path.is_file():
        raise ToolError(f"找不到预设文件：{path}")
    presets = load_json(path)
    for key in ("journal_presets", "export_presets"):
        if name in presets.get(key, {}):
            return dict(presets[key][name], preset=name, preset_group=key)
    raise ToolError(f"预设不存在：{name}；可用预设见 assets/presets.json")


def _svg_aspect(svg_text):
    """(width, height) from viewBox or width/height attributes; None if unknown."""
    import re as _re
    match = _re.search(r'viewBox\s*=\s*"([^"]+)"', svg_text)
    if match:
        parts = [float(x) for x in _re.split(r"[\s,]+", match.group(1).strip()) if x]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            return parts[2], parts[3]
    w = _re.search(r'\swidth\s*=\s*"([\d.]+)', svg_text)
    h = _re.search(r'\sheight\s*=\s*"([\d.]+)', svg_text)
    if w and h and float(w.group(1)) > 0 and float(h.group(1)) > 0:
        return float(w.group(1)), float(h.group(1))
    return None


def _fit_pdf_page(path, width_mm, height_mm):
    """Scale a converted PDF page to the exact physical size, keeping vectors."""
    try:
        import fitz
    except ImportError:
        return False
    target_w, target_h = width_mm / 25.4 * 72, height_mm / 25.4 * 72
    with fitz.open(str(path)) as doc:
        page = doc[0]
        if abs(page.rect.width - target_w) < 0.5 and abs(page.rect.height - target_h) < 0.5:
            return False
        new = fitz.open()
        try:
            new_page = new.new_page(width=target_w, height=target_h)
            new_page.show_pdf_page(new_page.rect, doc, 0)
            data = new.tobytes()
        finally:
            new.close()
    Path(path).write_bytes(data)
    return True


def tree_command(args):
    """Lay out a containment tree (structure spec) into a scene.json for export."""
    spec = load_json(args.spec)
    root = spec["root"]
    leaf_w = float(spec.get("leaf_width", 170))
    leaf_h = float(spec.get("leaf_height", 64))
    gap_x = float(spec.get("gap_x", 40))
    gap_y = float(spec.get("gap_y", 48))
    pad, title = 22.0, 28.0
    entities_meta, group_meta, positions = {}, {}, {}
    kind_default = spec.get("kind_default", "process")

    def collect(node, parent_group=None):
        if not node.get("members"):
            entities_meta[node["id"]] = {
                "id": node["id"], "label": node.get("label", node["id"]),
                "kind": node.get("kind", kind_default), "width": leaf_w, "height": leaf_h,
                "evidence_ids": node.get("evidence_ids", []),
            }
            return
        meta = {"id": node["id"], "label": node.get("label", node["id"]), "member_ids": [],
                "evidence_ids": node.get("evidence_ids", [])}
        if parent_group:
            meta["parent_id"] = parent_group
        group_meta[node["id"]] = meta
        for child in node["members"]:
            if child.get("members"):
                meta["member_ids"]  # parent link set by collect(child, node id)
                collect(child, node["id"])
            else:
                collect(child)
                meta["member_ids"].append(child["id"])

    def size(node):
        if not node.get("members"):
            return leaf_w, leaf_h
        measured = [(child, size(child)) for child in node["members"]]
        cols = max(1, int(node.get("columns", spec.get("columns", 1))))
        rows = [measured[i:i + cols] for i in range(0, len(measured), cols)]
        row_sizes = []
        content_w, content_h = 0.0, 0.0
        for row in rows:
            rw = sum(item[1][0] for item in row) + gap_x * (len(row) - 1)
            rh = max(item[1][1] for item in row)
            row_sizes.append((rw, rh))
            content_w = max(content_w, rw)
            content_h += rh
        content_h += gap_y * (len(rows) - 1)
        placements = []
        cy = 0.0
        for row, (rw, rh) in zip(rows, row_sizes):
            cx = (content_w - rw) / 2.0
            for child, child_size in row:
                placements.append((child, cx, cy))
                cx += child_size[0] + gap_x
            cy += rh + gap_y
        node["_placements"] = placements
        return content_w + 2 * pad, content_h + 2 * pad + title

    def place(node, bx, by):
        if not node.get("members"):
            positions[node["id"]] = (bx, by)
            return
        ox, oy = bx + pad, by + pad + title
        for child, dx, dy in node.get("_placements", []):
            place(child, ox + dx, oy + dy)

    collect(root)
    total_w, total_h = size(root)
    margin = float(spec.get("margin", 60))
    place(root, margin, 90)
    entities = []
    for identifier, (x, y) in positions.items():
        entity = dict(entities_meta[identifier])
        entity["x"], entity["y"] = round(x, 1), round(y, 1)
        entities.append(entity)
    scene = {
        "schema_version": "1.0",
        "title": spec.get("title", ""),
        "description": spec.get("description", ""),
        "canvas": {"width": math.ceil(total_w + 2 * margin), "height": "auto", "background": "#FFFFFF",
                   "font_family": spec.get("font_family", "Arial, DejaVu Sans, Noto Sans CJK SC, sans-serif"),
                   "font_size": spec.get("font_size", 16)},
        "layout": {"mode": "manual", "margin": margin},
        "export": {"width_mm": spec.get("width_mm", 180), "dpi": spec.get("dpi", 300), "color_mode": "RGB"},
        "sources": spec.get("sources", []),
        "evidence": spec.get("evidence", []),
        "entities": entities,
        "relations": [],
        "groups": list(group_meta.values()),
        "legend": {"show": True, "title": spec.get("legend_title", "图例"), "kind_legend": True},
    }
    if spec.get("panel"):
        scene["annotations"] = [{"id": "panel_a", "text": spec["panel"], "position": "panel", "group_id": root["id"], "font_size": 22}]
    if spec.get("annotations"):
        scene.setdefault("annotations", []).extend(spec["annotations"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, scene)
    print(json.dumps({"status": "tree_scene", "entities": len(entities), "groups": len(group_meta),
                      "canvas": scene["canvas"]["width"], "out": str(out)}, ensure_ascii=False))
    return 0


def svg_export_command(args):
    """Render an existing (possibly edited) SVG to real PNG/PDF/EPS/TIFF with checks."""
    source = Path(args.svg)
    if not source.is_file():
        raise ToolError(f"SVG 不存在：{source}")
    svg_text = source.read_text(encoding="utf-8", errors="replace")
    aspect = _svg_aspect(svg_text)
    if aspect is None:
        raise ToolError("无法从 viewBox/width/height 读取 SVG 尺寸，无法换算物理宽度。")
    w_units, h_units = aspect
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    basename = args.basename or source.stem
    width_mm = float(args.width_mm or 180)
    dpi = int(args.dpi or 300)
    pixel_width = round(width_mm / 25.4 * dpi)
    pixel_height = round(pixel_width * h_units / w_units)
    requested = []
    for value in args.formats.split(","):
        fmt = value.strip().lower()
        if fmt == "tif":
            fmt = "tiff"
        if fmt and fmt not in requested:
            requested.append(fmt)
    for required in ("png", "svg"):
        if required not in requested:
            requested.insert(0, required)
    svg_out = out_dir / f"{basename}.svg"
    if source.resolve() != svg_out.resolve():
        shutil.copyfile(source, svg_out)
    artifacts = [artifact_record(svg_out, out_dir, "editable_vector", True)]
    exports, failures = [], []
    priorities = ["cairosvg", "inkscape", "rsvg-convert", "pymupdf", "convert"]
    if args.backend != "auto":
        priorities = [args.backend]
    for fmt in requested:
        if fmt == "svg":
            continue
        path = out_dir / f"{basename}.{fmt}"
        attempts = []
        backend = None
        details = {}
        if fmt == "tiff":
            # derive TIFF from the rendered PNG (no extra backend needed)
            png_path = out_dir / f"{basename}.png"
            try:
                if not png_path.is_file():
                    raise ToolError("需要先生成 PNG 才能导出 TIFF")
                from PIL import Image
                with Image.open(png_path) as image:
                    image.convert("RGB").save(path, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
                backend = "pillow"
                details = {"derived_from": png_path.name}
                attempts.append({"backend": "pillow", "status": "success"})
            except Exception as exc:
                attempts.append({"backend": "pillow", "status": "failed", "error": str(exc)[:400]})
        else:
            for candidate in priorities:
                if not backend_available(candidate):
                    attempts.append({"backend": candidate, "status": "unavailable"})
                    continue
                try:
                    details = export_one(candidate, fmt, svg_out, path, None, {"width": w_units, "height": h_units},
                                         width_mm, dpi, pixel_width, pixel_height)
                    backend = candidate
                    attempts.append({"backend": candidate, "status": "success"})
                    break
                except Exception as exc:
                    attempts.append({"backend": candidate, "status": "failed", "error": str(exc)[:400]})
        exports.append({"format": fmt, "backend": backend, "attempts": attempts, "details": details})
        if backend is None:
            try:
                path.unlink()
            except OSError:
                pass
            failures.append({"format": fmt, "error": "无可用后端或全部失败", "attempts": attempts})
            continue
        if fmt == "png":
            details["pixel_size_normalized"] = normalize_png_dimensions(path, pixel_width, pixel_height, dpi)
            details["png_color_mode"] = "RGB"
            set_png_dpi(path, dpi)
        elif fmt == "pdf":
            details["page_scaled_to_mm"] = _fit_pdf_page(path, width_mm, width_mm * h_units / w_units)
        elif fmt == "tiff":
            details["pixel_size_normalized"] = normalize_tiff_dimensions(path, pixel_width, pixel_height, dpi)
        expected = (pixel_width, pixel_height) if fmt in {"png", "tiff"} else None
        page_mm = (width_mm, width_mm * h_units / w_units) if fmt == "pdf" else None
        check = verify_artifact(path, fmt, expected, expected_dpi=dpi if fmt in {"png", "tiff"} else None, expected_page_mm=page_mm)
        if not check["valid"]:
            try:
                path.unlink()
            except OSError:
                pass
            failures.append({"format": fmt, "error": "输出审计失败", "verification": check})
            continue
        role = "raster_preview" if fmt == "png" else "vector_export" if fmt in {"pdf", "eps"} else "raster_export"
        artifacts.append(artifact_record(path, out_dir, role, editable=fmt == "eps"))
    fonts = None
    pdf_path = out_dir / f"{basename}.pdf"
    if pdf_path.is_file():
        try:
            import fitz
            with fitz.open(str(pdf_path)) as doc:
                fonts = sorted({f[3] for f in doc[0].get_fonts()})
        except Exception:
            fonts = None
    audit = {
        "schema_version": "1.0",
        "status": "rendered" if not failures else "partial",
        "source_svg": str(source),
        "source_sha256": file_hash(source),
        "svg_sha256": file_hash(svg_out),
        "viewBox": svg_text[:0] or None,
        "canvas_units": [w_units, h_units],
        "export_parameters": {"width_mm": width_mm, "height_mm": round(width_mm * h_units / w_units, 2), "dpi": dpi,
                              "pixel": [pixel_width, pixel_height], "requested_formats": requested},
        "artifacts": artifacts,
        "exports": exports,
        "export_failures": failures,
        "pdf_fonts": fonts,
        "note": "给定 SVG 直接渲染；Matplotlib 几何重绘不适用于任意 SVG，故不参与本命令后端。",
    }
    manifest_path = out_dir / f"{basename}.manifest.json"
    write_json(manifest_path, audit)
    print(json.dumps({"status": audit["status"], "artifacts": [a["path"] for a in artifacts],
                      "failures": failures, "pdf_fonts": fonts, "manifest": str(manifest_path)}, ensure_ascii=False))
    return 0 if not failures else 1


def export_command(args):
    spec = load_json(args.spec)
    preset = load_preset(getattr(args, "preset", None))
    if preset:
        if args.width_mm is None and "width_mm" in preset:
            args.width_mm = float(preset["width_mm"])
        if args.dpi is None and "dpi" in preset:
            args.dpi = int(preset["dpi"])
        if preset.get("formats") and args.formats == "svg,png,pdf":
            args.formats = ",".join(preset["formats"])
    effective = spec.setdefault("export", {})
    if args.width_mm is not None:
        effective["width_mm"] = float(args.width_mm)
    if args.dpi is not None:
        effective["dpi"] = int(args.dpi)
    spec, canvas_fit = resolve_canvas(spec)
    audit, layout = validate_spec(spec, args.spec)
    if canvas_fit:
        audit["canvas_fit"] = canvas_fit
    incomplete = False
    if not audit["valid"]:
        blocking = [error for error in audit["errors"] if error["code"] not in INCOMPLETE_CODES]
        if not args.allow_incomplete or blocking:
            write_json(args.audit or Path(args.out_dir) / f"{args.basename}.validation.json", audit)
            print(json.dumps({"status": "invalid", "errors": audit["errors"]}, ensure_ascii=False))
            return 1
        incomplete = True
    if layout is None:
        raise ToolError("无法计算布局。")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scene_path = out_dir / f"{args.basename}.scene.json"
    svg_path = out_dir / f"{args.basename}.svg"
    audit_path = Path(args.audit) if args.audit else out_dir / f"{args.basename}.validation.json"
    manifest_path = out_dir / f"{args.basename}.manifest.json"
    write_json(scene_path, spec)
    svg_text = render_svg(spec, layout, incomplete=incomplete)
    svg_path.write_text(svg_text, encoding="utf-8", newline="\n")
    symbol_check = verify_svg_symbols(svg_text, spec)
    if not symbol_check["valid"]:
        audit.setdefault("warnings", []).append({
            "code": "svg_symbol_missing",
            "message": f"有 {len(symbol_check['missing'])} 条有向关系缺少可渲染的箭头/抑制符号：{', '.join(symbol_check['missing'][:5])}",
        })
        audit["valid"] = not any(error["code"] not in INCOMPLETE_CODES for error in audit.get("errors", []))
    export_spec = spec.get("export", {})
    width_mm = float(args.width_mm or export_spec.get("width_mm", 180))
    dpi = int(args.dpi or export_spec.get("dpi", 300))
    pixel_width = round(width_mm / 25.4 * dpi)
    pixel_height = round(pixel_width * layout["height"] / layout["width"])
    requested = []
    for value in args.formats.split(","):
        fmt = value.strip().lower()
        if fmt == "tif":
            fmt = "tiff"
        if fmt not in {"svg", "png", "pdf", "eps", "tiff"}:
            raise ToolError(f"不支持的导出格式：{fmt}")
        if fmt and fmt not in requested:
            requested.append(fmt)
    for required in ("svg", "png"):
        if required not in requested:
            requested.insert(0, required)
    artifacts = [artifact_record(scene_path, out_dir, "editable_semantic_source", True)]
    verification = []
    exports = []
    failures = []
    for fmt in requested:
        path = out_dir / f"{args.basename}.{fmt}"
        details = {}
        if fmt == "svg":
            backend = "stdlib-svg"
        else:
            backend = None
            attempts = []
            for candidate in backend_priority(fmt, args.backend):
                if not backend_available(candidate):
                    attempts.append({"backend": candidate, "status": "unavailable"})
                    continue
                try:
                    details = export_one(candidate, fmt, svg_path, path, spec, layout, width_mm, dpi, pixel_width, pixel_height)
                    backend = candidate
                    attempts.append({"backend": candidate, "status": "success"})
                    break
                except Exception as exc:
                    attempts.append({"backend": candidate, "status": "failed", "error": str(exc)[:800]})
            exports.append({"format": fmt, "backend": backend, "attempts": attempts, "details": details})
            if details.get("glyph_gaps"):
                audit.setdefault("warnings", []).append({
                    "code": "font_glyph_gap",
                    "message": f"{fmt} 导出有字形缺失（{len(details['glyph_gaps'])} 处），已记录实际使用字体 {', '.join(details.get('resolved_font_families', [])[:3])}；请更换 font_family 或补装字体后重导。",
                })
            if backend is None:
                try:
                    path.unlink()
                except OSError:
                    pass
                failures.append({"format": fmt, "error": "无可用导出后端或全部后端失败", "attempts": attempts})
                continue
        if fmt == "png":
            details["pixel_size_normalized"] = normalize_png_dimensions(path, pixel_width, pixel_height, dpi)
            details["png_color_mode"] = "RGB"
            set_png_dpi(path, dpi)
        elif fmt == "tiff":
            details["pixel_size_normalized"] = normalize_tiff_dimensions(path, pixel_width, pixel_height, dpi)
        expected = (pixel_width, pixel_height) if fmt in {"png", "tiff"} else None
        page_mm = (width_mm, width_mm * layout["height"] / layout["width"]) if fmt == "pdf" else None
        check = verify_artifact(path, fmt, expected, expected_dpi=dpi if fmt in {"png", "tiff"} else None, expected_page_mm=page_mm)
        verification.append(check)
        if not check["valid"]:
            # A backend may write a file before failing; never leave a broken
            # artifact behind that the manifest does not list.
            try:
                path.unlink()
            except OSError:
                pass
            failures.append({"format": fmt, "error": "输出审计失败", "verification": check})
            continue
        role = "editable_vector" if fmt == "svg" else "raster_preview" if fmt == "png" else "vector_export" if fmt in {"pdf", "eps"} else "raster_export"
        artifacts.append(artifact_record(path, out_dir, role, editable=fmt in {"svg", "eps"}))
    audit["incomplete_source_draft"] = incomplete
    audit["artifact_verification"] = verification
    audit["svg_symbol_check"] = symbol_check
    audit["export_parameters"] = {
        "width_mm": width_mm,
        "height_mm": width_mm * layout["height"] / layout["width"],
        "dpi": dpi,
        "requested_formats": requested,
        "color_mode": export_spec.get("color_mode", "RGB"),
        "canvas_style": {
            key: spec.get("canvas", {}).get(key, default)
            for key, default in {
                "font_family": "Arial, DejaVu Sans, sans-serif",
                "font_size": 18,
                "title_font_size": 28,
                "relation_font_size": 14,
                "legend_font_size": 14,
                "relation_line_width": 2.2,
                "node_line_width": 2.0,
                "group_line_width": 1.4,
            }.items()
        },
    }
    write_json(audit_path, audit)
    relation_uncertainties = [
        {"relation_id": relation.get("id"), "status": relation.get("status"), "reason": relation.get("uncertainty", "未提供原因")}
        for relation in spec.get("relations", [])
        if relation.get("status") in {"uncertain", "conflicted"}
    ]
    manifest = {
        "schema_version": "1.0",
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "spec_sha256": data_hash(spec),
        "status": "partial" if incomplete or failures else "rendered",
        "artifacts": artifacts,
        "exports": exports,
        "export_failures": failures,
        "validation_file": str(audit_path.relative_to(out_dir)) if audit_path.is_relative_to(out_dir) else str(audit_path),
        "source_evidence": audit.get("evidence_audit", []),
        "uncertainties": list(spec.get("uncertainties", [])) + relation_uncertainties,
    }
    write_json(manifest_path, manifest)
    print(json.dumps({"status": manifest["status"], "artifacts": [a["path"] for a in artifacts], "failures": failures, "manifest": str(manifest_path)}, ensure_ascii=False))
    return 1 if failures else (2 if incomplete else 0)


def flatten_json(value, prefix=""):
    flattened = {}
    if isinstance(value, dict):
        for key in sorted(value):
            path = f"{prefix}.{key}" if prefix else key
            flattened.update(flatten_json(value[key], path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            flattened.update(flatten_json(item, f"{prefix}[{index}]"))
    else:
        flattened[prefix] = value
    return flattened


def diff_command(args):
    before, after = load_json(args.before), load_json(args.after)
    first, second = flatten_json(before), flatten_json(after)
    changes = []
    for path in sorted(set(first) | set(second)):
        if path not in first:
            changes.append({"path": path, "operation": "add", "before": None, "after": second[path]})
        elif path not in second:
            changes.append({"path": path, "operation": "remove", "before": first[path], "after": None})
        elif first[path] != second[path]:
            changes.append({"path": path, "operation": "update", "before": first[path], "after": second[path]})
    scientific_prefixes = ("entities", "relations", "groups")
    scientific_changes = [change for change in changes if change["path"].startswith(scientific_prefixes)]
    evidence_changes = [change for change in changes if change["path"].startswith(("evidence", "sources"))]
    report = {
        "schema_version": "1.0",
        "before_sha256": data_hash(before),
        "after_sha256": data_hash(after),
        "change_count": len(changes),
        "scientific_content_changed": bool(scientific_changes),
        "evidence_changed": bool(evidence_changes),
        "requires_scientific_review": bool(scientific_changes),
        "changes": changes,
        "note": "差异记录证明版本变化，不证明改动科学正确；科学内容改动仍须通过证据校验。",
    }
    write_json(args.out, report)
    print(json.dumps({"change_count": len(changes), "scientific_content_changed": bool(scientific_changes), "out": str(args.out)}, ensure_ascii=False))
    return 0


CONTRACT_HINTS = (
    # Format-specific keys win over the generic "figure/file" fallbacks, and all
    # fragments are compared after the same normalisation as the key itself.
    (("svg", "vector", "editablesource"), "figure_svg"),
    (("pdf",), "figure_pdf"),
    (("png", "preview", "thumbnail", "raster"), "figure_png"),
    (("tiff", "tif"), "figure_tiff"),
    (("eps",), "figure_eps"),
    (("audit", "valid", "check", "qc"), "validation_json"),
    (("evidence", "sourcemap", "sourceledger", "provenance", "traceab", "citation", "reference"), "evidence_json"),
    (("manifest", "inventory", "package"), "manifest_json"),
    (("changes", "diff", "edit", "revision", "version"), "changes_json"),
    (("status",), "status"),
    (("case", "caseid"), "case_id"),
    (("uncertain", "risk", "caveat", "limitation"), "uncertainties"),
    (("note", "remark", "comment", "observ"), "notes"),
    (("scene", "spec", "semantic"), "scene_json"),
    (("figure", "schematic", "diagram", "image", "graphic", "drawing", "illustration", "pathway"), "figure_svg"),
    (("file", "files", "output", "deliverable"), "figure_files"),
)


def normalize_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def build_evidence_map(spec, audit, case_id, out_dir, basename):
    """Write a standalone evidence/source map so it can be a contract artifact."""
    payload = {
        "schema_version": "1.0",
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "case_id": case_id,
        "figure_title": spec.get("title", ""),
        "sources": [],
        "evidence": audit.get("evidence_audit", []),
        "entities": [
            {
                "id": entity.get("id"),
                "label": entity.get("label"),
                "kind": entity.get("kind", "default"),
                "evidence_ids": entity.get("evidence_ids", []),
            }
            for entity in spec.get("entities", [])
        ],
        "relations": [
            {
                "id": relation.get("id"),
                "source": relation.get("source"),
                "target": relation.get("target"),
                "type": relation.get("type"),
                "label": relation_label(relation),
                "status": relation.get("status", "supported"),
                "evidence_ids": relation.get("evidence_ids", []),
                "uncertainty": relation.get("uncertainty", ""),
            }
            for relation in spec.get("relations", [])
        ],
        "groups": [
            {
                "id": group.get("id"),
                "label": group.get("label"),
                "member_ids": group.get("member_ids", []),
                "parent_id": group.get("parent_id"),
                "evidence_ids": group.get("evidence_ids", []),
            }
            for group in spec.get("groups", [])
        ],
        "quote_verification": {
            entry.get("evidence_id"): entry.get("quote_check") for entry in audit.get("evidence_audit", [])
        },
        "note": "引文核对只证明该段文字存在于该版本来源；实体抽取、关系方向与科学解释仍须人工或领域复核。",
    }
    for source in spec.get("sources", []):
        record = dict(source)
        entry = next((item for item in audit.get("evidence_audit", []) if item.get("source_id") == source.get("id")), None)
        if entry and entry.get("sha256"):
            record["observed_sha256"] = entry["sha256"]
        payload["sources"].append(record)
    path = Path(out_dir) / f"{basename}.evidence.json"
    write_json(path, payload)
    return path


def scan_task_requirements(text):
    """Detect explicitly stated output requirements in a task description.

    Only literal statements are detected (e.g. '600 dpi', '180 mm', 'PDF');
    nothing is inferred, and detected values are compared, never enforced.
    """
    requirements = {"formats": [], "dpi": [], "width_mm": [], "color_mode": [], "min_font_pt": []}
    if not text:
        return requirements
    for match in re.finditer(r"(\d{2,4})\s*(?:dpi|DPI|ppi)", text):
        requirements["dpi"].append(int(match.group(1)))
    for match in re.finditer(r"(\d{2,3}(?:\.\d)?)\s*(?:mm|毫米)", text):
        requirements["width_mm"].append(float(match.group(1)))
    for token in re.findall(r"\b(PDF|SVG|PNG|TIFF|TIF|EPS|JPEG|JPG)\b", text, re.IGNORECASE):
        value = token.upper().replace("JPG", "JPEG").replace("TIF", "TIFF")
        if value not in requirements["formats"]:
            requirements["formats"].append(value)
    for token in re.findall(r"\b(CMYK|RGB|sRGB)\b", text, re.IGNORECASE):
        if token.upper() not in requirements["color_mode"]:
            requirements["color_mode"].append(token.upper())
    for match in re.finditer(r"(?:≥|>=|不小于|至少)\s*(\d(?:\.\d)?)\s*(?:pt|磅)", text):
        requirements["min_font_pt"].append(float(match.group(1)))
    return requirements


def contract_parameter_checks(requirements, export_parameters, artifact_formats):
    checks = []
    if requirements["dpi"]:
        actual = export_parameters.get("dpi")
        checks.append({
            "id": "dpi",
            "required": requirements["dpi"],
            "actual": actual,
            "status": "pass" if actual in requirements["dpi"] else "mismatch",
        })
    if requirements["width_mm"]:
        actual = round(float(export_parameters.get("width_mm", 0)), 2)
        checks.append({
            "id": "width_mm",
            "required": requirements["width_mm"],
            "actual": actual,
            "status": "pass" if any(abs(actual - value) <= 0.6 for value in requirements["width_mm"]) else "mismatch",
        })
    if requirements["formats"]:
        missing = [fmt for fmt in requirements["formats"] if fmt.lower() not in artifact_formats]
        checks.append({
            "id": "formats",
            "required": requirements["formats"],
            "actual": sorted(artifact_formats),
            "status": "pass" if not missing else "missing",
            "missing": missing,
        })
    if requirements["color_mode"]:
        actual = str(export_parameters.get("color_mode", "RGB")).upper()
        checks.append({
            "id": "color_mode",
            "required": requirements["color_mode"],
            "actual": actual,
            "status": "pass" if actual in requirements["color_mode"] else "needs_external_prepress",
        })
    return checks


def contract_capabilities(manifest, audit_name, out_dir, basename, case_id, status, uncertainties, changes_path, notes):
    artifacts = manifest.get("artifacts", [])
    by_role = {}
    for artifact in artifacts:
        by_role.setdefault(artifact.get("role", ""), []).append(artifact)
    by_format = {}
    for artifact in artifacts:
        by_format.setdefault(artifact.get("format", ""), []).append(artifact)

    def first(format_name):
        items = by_format.get(format_name) or []
        return items[0]["path"] if items else None

    figure_svg = first("svg") or next((artifact["path"] for artifact in artifacts if artifact.get("editable")), None)
    capabilities = {
        "case_id": case_id,
        "status": status,
        "figure_svg": figure_svg,
        "figure_pdf": first("pdf"),
        "figure_png": first("png"),
        "figure_tiff": first("tiff"),
        "figure_eps": first("eps"),
        "figure_files": [path for path in (figure_svg, first("pdf"), first("png")) if path],
        "scene_json": next((artifact["path"] for artifact in artifacts if artifact.get("role") == "editable_semantic_source"), None),
        "validation_json": Path(audit_name).name if audit_name else None,
        "manifest_json": f"{basename}.manifest.json",
        "evidence_json": f"{basename}.evidence.json",
        "changes_json": Path(changes_path).name if changes_path else None,
        "uncertainties": uncertainties,
        "notes": notes,
    }
    return capabilities


def fill_contract(contract, capabilities):
    """Fill every property of a JSON-Schema style contract with real values.

    Returns (values, mapping, missing_required). Unknown values are ``None`` and
    reported, never invented.
    """
    list_contract = isinstance(contract, list) and contract and all(isinstance(item, str) for item in contract)
    if list_contract:
        properties = {}
        for name in contract:
            schema = {"type": "string"}
            if name in {"uncertainties", "notes", "exceptions", "warnings", "risks"}:
                schema = {"type": "array"}
            if name == "status":
                schema = {"type": "string", "enum": ["success", "partial", "complete", "completed"]}
            properties[name] = schema
        contract = {"properties": properties, "required": list(contract)}
    properties = contract.get("properties") if isinstance(contract, dict) else None
    required = contract.get("required", []) if isinstance(contract, dict) else []
    if not isinstance(properties, dict):
        if not isinstance(contract, dict):
            return {}, {}, [], "unstructured"
        # A plain key/value contract: fill the keys we can back with real
        # artifacts and keep every other value verbatim.
        values, mapping, missing = {}, {}, []
        for key, original in contract.items():
            normalized = normalize_key(key)
            target = None
            for fragments, capability in CONTRACT_HINTS:
                if any(normalize_key(fragment) in normalized for fragment in fragments) and capabilities.get(capability):
                    target = capability
                    break
            if target:
                values[key] = capabilities[target]
                mapping[key] = {"filled_from": target, "value": values[key]}
            else:
                values[key] = copy.deepcopy(original)
                mapping[key] = {"filled_from": "contract_verbatim", "value": values[key]}
        return values, mapping, [], "object_contract"
    values, mapping, missing = {}, {}, []
    for key, schema in properties.items():
        normalized = normalize_key(key)
        target = None
        for fragments, capability in CONTRACT_HINTS:
            if any(normalize_key(fragment) in normalized for fragment in fragments):
                candidate = capabilities.get(capability)
                if candidate:
                    target = capability
                    break
        schema_type = schema.get("type") if isinstance(schema, dict) else None
        value = capabilities.get(target) if target else None
        if value is None:
            # Sensible empty value of the declared type, never fabricated content.
            if schema_type == "array":
                value = []
            elif schema_type == "string" and key in required:
                missing.append(key)
            elif schema_type in {"number", "integer"} and key in required:
                missing.append(key)
        if schema_type == "array" and isinstance(value, str):
            value = [value]
        enum = schema.get("enum") if isinstance(schema, dict) else None
        if enum and value not in enum:
            # Map our internal state onto the contract's vocabulary instead of
            # emitting a value the schema forbids.
            state_map = {
                "complete": "success",
                "complete_with_uncertainties": "success",
                "partial": "partial",
                "rendered": "success",
            }
            mapped = state_map.get(str(value)) if value is not None else None
            if mapped in enum:
                value = mapped
            elif value is None or "status" in normalized:
                value = next((item for item in enum if item in {"success", "complete", "partial"}), enum[0])
        values[key] = value
        mapping[key] = {"filled_from": target, "value": value}
    for key in required:
        if key not in values:
            missing.append(key)
    return values, mapping, missing, ("field_list" if list_contract else "json_schema")


def brief_command(args):
    """Inventory the work order and materials; locate literal terms in real PDFs."""
    root = Path(args.input or "/input")
    report = {"schema_version": "1.0", "input": str(root), "materials": [], "locate": {}, "notes": []}
    case_path = root / "case.json"
    if case_path.is_file():
        case = load_json(case_path)
        report["case"] = {"case_id": case.get("case_id"), "task": case.get("task", "")}
        contract = case.get("output_contract")
        if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
            report["contract"] = {
                "kind": "json_schema",
                "properties": list(contract["properties"].keys()),
                "required": contract.get("required", []),
                "types": {k: (v.get("type") if isinstance(v, dict) else None) for k, v in contract["properties"].items()},
            }
        elif isinstance(contract, dict):
            report["contract"] = {"kind": "object", "fields": list(contract.keys())}
        elif isinstance(contract, list):
            report["contract"] = {"kind": "list", "fields": list(contract)}
        else:
            report["contract"] = {"kind": "unknown"}
    else:
        report["case"] = None
        report["notes"].append("未找到 case.json：路径可能不同，以实际挂载为准。")
    task_path = root / "task.md"
    if task_path.is_file():
        text = task_path.read_text(encoding="utf-8", errors="replace")
        report["task_md"] = {"chars": len(text), "requirements": scan_task_requirements(text)}
        report["task_md_excerpt"] = text[:1200]
    else:
        report["task_md"] = None
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in {"case.json", "task.md"}:
            continue
        entry = {"path": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": file_hash(path)}
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            entry["kind"] = "pdf"
            text, method = read_source_text(path)
            entry["text_extraction"] = method
            try:
                import fitz
                with fitz.open(str(path)) as doc:
                    entry["pages"] = len(doc)
            except Exception:
                entry["pages"] = None
            entry["text_chars"] = len(text) if text else 0
        elif suffix in {".csv", ".tsv"}:
            entry["kind"] = "table"
            try:
                import csv as _csv
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    reader = _csv.reader(handle, delimiter="\t" if suffix == ".tsv" else ",")
                    rows = list(reader)
                entry["header"] = rows[0] if rows else []
                entry["rows"] = max(0, len(rows) - 1)
            except Exception as exc:
                entry["error"] = str(exc)[:200]
        elif suffix == ".svg":
            entry["kind"] = "editable_svg"
            try:
                tree = __import__("xml.etree.ElementTree", fromlist=["ElementTree"]).parse(str(path))
                root_el = tree.getroot()
                ids, texts, marks = [], 0, []
                for node in root_el.iter():
                    if node.get("id"):
                        ids.append(node.get("id"))
                    tag = node.tag.split("}")[-1]
                    if tag == "text":
                        texts += 1
                    for key in ("marker-start", "marker-end"):
                        if node.get(key):
                            marks.append(node.get(key))
                entry["viewBox"] = root_el.get("viewBox")
                entry["ids"] = len(ids)
                entry["duplicate_ids"] = sorted({i for i in ids if ids.count(i) > 1})
                entry["texts"] = texts
                entry["marker_refs"] = len(marks)
            except Exception as exc:
                entry["error"] = str(exc)[:200]
        elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
            entry["kind"] = "raster"
            try:
                from PIL import Image
                with Image.open(path) as image:
                    entry["size"] = list(image.size)
                    entry["dpi"] = [round(float(v), 2) for v in image.info.get("dpi", [])]
            except Exception:
                pass
        elif suffix in {".txt", ".md", ".json", ".xml", ".html"}:
            entry["kind"] = "text"
            entry["text_chars"] = len(path.read_text(encoding="utf-8", errors="replace"))
            if suffix == ".json":
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    entry["json_keys"] = list(data.keys())[:30] if isinstance(data, dict) else f"list[{len(data)}]"
                except Exception:
                    pass
        else:
            entry["kind"] = "other"
        report["materials"].append(entry)
    if isinstance(case, dict):
        extras = {k: v for k, v in case.items() if k not in {"case_id", "task", "output_contract"}}
        if extras:
            report["case_extra"] = extras
    workorders = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.name.lower()
        if "workorder" not in name and "work_order" not in name and "工单" not in path.name:
            continue
        item = {"path": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": file_hash(path)}
        suffix = path.suffix.lower()
        if suffix == ".json":
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                item["keys"] = list(data.keys())[:40] if isinstance(data, dict) else f"list[{len(data)}]"
                item["preview"] = json.dumps(data, ensure_ascii=False)[:1200]
            except Exception as exc:
                item["error"] = str(exc)[:200]
        else:
            item["preview"] = path.read_text(encoding="utf-8", errors="replace")[:1200]
        workorders.append(item)
    report["workorders"] = workorders
    terms = list(args.find or [])
    if terms:
        for path in sorted(root.rglob("*.pdf")):
            hits = locate_pdf_terms(path, terms)
            report["locate"][str(path.relative_to(root))] = hits
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, report)
    print(json.dumps({
        "case_id": (report.get("case") or {}).get("case_id"),
        "contract_fields": (report.get("contract") or {}).get("properties") or (report.get("contract") or {}).get("fields"),
        "materials": [(m["path"], m["kind"]) for m in report["materials"]],
        "locate_terms": {term: sum(v["total"] for v in terms_map.values()) for term, terms_map in _transpose(report["locate"]).items()} if terms else {},
        "workorders": [item["path"] for item in report.get("workorders", [])],
        "case_extra_keys": list((report.get("case_extra") or {}).keys()),
        "out": str(out),
    }, ensure_ascii=False))
    return 0


def _transpose(locate):
    terms = {}
    for hits in locate.values():
        for term, info in hits.get("terms", {}).items():
            terms.setdefault(term, {})[hits.get("file", "")] = info
    return terms


def locate_pdf_terms(path, terms):
    """Literal term search in a real PDF: page number, word boxes, line context."""
    result = {"file": Path(path).name, "terms": {}}
    try:
        import fitz
    except Exception:
        result["error"] = "pymupdf_unavailable"
        return result
    patterns = {}
    for term in terms:
        literal = re.escape(re.sub(r"\s+", " ", term.strip()))
        left = r"(?<![A-Za-z0-9])" if term[:1].isascii() and term[:1].isalnum() else ""
        right = r"(?![A-Za-z0-9])" if term[-1:].isascii() and term[-1:].isalnum() else ""
        patterns[term] = re.compile(left + literal + right, re.IGNORECASE)
        result["terms"][term] = {"total": 0, "hits": []}
    try:
        with fitz.open(str(path)) as doc:
            result["pages"] = len(doc)
            for page in doc:
                words = page.get_text("words")
                lines = {}
                for word in words:
                    lines.setdefault((word[5], word[6]), []).append(word)
                for _, group in sorted(lines.items()):
                    group = sorted(group, key=lambda w: w[0])
                    line = " ".join(w[4] for w in group)
                    spans, cursor = [], 0
                    for word in group:
                        spans.append((cursor, cursor + len(word[4]), word))
                        cursor += len(word[4]) + 1
                    for term, pattern in patterns.items():
                        for hit in pattern.finditer(line):
                            entry = result["terms"][term]
                            entry["total"] += 1
                            if len(entry["hits"]) >= 12:
                                continue
                            box = fitz.Rect()
                            for left, right, word in spans:
                                if left < hit.end() and right > hit.start():
                                    box |= fitz.Rect(word[:4])
                            entry["hits"].append({
                                "page": page.number + 1,
                                "box_pt": [round(v, 1) for v in (box.x0, box.y0, box.x1, box.y1)],
                                "context": re.sub(r"\s+", " ", line[max(0, hit.start() - 70):hit.end() + 110]),
                            })
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return result


def inspect_artifact(path):
    """Structural inspection of a real delivered artifact (not just existence)."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        return {"valid": False, "reason": "missing_or_empty"}
    suffix = path.suffix.lower()
    try:
        if suffix == ".svg":
            tree = __import__("xml.etree.ElementTree", fromlist=["ElementTree"]).parse(str(path))
            root = tree.getroot()
            tags = {}
            texts = 0
            shapes = 0
            for node in root.iter():
                tag = node.tag.split("}")[-1]
                tags[tag] = tags.get(tag, 0) + 1
                if tag == "text":
                    texts += 1
                if tag in {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path"}:
                    shapes += 1
            return {"valid": texts > 0 and shapes > 0, "texts": texts, "shapes": shapes,
                    "viewBox": root.get("viewBox"), "tag": root.tag.split("}")[-1]}
        if suffix == ".pdf":
            try:
                import fitz
                with fitz.open(str(path)) as doc:
                    pages = len(doc)
                    first = doc[0]
                    mm = [round(first.rect.width / 72 * 25.4, 1), round(first.rect.height / 72 * 25.4, 1)]
                    fonts = sorted({f[3] for f in first.get_fonts()})
                    chars = len(first.get_text().strip())
                return {"valid": bool(pages) and path.read_bytes()[:5] == b"%PDF-", "pages": pages,
                        "page_mm": mm, "fonts": fonts[:6], "first_page_chars": chars}
            except ImportError:
                return {"valid": path.read_bytes()[:5] == b"%PDF-", "pages": None}
        if suffix in {".png", ".tif", ".tiff", ".jpg", ".jpeg"}:
            from PIL import Image
            with Image.open(path) as image:
                image.load()
                dpi = image.info.get("dpi")
                return {"valid": True, "format": image.format, "size": list(image.size),
                        "dpi": [round(float(v), 1) for v in dpi] if dpi else None, "mode": image.mode}
        if suffix == ".eps":
            head = path.read_bytes()[:40]
            return {"valid": head.startswith(b"%!PS-Adobe"), "header": head[:24].decode("ascii", "replace")}
        if suffix == ".json":
            data = load_json(path)
            return {"valid": True, "keys": list(data.keys())[:15] if isinstance(data, dict) else f"list[{len(data)}]"}
        return {"valid": True}
    except Exception as exc:
        return {"valid": False, "reason": f"{type(exc).__name__}: {exc}"[:200]}


def finalize_command(args):
    case = load_json(args.case)
    if "case_id" not in case or "output_contract" not in case:
        raise ToolError("case.json 必须包含根级 case_id 与 output_contract。")
    out_dir = Path(args.out_dir)
    manifest_path = Path(args.manifest) if args.manifest else out_dir / f"{args.basename}.manifest.json"
    manifest = load_json(manifest_path)
    audit_path = Path(args.audit) if args.audit else out_dir / f"{args.basename}.validation.json"
    audit = load_json(audit_path)
    blocking_errors = [error for error in audit.get("errors", []) if error.get("code") not in INCOMPLETE_CODES]
    if blocking_errors or (audit.get("errors") and args.status != "partial"):
        raise ToolError("仍有校验错误；仅来源缺口类错误可用 --status partial 如实封装。")
    if manifest.get("export_failures") and args.status != "partial":
        raise ToolError("仍有导出失败；请修复，或使用 --status partial 封装已取得的部分成果。")
    changes = load_json(args.changes) if args.changes else {"change_count": 0, "changes": []}
    uncertainties = list(manifest.get("uncertainties", []))
    status = args.status
    if status == "complete" and uncertainties:
        status = "complete_with_uncertainties"
    if audit.get("incomplete_source_draft") or manifest.get("export_failures"):
        status = "partial"
    scene = load_json(Path(out_dir) / f"{args.basename}.scene.json")
    evidence_path = build_evidence_map(scene, audit, case["case_id"], out_dir, args.basename)
    notes = []
    for warning in audit.get("warnings", [])[:12]:
        notes.append(f"校验警告[{warning.get('code')}]：{warning.get('message')}")
    for failure in manifest.get("export_failures", [])[:6]:
        notes.append(f"导出失败[{failure.get('format')}]：{failure.get('error')}")
    if args.task:
        requirements = scan_task_requirements(Path(args.task).read_text(encoding="utf-8", errors="replace"))
    else:
        requirements = scan_task_requirements("")
    artifact_formats = {artifact.get("format", "") for artifact in manifest.get("artifacts", [])}
    parameter_checks = contract_parameter_checks(requirements, audit.get("export_parameters", {}), artifact_formats)
    capabilities = contract_capabilities(
        manifest, str(audit_path), out_dir, args.basename, case["case_id"], status, uncertainties, args.changes, notes)
    capabilities["evidence_json"] = evidence_path.name
    values, mapping, missing, contract_kind = fill_contract(case["output_contract"], capabilities)
    result = dict(values)
    result.setdefault("case_id", case["case_id"])
    result.setdefault("status", status)
    contract = case["output_contract"]
    allows_extra = not (isinstance(contract, dict) and contract.get("additionalProperties") is False)
    if allows_extra:
        result["output_contract"] = copy.deepcopy(contract)
        result["artifacts"] = manifest.get("artifacts", [])
        result["spec_sha256"] = manifest.get("spec_sha256")
        result["sources"] = manifest.get("source_evidence", [])
        result["uncertainties"] = uncertainties
        result["changes"] = changes
        result["contract_check"] = f"{args.basename}.contract_check.json"
        result["status_detail"] = status
        result["validation"] = {
            "valid": audit.get("valid"),
            "warnings": audit.get("warnings", []),
            "artifact_verification": audit.get("artifact_verification", []),
        }
    contract_report = {
        "schema_version": "1.0",
        "contract_kind": contract_kind,
        "case_id": case["case_id"],
        "required_properties": contract.get("required", []) if isinstance(contract, dict) else [],
        "property_mapping": mapping,
        "unfilled_required": missing,
        "artifacts": manifest.get("artifacts", []),
        "export_parameters": audit.get("export_parameters", {}),
        "task_requirements_detected": requirements,
        "parameter_checks": parameter_checks,
        "additional_properties_allowed": allows_extra,
        "verdict": "conformant" if not missing else "partial",
        "note": "逐值保留 case_id 与契约字段；未知值写 null 并在 unfilled_required 中列出，不编造路径或内容。",
    }

    inspections = {}
    for artifact in manifest.get("artifacts", []):
        artifact_path = out_dir / artifact["path"]
        inspections[artifact["path"]] = inspect_artifact(artifact_path)
    contract_report["artifact_inspection"] = inspections
    failed_artifacts = [name for name, info in inspections.items() if not info.get("valid")]
    if failed_artifacts:
        contract_report["verdict"] = "partial"
    evidence_checks = audit.get("evidence_audit", [])
    quote_summary = {
        "total": len(evidence_checks),
        "verified": sum(1 for item in evidence_checks if item.get("quote_check") == "verified"),
        "mismatch": sum(1 for item in evidence_checks if item.get("quote_check") == "mismatch"),
        "not_checked": sum(1 for item in evidence_checks if item.get("quote_check") == "not_checked"),
    }
    warnings = audit.get("warnings", [])
    compliance_checks = [
        {"id": "contract_fields", "method": "按 output_contract 逐字段填入实际产物路径",
         "observed": f"必填未填 {len(missing)} 项", "status": "pass" if not missing else "review"},
        {"id": "artifact_structure", "method": "实际解析产物结构（SVG 文本+图元、PDF 页数/字体、位图解码）",
         "observed": f"{len(inspections) - len(failed_artifacts)}/{len(inspections)} 通过", "status": "pass" if not failed_artifacts else "review"},
        {"id": "parameter_match", "method": "任务文字识别出的参数与导出参数逐项比对",
         "observed": parameter_checks, "status": "pass" if all(c["status"] == "pass" for c in parameter_checks) else "review"},
        {"id": "evidence_quotes", "method": "引文规范化后与来源连续子串核对",
         "observed": quote_summary, "status": "pass" if quote_summary["mismatch"] == 0 else "review"},
        {"id": "relation_symbols", "method": "SVG 中有向关系是否都带显式箭头/抑制符", "observed": audit.get("svg_symbol_check", {}),
         "status": "pass" if audit.get("svg_symbol_check", {}).get("valid", True) else "review"},
        {"id": "layout_warnings", "method": "校验器告警（如连线交叉、留白、印刷字号）", "observed": [w.get("code") for w in warnings],
         "status": "pass" if not warnings else "informational"},
        {"id": "render_review", "method": "查看真实 PNG/PDF 预览并对照原材料",
         "observed": "需人工或 Agent 目视确认（脚本不替代）", "status": "manual"},
    ]
    exceptions = []
    if missing:
        exceptions.append({"id": "unfilled_contract_fields", "detail": f"未填充的必填字段：{', '.join(missing)}"})
    if failed_artifacts:
        exceptions.append({"id": "artifact_invalid", "detail": f"结构检查未通过：{', '.join(failed_artifacts)}"})
    for failure in manifest.get("export_failures", []):
        exceptions.append({"id": f"export_failed_{failure.get('format')}", "detail": str(failure.get("error"))[:200]})
    for warning in warnings[:8]:
        exceptions.append({"id": warning.get("code"), "detail": str(warning.get("message"))[:200]})
    for item in uncertainties[:8]:
        exceptions.append({"id": "uncertainty", "detail": str(item)[:200]})
    contract_report["compliance_checks"] = compliance_checks
    contract_report["exceptions"] = exceptions
    write_json(out_dir / f"{args.basename}.contract_check.json", contract_report)
    if contract_report["verdict"] != "conformant":
        result.setdefault("uncertainties", []).append(
            "契约必填字段未能由实际产物填充：" + ", ".join(missing))
    if str(result.get("case_id")) != str(case["case_id"]):
        raise ToolError("契约保留检查失败：case_id 被改写。")
    if "output_contract" in result and result["output_contract"] != contract:
        raise ToolError("契约保留检查失败：output_contract 被改写。")
    if allows_extra:
        result["content_map"] = {
            field: {"value": mapping.get(field, {}).get("value"), "filled_from": mapping.get(field, {}).get("filled_from")}
            for field in (contract.get("properties", {}) if isinstance(contract, dict) else {})
        }
        result["compliance_checks"] = compliance_checks
        result["exceptions"] = exceptions
    result_path = out_dir / "result.json"
    temp_path = out_dir / f".result.json.tmp-{os.getpid()}"
    write_json(temp_path, result)
    json.loads(temp_path.read_text(encoding="utf-8"))
    os.replace(temp_path, result_path)
    print(json.dumps({
        "status": status,
        "result": str(result_path),
        "output_contract_preserved": True,
        "contract_verdict": contract_report["verdict"],
        "unfilled_required": missing,
        "artifact_failures": failed_artifacts,
        "parameter_mismatches": [check for check in parameter_checks if check["status"] != "pass"],
    }, ensure_ascii=False))
    return 0


def preflight_command(args):
    families, mapping = _matplotlib_fonts()
    font_stack, font_details, _ = resolve_font_stack({})
    report = {
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "python": sys.version.split()[0],
        "backends": {
            name: backend_available(name)
            for name in ("cairosvg", "inkscape", "rsvg-convert", "pymupdf", "matplotlib", "convert")
        },
        "utilities": {name: shutil.which(name) for name in ("pdftotext", "pdftoppm", "pdfinfo", "pdffonts", "fc-match")},
        "pdf_text_extractors": {
            "pdftotext": shutil.which("pdftotext") is not None,
            "pymupdf": backend_available("pymupdf"),
            "pypdf": importlib.util.find_spec("pypdf") is not None,
        },
        "fonts": {
            "installed_families": len(families) if families else 0,
            "default_stack": font_stack,
            "cjk_capable": font_details["cjk_capable"] if mapping else [],
            "unresolved_configured": font_details["unresolved"] if mapping else [],
        },
        "capabilities": {
            "editable_svg": True,
            "vector_export": backend_available("cairosvg") or backend_available("inkscape") or backend_available("rsvg-convert") or backend_available("pymupdf") or backend_available("matplotlib"),
            "raster_export": backend_available("cairosvg") or backend_available("inkscape") or backend_available("rsvg-convert") or backend_available("pymupdf") or backend_available("matplotlib"),
            "cjk_labels": bool(font_details["cjk_capable"]) if mapping else False,
        },
    }
    if args.resources:
        path = Path(args.resources)
        report["resources_file"] = {"path": str(path), "exists": path.is_file(), "sha256": file_hash(path) if path.is_file() else None}
    if args.out:
        write_json(args.out, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="校验科学关系、证据和布局")
    validate.add_argument("--spec", required=True)
    validate.add_argument("--audit", required=True)
    validate.set_defaults(function=validate_command)
    tree = subparsers.add_parser("tree", help="把结构/层级树 JSON 布局为 scene.json（嵌套包含组，供 export 使用）")
    tree.add_argument("--spec", required=True)
    tree.add_argument("--out", required=True)
    tree.set_defaults(function=tree_command)
    svg_export = subparsers.add_parser("svg-export", help="把给定 SVG（含编辑后的 SVG）真实渲染为 PNG/PDF/EPS/TIFF")
    svg_export.add_argument("--svg", required=True)
    svg_export.add_argument("--out-dir", required=True)
    svg_export.add_argument("--basename")
    svg_export.add_argument("--width-mm", type=float)
    svg_export.add_argument("--dpi", type=int)
    svg_export.add_argument("--formats", default="svg,png,pdf")
    svg_export.add_argument("--backend", default="auto", choices=["auto", "cairosvg", "inkscape", "rsvg-convert", "pymupdf", "convert"])
    svg_export.set_defaults(function=svg_export_command)
    export = subparsers.add_parser("export", help="生成可编辑 SVG、语义源文件及真实导出件")
    export.add_argument("--spec", required=True)
    export.add_argument("--out-dir", required=True)
    export.add_argument("--basename", default="figure")
    export.add_argument("--formats", default="svg,png,pdf")
    export.add_argument("--dpi", type=int)
    export.add_argument("--width-mm", type=float)
    export.add_argument("--backend", default="auto", choices=["auto", "cairosvg", "inkscape", "rsvg-convert", "pymupdf", "matplotlib", "convert"])
    export.add_argument("--preset")
    export.add_argument("--allow-incomplete", action="store_true")
    export.add_argument("--audit")
    export.set_defaults(function=export_command)
    diff = subparsers.add_parser("diff", help="比较编辑前后的语义规范并保存改动")
    diff.add_argument("--before", required=True)
    diff.add_argument("--after", required=True)
    diff.add_argument("--out", required=True)
    diff.set_defaults(function=diff_command)
    finalize = subparsers.add_parser("finalize", help="保留案例契约并生成 result.json")
    finalize.add_argument("--case", required=True)
    finalize.add_argument("--out-dir", required=True)
    finalize.add_argument("--basename", default="figure")
    finalize.add_argument("--manifest")
    finalize.add_argument("--audit")
    finalize.add_argument("--changes")
    finalize.add_argument("--task")
    finalize.add_argument("--status", default="complete", choices=["complete", "complete_with_uncertainties", "partial"])
    finalize.set_defaults(function=finalize_command)
    brief = subparsers.add_parser("brief", help="清点工作单与材料，在真实 PDF 中定位术语/图号")
    brief.add_argument("--input", help="输入目录，默认 /input")
    brief.add_argument("--find", action="append", default=[], help="要在 PDF 中定位的字面术语，可重复")
    brief.add_argument("--out", required=True)
    brief.set_defaults(function=brief_command)
    preflight = subparsers.add_parser("preflight", help="检查可用导出后端、PDF 工具和字体")
    preflight.add_argument("--resources")
    preflight.add_argument("--out")
    preflight.set_defaults(function=preflight_command)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except (ToolError, OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
