# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩导出：明细 / 答题卡 / 汇总（Excel）            #
# ================================================================== #
# 版式（老师核对用）：
#   明细：序号 / 学号 / 姓名 / 单选 / 画图 / 分析 / 计算 / 总分 / 求和 / 最低置信 / 状态 / 文件名
#   答题卡（批次里有答题卡才出）：序号 / 学号 / 1~20 题答案
#   汇总：份数与状态、平均/最高/最低、及格率、分数段、各题型均分
# 空白格留空而不是写 0：老师要能区分“没写”和“0 分”。

from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from scikit import const
from scikit.errors import AppError
from scikit.jobs import Reporter
from scikit.pipeline.artifact_paths import ArtifactPaths

HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
BAD_FILL = PatternFill("solid", fgColor="FCE4E4")
# 选择题答错的格子：淡橙底，与“识别不确定”的淡红区分开
WRONG_FILL = PatternFill("solid", fgColor="FDE9D9")
HEADER_FONT = Font(bold=True)
DETAIL_SHEET = "明细"
ANSWER_SHEET = "答题卡"
SUMMARY_SHEET = "汇总"
PASS_SCORE = 60
BANDS = ((90, 100), (80, 89), (70, 79), (60, 69), (0, 59))
STATUS_LABELS = {
    const.SCAN_STATUS_PENDING: "待识别",
    const.SCAN_STATUS_RECOGNIZED: "已识别",
    const.SCAN_STATUS_CONFIRMED: "已确认",
    const.SCAN_STATUS_FAILED: "识别失败",
}
SCORE_LABELS = (
    ("choice", "单选"),
    ("drawing", "画图"),
    ("analysis", "分析"),
    ("calc", "计算"),
    ("total", "总分"),
)
SUMMARY_LABELS = (
    ("pages", "份数"),
    ("confirmed", "已确认"),
    ("recognized", "已识别"),
    ("pending", "待识别"),
    ("failed", "识别失败"),
    ("sumOk", "求和一致"),
    ("issues", "仍有问题"),
    ("average", "平均总分"),
    ("high", "最高分"),
    ("low", "最低分"),
    ("passRate", "及格率"),
    ("choiceGraded", "已判选择题份数"),
    ("choiceAverage", "单选(答案)均分"),
    ("choiceMax", "单选(答案)满分"),
    ("choiceWrong", "错题总数"),
    ("choiceUnsure", "待人工判的题数"),
    ("choiceConflict", "手写分冲突份数"),
)


def default_filename() -> str:
    """默认文件名：测试成绩_YYYYMMDD.xlsx。"""

    return f"测试成绩_{datetime.now().strftime('%Y%m%d')}{const.XLSX_SUFFIX}"


def build(
    paths: ArtifactPaths,
    batch: dict,
    filename: str,
    reporter: Reporter,
    *,
    overwrite: bool = True,
) -> dict:
    """生成 Excel 并返回统计。"""

    pages = list(batch.get("pages") or [])
    if not pages:
        raise AppError("NOTHING_TO_EXPORT", "还没有扫描件，无法导出")

    target = paths.scan_path(filename)
    if target.exists() and not overwrite:
        raise AppError("FILE_EXISTS", "同名 Excel 已存在", target.name)

    reporter.progress(0, 3, "准备导出 Excel", "scan")
    workbook = Workbook()
    detail = workbook.active
    detail.title = DETAIL_SHEET
    _write_detail(detail, pages)

    reporter.progress(1, 3, "写入明细", "scan")
    with_answers = [page for page in pages if page.get("answers") and page["answers"].get("items")]
    if with_answers:
        key = (batch.get("key") or {}).get("answers", "") if isinstance(batch.get("key"), dict) else ""
        _write_answers(workbook.create_sheet(ANSWER_SHEET), with_answers, key)

    reporter.progress(2, 3, "写入汇总", "scan")
    _write_summary(workbook.create_sheet(SUMMARY_SHEET), pages)

    reporter.check()
    try:
        workbook.save(str(target))
    except OSError as error:
        raise AppError("WRITE_FAILED", "无法写入 Excel", str(error)) from error
    finally:
        workbook.close()

    reporter.progress(3, 3, "Excel 已生成", "scan")
    reporter.log(f"已保存 {target.name}（{len(pages)} 份卷）", "success")
    return {
        "path": paths.rel(target),
        "name": target.name,
        "pages": len(pages),
        "answers": bool(with_answers),
        "totals": totals(pages),
    }


