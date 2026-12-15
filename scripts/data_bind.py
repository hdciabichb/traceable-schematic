#!/usr/bin/env python3
"""Bind entities in a schematic to one condition of a real measurement table.

Supports threshold bands (strict upper bounds) or explicit categories, a
missing-value code, per-entity colour assignment in scene.json, legend entries
with real counts, and an optional svg-ops edit plan for a given SVG.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET


class BindError(Exception):
    pass


def load_rows(path):
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle, delimiter="\t" if suffix == ".tsv" else ","))
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("records") or data.get("rows") or []
        if not isinstance(data, list):
            raise BindError("JSON 表须为记录数组或 {records:[...]}")
        return [dict(item) for item in data]
    raise BindError(f"不支持的表格式：{suffix}")


def number(text):
    try:
        return Decimal(str(text).strip().replace(",", ""))
    except InvalidOperation as exc:
        raise BindError(f"无法解析数值：{text!r}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--scene-in")
    parser.add_argument("--scene-out")
    parser.add_argument("--svg", help="给定 SVG；用于生成编辑计划或直接应用着色/文字更新")
    parser.add_argument("--svg-plan", help="输出 svg_ops.py edit 可用的计划 JSON")
    parser.add_argument("--out-svg", help="直接把颜色与类别码写回给定 SVG（另存，不覆盖原稿）")
    parser.add_argument("--log", help="--out-svg 时的编辑日志路径，默认 <out-svg>.edit-log.json")
    parser.add_argument("--out", required=True, help="数据绑定报告 JSON")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except BindError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


def run(args):
    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    table_path = (plan_path.parent / plan["table"]).resolve()
    if not table_path.is_file():
        raise BindError(f"数据表不存在：{table_path}")
    rows = load_rows(table_path)
    where = plan.get("where") or {}
    selected = [row for row in rows if all(str(row.get(k, "")).strip() == str(v).strip() for k, v in where.items())]
    key_column = plan.get("key")
    if not key_column or key_column not in (rows[0] if rows else {}):
        raise BindError(f"key 列不存在：{key_column}")
    keys = [str(row.get(key_column, "")).strip() for row in selected]
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        raise BindError("同一条件下 key 不唯一：" + ", ".join(duplicates))
    by_key = {str(row.get(key_column, "")).strip(): row for row in selected}

    missing_spec = plan.get("missing") or {}
    missing_tokens = {str(t).strip() for t in missing_spec.get("tokens", [])}
    mode = "bands" if plan.get("bands") else "categories"
    bands = plan.get("bands") or []
    categories = plan.get("categories") or []
    code_info = {}
    if mode == "bands":
        if not bands:
            raise BindError("需要 bands 或 categories")
        for band in bands:
            if "code" not in band or "color" not in band:
                raise BindError("每个 band 需要 code 与 color")
            code_info[band["code"]] = {
                "code": band["code"],
                "label": band.get("label", band["code"]),
                "color": band["color"],
                "below": band.get("below"),
                "range": plan.get("unit", ""),
            }
        for index, band in enumerate(bands):
            if "below" in band and index == len(bands) - 1:
                raise BindError("最后一档不能设 below（应为兜底）")
        if "below" not in bands[-1]:
            pass
        elif len(bands) == 1:
            raise BindError("只有一档时必须是不设 below 的兜底档")
    else:
        if not categories:
            raise BindError("需要 bands 或 categories")
        allowed = {}
        for item in categories:
            if "value" not in item or "code" not in item or "color" not in item:
                raise BindError("每个 category 需要 value、code、color")
            allowed[str(item["value"])] = item
            code_info[item["code"]] = {
                "code": item["code"],
                "label": item.get("label", item["code"]),
                "color": item["color"],
                "value": str(item["value"]),
            }
    if missing_spec:
        code_info[missing_spec.get("code", "?")] = {
            "code": missing_spec.get("code", "?"),
            "label": missing_spec.get("label", "未报告"),
            "color": missing_spec.get("color", "#adb2bc"),
            "missing": True,
        }

    value_column = plan.get("value")
    unit_column = plan.get("unit_column")
    unit = plan.get("unit", "")
    assignments = []
    if mode == "bands" and not value_column:
        raise BindError("bands 模式需要 value 列")
    unclassified = []
    for key, row in by_key.items():
        if mode == "categories":
            raw_category = str(row.get(plan.get("category_column") or value_column or "", "")).strip()
            if raw_category in allowed:
                item = allowed[raw_category]
                assignments.append({"key": key, "raw": raw_category, "code": item["code"],
                                    "color": item["color"], "label": item.get("label", item["code"])})
            elif missing_spec and raw_category in missing_tokens:
                assignments.append({"key": key, "raw": raw_category, "code": missing_spec.get("code", "?"),
                                    "color": missing_spec.get("color", "#adb2bc"), "label": missing_spec.get("label", "未报告"),
                                    "missing": True})
            else:
                unclassified.append({"key": key, "raw": raw_category, "reason": "未知类别"})
            continue
        raw = row.get(value_column, "")
        text = str(raw).strip()
        if missing_spec and text in missing_tokens:
            assignments.append({"key": key, "raw": text, "code": missing_spec.get("code", "?"),
                                "color": missing_spec.get("color", "#adb2bc"),
                                "label": missing_spec.get("label", "未报告"), "missing": True})
            continue
        value = number(text)
        chosen = None
        for band in bands:
            if "below" in band and value < number(band["below"]):
                chosen = band
                break
        if chosen is None and bands and "below" not in bands[-1]:
            chosen = bands[-1]
        if chosen is None:
            unclassified.append({"key": key, "raw": text, "reason": "没有符合的档位"})
            continue
        row_unit = str(row.get(unit_column, "")).strip() if unit_column else unit
        if unit and row_unit and row_unit != unit:
            unclassified.append({"key": key, "raw": text, "reason": f"单位 {row_unit!r} 与计划单位 {unit!r} 不一致"})
            continue
        assignments.append({
            "key": key, "raw": text, "value": str(value),
            "unit": row_unit or unit, "code": chosen["code"], "color": chosen["color"],
            "label": chosen.get("label", chosen["code"]),
        })
    if unclassified:
        raise BindError("存在无法归类或单位不一致的记录（需先核实原文）：" + json.dumps(unclassified, ensure_ascii=False)[:400])

    targets = plan.get("targets")
    by_key_assignment = {item["key"]: item for item in assignments}
    if targets:
        unknown = [key for key in targets if key not in by_key_assignment]
        if unknown:
            raise BindError("targets 中的 key 在当前条件下没有记录：" + ", ".join(unknown))
        counted_keys = list(targets)
    else:
        counted_keys = sorted(by_key_assignment)
    counts = {code: 0 for code in code_info}
    for key in counted_keys:
        counts[by_key_assignment[key]["code"]] += 1
    summary = []
    for code, info in code_info.items():
        entry = {"code": code, "label": info["label"], "color": info["color"], "count": counts[code]}
        if mode == "bands":
            entry["below"] = info.get("below")
        else:
            entry["value"] = info.get("value")
        if info.get("missing"):
            entry["missing"] = True
        summary.append(entry)

    report = {
        "schema_version": "1.0",
        "table": str(table_path),
        "table_sha256": hashlib.sha256(table_path.read_bytes()).hexdigest(),
        "plan_sha256": hashlib.sha256(plan_path.read_bytes()).hexdigest(),
        "where": where,
        "mode": mode,
        "unit": unit,
        "basis": plan.get("basis", ""),
        "filtered_records": len(selected),
        "counted_entities": len(counted_keys),
        "counts_by_code": counts,
        "bands_or_categories": summary,
        "assignments": [
            {**by_key_assignment[key], "targets": (targets or {}).get(key)} for key in counted_keys
        ],
        "notes": [
            "计数按当前条件下的唯一实体（key）统计，同一实体在局部放大中不重复计数。",
            "空档保留并显示为 0；未报告值与真实零分开。",
            "颜色只是编码之一，图中须同时显示类别代码或文字标签。",
        ],
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.scene_in:
        scene_path = Path(args.scene_in)
        scene = json.loads(scene_path.read_text(encoding="utf-8"))
        entity_ids = {entity.get("id"): entity for entity in scene.get("entities", [])}
        legend = scene.setdefault("legend", {})
        legend.setdefault("show", True)
        entries = legend.setdefault("entries", [])
        existing = {(item.get("color"), item.get("label")) for item in entries if isinstance(item, dict)}
        for key, target in (targets or {}).items():
            ids = target if isinstance(target, list) else [target]
            assignment = by_key_assignment[key]
            for identifier in ids:
                if identifier in entity_ids:
                    entity_ids[identifier]["color"] = assignment["color"]
                    entity_ids[identifier]["data_code"] = assignment["code"]
                elif isinstance(identifier, str):
                    raise BindError(f"scene 中不存在实体：{identifier}")
        for item in summary:
            label = f"{item['label']}（{item['code']}）: {item['count']} 个实体"
            if (item["color"], label) not in existing:
                entry = {"label": label, "color": item["color"], "style": "swatch"}
                entries.append(entry)
                existing.add((item["color"], label))
        uncertainties = scene.setdefault("uncertainties", [])
        note = f"数值/类别映射依据：{plan.get('basis') or '工作单未写明，请补充页段或表行列'}；表 SHA-256 {report['table_sha256'][:12]}…"
        if note not in uncertainties:
            uncertainties.append(note)
        scene_path_out = Path(args.scene_out or args.scene_in)
        if scene_path_out.resolve() == scene_path.resolve() and not args.scene_out:
            raise BindError("请用 --scene-out 输出新场景，保留原场景")
        scene_path_out.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["scene_out"] = str(scene_path_out)

    if args.svg and (args.svg_plan or args.out_svg):
        tree = ET.parse(args.svg)
        nodes = {node.get("id"): node for node in tree.getroot().iter() if node.get("id")}
        edits = []
        for key, target in (targets or {}).items():
            assignment = by_key_assignment[key]
            items = target if isinstance(target, list) else [target]
            for item in items:
                if isinstance(item, dict) and item.get("swatch"):
                    node = nodes.get(item["swatch"])
                    if node is None:
                        raise BindError(f"SVG 中不存在色块 id：{item['swatch']}")
                    old = node.get("fill") or ""
                    edits.append({"id": item["swatch"], "field": "fill", "old": old,
                                  "new": assignment["color"],
                                  "source": plan.get("basis", ""), "reason": f"按数据表条件 {where} 归类为 {assignment['code']}"})
                if isinstance(item, dict) and item.get("text"):
                    node = nodes.get(item["text"])
                    if node is None:
                        raise BindError(f"SVG 中不存在文字 id：{item['text']}")
                    old = "".join(node.itertext()).strip()
                    edits.append({"id": item["text"], "field": "text", "old": old,
                                  "new": assignment["code"],
                                  "source": plan.get("basis", ""), "reason": "类别代码随数据表更新"})
        plan_payload = {"protected": plan.get("protected", []), "edits": edits}
        if args.svg_plan:
            Path(args.svg_plan).write_text(json.dumps(plan_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            report["svg_plan"] = args.svg_plan
            report["svg_plan_edits"] = len(edits)
        if args.out_svg:
            import importlib.util
            spec = importlib.util.spec_from_file_location("svg_ops_for_bind", Path(__file__).with_name("svg_ops.py"))
            svg_ops = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(svg_ops)
            log_path = args.log or (args.out_svg + ".edit-log.json")
            try:
                applied = svg_ops.apply_edits(args.svg, plan_payload, args.out_svg, log_path)
            except svg_ops.SvgIssue as exc:
                raise BindError(f"SVG 写回失败：{exc}") from exc
            report["svg_out"] = args.out_svg
            report["svg_edit_log"] = log_path
            report["svg_edit_count"] = applied["change_count"]

    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"counts_by_code": counts, "counted_entities": len(counted_keys),
                      "unclassified": 0, "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
