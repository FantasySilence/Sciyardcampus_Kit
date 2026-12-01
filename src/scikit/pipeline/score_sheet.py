# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩导出：每位同学每次作业的完成矩阵（Excel）        #
# ================================================================== #
# 版式（老师确认过的）：
#   - 每个班级一张表：序号 / 学号 / 姓名 / 第一次作业 / … / 总评（留白不填）；
#     每次作业完成写“✓”，未完成留空；
#   - 不再输出按班聚合的“汇总”表：老师要看的是每位同学自己的完成情况。
# 只登记完成与否：分数一律不写。

from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from scikit import const
from scikit.errors import AppError
from scikit.jobs import Reporter
from scikit.pipeline.artifact_paths import ArtifactPaths

SUMMARY_SHEET = "汇总"
HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
HEADER_FONT = Font(bold=True)
DONE_MARK = "✓"
TOTAL_COLUMN = "总评"
BASE_COLUMNS = ("序号", "学号", "姓名")
COLUMN_WIDTHS = {"序号": 8, "学号": 20, "姓名": 14, "总评": 14}
DEFAULT_ASSIGNMENT_WIDTH = 12


def default_filename() -> str:
    """默认文件名：平时成绩登记_YYYYMMDD.xlsx。"""

    return f"平时成绩登记_{datetime.now().strftime('%Y%m%d')}{const.XLSX_SUFFIX}"


def columns_of(classes: list[dict]) -> list[str]:
    """所有班级里出现过的作业列（按第N次作业的数字排序）。"""

    labels: list[str] = []
    for item in classes:
        for student in item.get("students", []):
            for label in (student.get("cells") or {}):
                if label and label not in labels:
                    labels.append(label)
    return _sort_labels(labels)


def build(
    paths: ArtifactPaths,
    classes: list[dict],
    filename: str,
    reporter: Reporter,
    *,
    overwrite: bool = True,
    include_total: bool = True,
) -> dict:
    """
    生成 Excel，返回统计。

    classes: [{"name", "students": [{"sid", "name", "cells": {...}}]}]
    include_total：表里是否保留空的“总评”列（老师的报表要有这一列）
    """

    if not classes:
        raise AppError("NOTHING_TO_EXPORT", "还没有班级名单，无法导出")
    total = sum(len(item.get("students", [])) for item in classes)
    if total == 0:
        raise AppError("NOTHING_TO_EXPORT", "名单里没有学生，无法导出")

    labels = columns_of(classes)
    if not labels:
        raise AppError(
            "NOTHING_TO_EXPORT",
            "名单里还没有任何作业记录",
            "请先抓取成绩表并同步，再导出",
        )

    target = paths.score_path(filename)
    if target.exists() and not overwrite:
        raise AppError("FILE_EXISTS", "同名 Excel 已存在", target.name)

    reporter.progress(0, len(classes), "准备导出 Excel", "score")
    workbook = Workbook()
    # 每个班一张逐人矩阵表；删掉第一张默认空表
    default_sheet = workbook.active
    used_names: set[str] = set()
    for position, class_item in enumerate(classes, start=1):
        reporter.check()
        title = _sheet_title(class_item.get("name", ""), used_names)
        used_names.add(title)
        sheet = workbook.create_sheet(title)
        _write_class(sheet, class_item.get("students", []), labels, include_total)
        reporter.progress(position, len(classes), f"写入 {class_item.get('name', '')}", "score")
    workbook.remove(default_sheet)

    try:
        workbook.save(str(target))
    except OSError as error:
        raise AppError("WRITE_FAILED", "无法写入 Excel", str(error)) from error
    finally:
        workbook.close()

    done = sum(
        1
        for class_item in classes
        for student in class_item.get("students", [])
        if student.get("done")
    )
    reporter.progress(len(classes), len(classes), "Excel 已生成", "score")
    reporter.log(
        f"已保存 {target.name}（{len(classes)} 个班级，{total} 人，{len(labels)} 次作业）",
        "success",
    )
    return {
        "path": paths.rel(target),
        "name": target.name,
        "classes": len(classes),
        "total": total,
        "columns": labels,
        "sheets": [item.get("name", "") for item in classes],
        "done": done,
        "undone": total - done,
    }


def _write_class(
    sheet,
    students: list[dict],
    labels: list[str],
    include_total: bool,
) -> None:
    """一个班级一张矩阵表：行=学生，列=每次作业。"""

    header = list(BASE_COLUMNS) + list(labels)
    if include_total:
        header.append(TOTAL_COLUMN)
    _header(sheet, header)
    for column, name in enumerate(header, start=1):
        width = COLUMN_WIDTHS.get(name, DEFAULT_ASSIGNMENT_WIDTH)
        sheet.column_dimensions[get_column_letter(column)].width = width

    for position, student in enumerate(students, start=2):
        sheet.cell(position, 1, position - 1).alignment = Alignment(horizontal="center")
        sheet.cell(position, 2, str(student.get("sid", "") or "")).number_format = "@"
        sheet.cell(position, 3, str(student.get("name", "") or ""))
        cells = student.get("cells") or {}
        for offset, label in enumerate(labels, start=len(BASE_COLUMNS) + 1):
            if cells.get(label):
                cell = sheet.cell(position, offset, DONE_MARK)
                cell.alignment = Alignment(horizontal="center")
        # 总评列留白：老师自己在 Excel 里填

    sheet.freeze_panes = "D2"
    if students:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(students) + 1}"


def _header(sheet, columns: list[str]) -> None:
    """写表头：加粗 + 浅蓝底。"""

    for column, name in enumerate(columns, start=1):
        cell = sheet.cell(1, column, name)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")


def _sheet_title(name: str, used: set[str]) -> str:
    """工作表名：去掉 Excel 不允许的字符，最长 31 字，重名自动加序号。"""

    cleaned = str(name or "班级")
    for char in "/\\?*[]:":
        cleaned = cleaned.replace(char, "-")
    cleaned = cleaned.strip() or "班级"
    base = cleaned[:31]
    title = base
    index = 2
    while title in used:
        suffix = f"-{index}"
        title = f"{base[: 31 - len(suffix)]}{suffix}"
        index += 1
    return title


def _sort_labels(labels: list[str]) -> list[str]:
    """按“第N次作业”里的序号排序（中文数字也要认）。"""

    from scikit.pipeline.scoreboard import label_number

    return sorted(labels, key=lambda label: (label_number(label), label))