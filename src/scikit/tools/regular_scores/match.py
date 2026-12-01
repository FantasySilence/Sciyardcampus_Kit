# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 临时表格与班级名单的匹配：只按学号写回完成状态          #
# ================================================================== #
# 为什么只认学号：
#   OCR 对中文姓名的准确率不够（实测“彧→或”“潋→激”“瀚→潮”），
#   按姓名匹配会张冠李戴，按姓名去重还会把同一个人拆成两条。
#   所以成绩表只解析学号，姓名一律用名单里的，匹配也只认学号；
#   学号对不上的人不做模糊猜测，全部列进“名单里没有的 N 行”。
#
# 只写 done 与 cells，不写分数；only_done=True 时只写入“完成”的格子，
# 未完成保持名单原样（适合分多次抓取时避免把没见到的人清空）。

from __future__ import annotations

from scikit.errors import AppError
from scikit.pipeline.roster import normalize_name, normalize_sid


def roster_names(classes: list[dict]) -> dict[str, str]:
    """学号 -> 名单里的姓名，用于给临时表格补上姓名。"""

    names: dict[str, str] = {}
    for item in classes:
        for student in item.get("students", []):
            sid = normalize_sid(student.get("sid"))
            if sid and sid not in names:
                names[sid] = str(student.get("name", "") or "")
    return names


def sync(
    classes: list[dict],
    rows: list[dict],
    *,
    only_done: bool = False,
    class_ids: list[str] | None = None,
) -> dict:
    """
    把临时表格同步进班级名单，返回 {"classes", "report"}。

    只按学号匹配；每个学生按“第N次作业 -> 是否完成”写回 cells。
    classes 会被就地修改（调用方负责保存）。
    """

    targets = [
        item for item in classes if not class_ids or item.get("id") in set(class_ids)
    ]
    if not targets:
        targets = list(classes)

    index: dict[str, dict[str, list[dict]]] = {}
    for class_item in targets:
        by_sid: dict[str, list[dict]] = {}
        for student in class_item.get("students", []):
            sid = normalize_sid(student.get("sid"))
            if sid:
                by_sid.setdefault(sid, []).append(student)
        index[class_item["id"]] = by_sid

    report = {
        "rows": len(rows),
        "matched": 0,
        "applied": 0,
        "cells": 0,
        "unmatched": [],
        "conflicts": [],
        "byClass": {
            item["id"]: {"name": item.get("name", ""), "matched": 0, "applied": 0}
            for item in targets
        },
    }

    for row in rows:
        sid = normalize_sid(row.get("sid"))
        if not sid:
            report["unmatched"].append(
                {"sid": "", "name": str(row.get("name", "") or ""), "screen": row.get("screen", 0), "status": "没有识别到学号"}
            )
            continue

        hits = [
            (class_item, student)
            for class_item in targets
            for student in index[class_item["id"]].get(sid, [])
        ]

        if not hits:
            report["unmatched"].append(
                {
                    "sid": sid,
                    "name": str(row.get("name", "") or ""),
                    "screen": row.get("screen", 0),
                    "status": "",
                }
            )
            continue

        if len(hits) > 1:
            # 同一个学号出现在多个班里：不猜，交给老师手动勾
            report["conflicts"].append(
                {
                    "sid": sid,
                    "name": str(row.get("name", "") or ""),
                    "reason": f"这个学号在 {len(hits)} 个班里都有，未自动登记",
                    "screen": row.get("screen", 0),
                }
            )
            continue

        class_item, student = hits[0]
        report["matched"] += 1
        report["byClass"][class_item["id"]]["matched"] += 1

        changed = False
        cells = dict(student.get("cells") or {})
        for label, done in (row.get("cells") or {}).items():
            value = bool(done)
            # only_done=True 时只把“完成”写进去，未完成保持原样
            if only_done and not value:
                continue
            if cells.get(label) != value:
                cells[label] = value
                changed = True
        student["cells"] = cells
        student["done"] = any(cells.values())
        student["source"] = "ocr"
        report["cells"] += len(row.get("cells") or {})
        if changed:
            report["applied"] += 1
            report["byClass"][class_item["id"]]["applied"] += 1

    report["unmatched"] = report["unmatched"][:50]
    report["conflicts"] = report["conflicts"][:50]
    return {"classes": classes, "report": report}


def set_cell(
    classes: list[dict],
    class_id: str,
    sid: str,
    name: str,
    label: str,
    done: bool,
) -> dict:
    """手动勾选/取消某个学生某次作业的完成状态（老师兜底用）。"""

    student = _find_student(classes, class_id, sid, name)
    cells = dict(student.get("cells") or {})
    cells[str(label)] = bool(done)
    student["cells"] = cells
    student["done"] = any(cells.values())
    student["source"] = "manual"
    return student


def set_done(classes: list[dict], class_id: str, sid: str, name: str, done: bool) -> dict:
    """把某个学生整体标记为完成/未完成（全部作业列一起改）。"""

    student = _find_student(classes, class_id, sid, name)
    cells = dict(student.get("cells") or {})
    for label in list(cells):
        cells[label] = bool(done)
    student["cells"] = cells
    student["done"] = bool(done)
    student["source"] = "manual"
    return student


def _find_student(classes: list[dict], class_id: str, sid: str, name: str) -> dict:
    """按班级 + 学号找学生（学号缺失时才退回姓名，主要给手工操作兜底）。"""

    target_sid = normalize_sid(sid)
    target_name = normalize_name(name)
    for class_item in classes:
        if class_item.get("id") != class_id:
            continue
        for student in class_item.get("students", []):
            if target_sid and normalize_sid(student.get("sid")) == target_sid:
                return student
            if not target_sid and target_name and normalize_name(student.get("name")) == target_name:
                return student
    raise AppError("STUDENT_NOT_FOUND", "班级里没有这个学生", f"{sid} {name}")