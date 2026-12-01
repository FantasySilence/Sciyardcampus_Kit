# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩登记的仓储：班级名单 + 抓取批次（两个 JSON 文档）#
# ================================================================== #
# 为什么不用检查会话（SessionStore）：
#   - 检查会话按“题号”组织，这里是按“班级 + 学生”组织，结构完全不同；
#   - 名单是要长期复用的，抓取批次是一次性的，两者分开存更好清理。
# 存储位置由 Context.doc_save 决定：<数据根>/.scikit/settings/regular_scores_*.json

from __future__ import annotations

import uuid
from datetime import datetime

from scikit import const
from scikit.pipeline.roster import normalize_name, normalize_sid

CLASSES_DOC = "classes"
BATCH_DOC = "batch"
DOC_VERSION = 1


# ================================================================== #
# @Description: 班级名单                                               #
# ================================================================== #
def load_classes(ctx) -> list[dict]:
    """读取班级名单；结构不对时退回空列表，不让页面打不开。"""

    data = ctx.doc_load("regular_scores", CLASSES_DOC, {"version": DOC_VERSION, "classes": []})
    raw = data.get("classes")
    if not isinstance(raw, list):
        return []
    classes: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        classes.append(_normalize_class(item))
    return classes


def save_classes(ctx, classes: list[dict]) -> list[dict]:
    """写入班级名单（原子替换由 Store 负责）。"""

    payload = {
        "version": DOC_VERSION,
        "updatedAt": _now(),
        "classes": [_normalize_class(item) for item in classes],
    }
    ctx.doc_save("regular_scores", CLASSES_DOC, payload)
    return classes


def new_class(name: str, source: str = "", sheet: str = "") -> dict:
    """新建一个班级条目（id 由这里生成）。"""

    return {
        "id": uuid.uuid4().hex[:12],
        "name": str(name or "未命名班级").strip() or "未命名班级",
        "source": str(source or ""),
        "sheet": str(sheet or ""),
        "createdAt": _now(),
        "students": [],
    }


def _normalize_class(item: dict) -> dict:
    """补齐班级字段：旧文档缺 id / students 时也能正常工作。"""

    class_id = str(item.get("id") or uuid.uuid4().hex[:12])
    students = [_normalize_student(student) for student in item.get("students", []) or []]
    return {
        "id": class_id,
        "name": str(item.get("name") or "未命名班级"),
        "source": str(item.get("source") or ""),
        "sheet": str(item.get("sheet") or ""),
        "createdAt": str(item.get("createdAt") or _now()),
        "updatedAt": str(item.get("updatedAt") or ""),
        "students": students,
    }


def _normalize_student(item: dict) -> dict:
    """补齐学生字段：cells 是“第N次作业 -> 是否完成”，done 是任一完成。"""

    cells = {}
    raw_cells = item.get("cells")
    if isinstance(raw_cells, dict):
        for label, value in raw_cells.items():
            text = str(label or "").strip()
            if text:
                cells[text] = bool(value)
    done = bool(item.get("done", False)) or any(cells.values())
    return {
        "sid": normalize_sid(item.get("sid")),
        "name": normalize_name(item.get("name")),
        "done": done,
        "cells": cells,
        "status": str(item.get("status") or "")[: const.SCORE_STATUS_MAX_LENGTH],
        "source": str(item.get("source") or ""),
        "updatedAt": str(item.get("updatedAt") or ""),
    }


# ================================================================== #
# @Description: 抓取批次                                               #
# ================================================================== #
def load_batch(ctx) -> dict:
    """读取最近一次抓取的临时表格；没有就返回空表格。"""

    data = ctx.doc_load("regular_scores", BATCH_DOC, {})
    if not data or not isinstance(data.get("rows"), list):
        return empty_batch()
    columns = [str(item) for item in (data.get("columns") or []) if str(item)]
    rows = [_normalize_row(row) for row in data["rows"]]
    if not columns:
        columns = _columns_from_rows(rows)
    else:
        # 旧版本的保存逻辑可能把同一列写了两遍，读出来时统一去重
        columns = sort_columns(columns)
    return {
        "id": str(data.get("id") or ""),
        "createdAt": str(data.get("createdAt") or ""),
        "updatedAt": str(data.get("updatedAt") or ""),
        "shotDir": str(data.get("shotDir") or ""),
        "columns": columns,
        "hasTotal": bool(data.get("hasTotal", True)),
        "screens": list(data.get("screens") or []),
        "rows": rows,
        "warnings": [str(item) for item in (data.get("warnings") or [])],
    }


def save_batch(ctx, batch: dict) -> dict:
    """写入临时表格。"""

    rows = [_normalize_row(row) for row in batch.get("rows", [])]
    columns = [str(item) for item in (batch.get("columns") or []) if str(item)]
    if not columns:
        columns = _columns_from_rows(rows)
    payload = {
        "id": str(batch.get("id") or ""),
        "createdAt": str(batch.get("createdAt") or _now()),
        "updatedAt": _now(),
        "shotDir": str(batch.get("shotDir") or ""),
        "columns": columns,
        "hasTotal": bool(batch.get("hasTotal", True)),
        "screens": list(batch.get("screens") or []),
        "rows": rows,
        "warnings": [str(item) for item in (batch.get("warnings") or [])],
    }
    ctx.doc_save("regular_scores", BATCH_DOC, payload)
    return payload