def _write_detail(sheet, pages: list[dict]) -> None:
    """
    明细表：一份卷一行。

    单选列写“最终采用的分”（有答案键时=答案分），旁边的 单选(手写) 只做对比，
    再给一列 错题数，方便老师核对。
    """

    header = ["序号", "学号", "姓名"]
    header += [label for _, label in SCORE_LABELS]
    header += ["单选(手写)", "错题数", "求和一致", "最低置信", "状态", "文件名"]
    _header(sheet, header)
    widths = [6, 18, 12, 8, 8, 8, 8, 8, 10, 8, 10, 10, 10, 46]
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width

    for row, page in enumerate(pages, start=2):
        sheet.cell(row, 1, page.get("seq") or row - 1).alignment = Alignment(horizontal="center")
        sid_cell = sheet.cell(row, 2, str(page.get("sid") or ""))
        sid_cell.number_format = "@"
        sheet.cell(row, 3, str(page.get("name") or ""))
        for offset, (key, _) in enumerate(SCORE_LABELS, start=4):
            item = (page.get("scores") or {}).get(key) or {}
            value = _final_value(page, key)
            if value is None:
                continue  # 空白保持空单元格，不写 0
            cell = sheet.cell(row, offset, int(value))
            cell.alignment = Alignment(horizontal="center")
            if item.get("issues"):
                cell.fill = BAD_FILL
        _write_choice_extra(sheet, row, page)
        check = page.get("check") or {}
        # 列序：1 序号 2 学号 3 姓名 4~8 五科 9 单选(手写) 10 错题数 11 求和一致
        base = 10
        if check.get("issues"):
            mark = sheet.cell(row, base + 1, "否")
            mark.fill = BAD_FILL
        else:
            sheet.cell(row, base + 1, "是" if check.get("sumOk") else "").alignment = Alignment(
                horizontal="center"
            )
        sheet.cell(row, base + 2, round(float(page.get("minConf") or 0.0), 3)).alignment = Alignment(
            horizontal="center"
        )
        sheet.cell(row, base + 3, STATUS_LABELS.get(page.get("status", ""), page.get("status", "")))
        sheet.cell(row, base + 4, str(page.get("file") or ""))

    sheet.freeze_panes = "D2"
    if pages:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(pages) + 1}"


def _write_choice_extra(sheet, row: int, page: dict) -> None:
    """写 单选(手写) 与 错题数 两列（第 9、10 列）。"""

    scores = page.get("scores") or {}
    handwritten = scores.get("choice") or {}
    grade = page.get("grade")
    if handwritten and not handwritten.get("blank"):
        cell = sheet.cell(row, 9, int(handwritten.get("value") or 0))
        cell.alignment = Alignment(horizontal="center")
    if isinstance(grade, dict) and grade.get("keyLength"):
        wrong = len(grade.get("wrong") or []) + len(grade.get("blank") or [])
        cell = sheet.cell(row, 10, wrong)
        cell.alignment = Alignment(horizontal="center")
        if grade.get("unsure"):
            cell.fill = BAD_FILL


def _write_answers(sheet, pages: list[dict], key: str = "") -> None:
    """
    答题卡表：序号 / 学号 / 1~20 题。

    有标准答案时先写一行「标准答案」，学生的错题标红，方便老师直接核对。
    """

    header = ["序号", "学号"] + [str(index) for index in range(1, const.SCAN_ANSWER_COUNT + 1)]
    _header(sheet, header)
    sheet.column_dimensions["A"].width = 8
    sheet.column_dimensions["B"].width = 18
    for column in range(3, len(header) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 4

    start = 2
    if key:
        sheet.cell(2, 1, "标准答案").font = HEADER_FONT
        for index, letter in enumerate(key, start=1):
            if index > const.SCAN_ANSWER_COUNT:
                break
            cell = sheet.cell(2, 2 + index, letter)
            cell.alignment = Alignment(horizontal="center")
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
        start = 3

    for row, page in enumerate(pages, start=start):
        sheet.cell(row, 1, page.get("seq") or row - 1)
        sheet.cell(row, 2, str(page.get("sid") or "")).number_format = "@"
        items = (page.get("answers") or {}).get("items") or []
        grade = page.get("grade") if isinstance(page.get("grade"), dict) else {}
        wrong = set(grade.get("wrong") or []) | set(grade.get("blank") or [])
        unsure = set(grade.get("unsure") or [])
        for index, item in enumerate(items, start=1):
            if index > const.SCAN_ANSWER_COUNT:
                break
            cell = sheet.cell(row, 2 + index, str(item.get("letter") or ""))
            cell.alignment = Alignment(horizontal="center")
            if item.get("issues") or index in unsure:
                cell.fill = BAD_FILL
            elif index in wrong:
                cell.fill = WRONG_FILL
    sheet.freeze_panes = "C2"


def _write_summary(sheet, pages: list[dict]) -> None:
    """汇总表：状态、总分统计、及格率、分数段、各题型均分。"""

    data = totals(pages)
    _header(sheet, ["指标", "数值"])
    sheet.column_dimensions["A"].width = 20
    sheet.column_dimensions["B"].width = 12
    for row, (key, label) in enumerate(SUMMARY_LABELS, start=2):
        sheet.cell(row, 1, label)
        value = data.get(key, 0)
        if key == "passRate":
            value = f"{value * 100:.1f}%"
        elif value is None:
            value = "—"
        sheet.cell(row, 2, value).alignment = Alignment(horizontal="center")

    row = len(SUMMARY_LABELS) + 3
    sheet.cell(row, 1, "分数段").font = HEADER_FONT
    sheet.cell(row, 2, "人数").font = HEADER_FONT
    for label, (_low, _high) in _bands():
        row += 1
        sheet.cell(row, 1, label)
        sheet.cell(row, 2, data["bands"].get(label, 0)).alignment = Alignment(horizontal="center")

    row += 2
    sheet.cell(row, 1, "题型").font = HEADER_FONT
    sheet.cell(row, 2, "平均分").font = HEADER_FONT
    for key, label in SCORE_LABELS:
        row += 1
        sheet.cell(row, 1, label)
        value = data["averages"].get(key)
        sheet.cell(row, 2, round(value, 2) if value is not None else "").alignment = Alignment(
            horizontal="center"
        )


def totals(pages: list[dict]) -> dict:
    """
    汇总统计：状态计数、总分统计、及格率、分数段、各题型均分、选择题统计。

    总分空白不计入平均；其它题型按“非空单元格”计入各自均分；
    单选按“答案分优先”计算（有答案键时用答案分）。
    """

    pages = list(pages)
    stats = {
        "pages": len(pages),
        "confirmed": sum(1 for page in pages if page.get("status") == const.SCAN_STATUS_CONFIRMED),
        "recognized": sum(1 for page in pages if page.get("status") == const.SCAN_STATUS_RECOGNIZED),
        "pending": sum(1 for page in pages if page.get("status") == const.SCAN_STATUS_PENDING),
        "failed": sum(1 for page in pages if page.get("status") == const.SCAN_STATUS_FAILED),
        "sumOk": sum(1 for page in pages if (page.get("check") or {}).get("sumOk")),
        "issues": sum(1 for page in pages if page.get("issues")),
    }

    totals_values = [
        page["scores"]["total"]["value"]
        for page in pages
        if (page.get("scores") or {}).get("total") and not page["scores"]["total"].get("blank")
    ]
    stats["average"] = round(sum(totals_values) / len(totals_values), 2) if totals_values else 0.0
    stats["high"] = max(totals_values) if totals_values else 0
    stats["low"] = min(totals_values) if totals_values else 0
    stats["passRate"] = (
        round(sum(1 for value in totals_values if value >= PASS_SCORE) / len(totals_values), 4)
        if totals_values
        else 0.0
    )

    bands: dict[str, int] = {}
    for label, (low, high) in _bands():
        bands[label] = sum(1 for value in totals_values if low <= value <= high)
    stats["bands"] = bands

    averages: dict[str, float | None] = {}
    for key, _ in SCORE_LABELS:
        values = [
            int(_final_value(page, key))
            for page in pages
            if _final_value(page, key) is not None
        ]
        averages[key] = round(sum(values) / len(values), 2) if values else None
    stats["averages"] = averages

    graded = [page for page in pages if isinstance(page.get("grade"), dict)]
    stats["choiceGraded"] = len(graded)
    stats["choiceWrong"] = sum(
        len(page["grade"].get("wrong") or []) + len(page["grade"].get("blank") or [])
        for page in graded
    )
    stats["choiceUnsure"] = sum(len(page["grade"].get("unsure") or []) for page in graded)
    stats["choiceConflict"] = sum(1 for page in graded if page["grade"].get("conflict"))
    choice_values = [
        int(page["grade"]["score"])
        for page in graded
        if page["grade"].get("score") is not None
    ]
    stats["choiceAverage"] = (
        round(sum(choice_values) / len(choice_values), 2) if choice_values else None
    )
    stats["choiceMax"] = max(
        (int(page["grade"].get("maxScore") or 0) for page in graded), default=0
    )
    return stats


def _final_value(page: dict, key: str) -> int | None:
    """
    一个分值格的“最终采用分”。

    - 单选：有答案键时用答案分（答案优先），否则用手写分；
    - 其它格：手写分；空白返回 None（导出留空，不当 0 分）。
    """

    if key == "choice":
        grade = page.get("grade")
        if isinstance(grade, dict) and grade.get("keyLength"):
            return int(grade.get("score") or 0)
    item = (page.get("scores") or {}).get(key) or {}
    if item.get("blank"):
        return None
    value = item.get("value")
    return None if value is None else int(value)


def _bands() -> list[tuple[str, tuple[int, int]]]:
    """分数段标签（从高到低）；最低一段写成“60 以下”。"""

    labels: list[tuple[str, tuple[int, int]]] = []
    for low, high in BANDS:
        label = f"{low}~{high}" if low > 0 else f"{high + 1} 以下"
        labels.append((label, (low, high)))
    return labels


def _header(sheet, columns: list[str]) -> None:
    """写表头：加粗 + 浅蓝底 + 居中。"""

    for column, name in enumerate(columns, start=1):
        cell = sheet.cell(1, column, name)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