def empty_batch() -> dict:
    """空批次：前端在没抓过的时候显示空表格。"""

    return {
        "id": "",
        "createdAt": "",
        "updatedAt": "",
        "shotDir": "",
        "columns": [],
        "hasTotal": False,
        "screens": [],
        "rows": [],
        "warnings": [],
    }


def _columns_from_rows(rows: list[dict]) -> list[str]:
    """从行里的 cells 推列名（按“第N次作业”的数字排序）。"""

    labels: list[str] = []
    for row in rows:
        for label in (row.get("cells") or {}):
            if label not in labels:
                labels.append(label)
    return sort_columns(labels)


def sort_columns(labels: list[str]) -> list[str]:
    """
    按“第N次作业”里的序号排序，并去重（保留第一次出现的顺序）。

    去重很重要：列名来自“已有列 + 从行里推出的列”的合并，
    不去重的话每保存一次修改，表格里就会多出一整组重复的作业列。
    """

    from scikit.pipeline.scoreboard import label_number

    unique: list[str] = []
    for label in labels:
        text = str(label or "").strip()
        if text and text not in unique:
            unique.append(text)
    return sorted(unique, key=lambda label: (label_number(label), label))


def _normalize_row(row: dict) -> dict:
    """补齐一行 OCR 结果：cells 是“第N次作业 -> 是否完成”。"""

    if not isinstance(row, dict):
        row = {}
    cells = {}
    raw_cells = row.get("cells")
    if isinstance(raw_cells, dict):
        for label, value in raw_cells.items():
            text = str(label or "").strip()
            if text:
                cells[text] = bool(value)
    return {
        "id": str(row.get("id") or uuid.uuid4().hex[:8]),
        "sid": normalize_sid(row.get("sid")),
        "name": normalize_name(row.get("name")),
        "cells": cells,
        "done": any(cells.values()),
        "status": str(row.get("status") or "")[: const.SCORE_STATUS_MAX_LENGTH],
        "review": bool(row.get("review", False)),
        "screen": int(row.get("screen") or 0),
        "raw": str(row.get("raw") or "")[:120],
    }


# ================================================================== #
# @Description: 给前端的公开结构与统计                                #
# ================================================================== #
def class_stats(students: list[dict]) -> dict:
    """一个班级的完成情况：人数 / 已完成 / 未完成 / 完成率。"""

    total = len(students)
    done = sum(1 for student in students if student.get("done"))
    return {
        "total": total,
        "done": done,
        "undone": total - done,
        "rate": round(done / total, 4) if total else 0.0,
    }


def assignment_columns(classes: list[dict]) -> list[str]:
    """名单里出现过的全部作业列（排序后的并集）。"""

    labels: list[str] = []
    for item in classes:
        for student in item.get("students", []):
            for label in (student.get("cells") or {}):
                if label not in labels:
                    labels.append(label)
    return sort_columns(labels)


def assignment_stats(classes: list[dict], label: str) -> dict:
    """某次作业的完成人数 / 完成率（分母是班级总人数）。"""

    students = [student for item in classes for student in item.get("students", [])]
    done = sum(1 for student in students if (student.get("cells") or {}).get(label))
    total = len(students)
    return {"done": done, "total": total, "rate": round(done / total, 4) if total else 0.0}


def public_class(item: dict) -> dict:
    """班级 + 统计，前端表格直接用。"""

    students = list(item.get("students", []))
    return {
        "id": item.get("id", ""),
        "name": item.get("name", ""),
        "source": item.get("source", ""),
        "sheet": item.get("sheet", ""),
        "createdAt": item.get("createdAt", ""),
        "updatedAt": item.get("updatedAt", ""),
        "students": students,
        "stats": class_stats(students),
    }


def public_classes(classes: list[dict]) -> list[dict]:
    """转成前端结构，并附上总统计。"""

    return [public_class(item) for item in classes]


def totals(classes: list[dict]) -> dict:
    """所有班级合计。"""

    total = sum(len(item.get("students", [])) for item in classes)
    done = sum(
        1 for item in classes for student in item.get("students", []) if student.get("done")
    )
    return {
        "classes": len(classes),
        "total": total,
        "done": done,
        "undone": total - done,
        "rate": round(done / total, 4) if total else 0.0,
        "columns": assignment_columns(classes),
    }


def sid_lengths(classes: list[dict]) -> set[int]:
    """名单里出现过的学号长度：抓取时用来挑对“学号”那一列。"""

    lengths: set[int] = set()
    for item in classes:
        for student in item.get("students", []):
            sid = normalize_sid(student.get("sid"))
            if sid:
                lengths.add(len(sid))
    return lengths


def numeric_sids(classes: list[dict]) -> bool:
    """名单里的学号是不是全是数字（数苑就是），抓取时据此排除带字母的假学号。"""

    seen = False
    for item in classes:
        for student in item.get("students", []):
            sid = normalize_sid(student.get("sid"))
            if not sid:
                continue
            seen = True
            if not sid.isdigit():
                return False
    return seen


def _now() -> str:
    """本地时间 ISO 字符串（与检查会话一致，微秒级）。"""

    return datetime.now().isoformat(timespec="microseconds")