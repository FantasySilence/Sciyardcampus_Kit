# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 成绩表解析与名单匹配测试（每人每次作业的矩阵）          #
# ================================================================== #

from __future__ import annotations

import pytest

from scikit.errors import AppError
from scikit.pipeline.scoreboard import (
    assignment_label,
    parse_page,
    row_key,
)
from scikit.tools.regular_scores import match


def word(text: str, left: int, line: int, top: int | None = None, width: int = 40) -> dict:
    """造一个 OCR 词：同一 line 号即同一行。"""

    return {
        "text": text,
        "line": (1, 1, line),
        "left": left,
        "top": top if top is not None else line * 40,
        "width": width,
        "height": 20,
        "conf": 95.0,
    }


def header_line(line: int = 1) -> list[dict]:
    """表头：学号 姓名 (01) (02) [03] [04] [05] 总评。"""

    return [
        word("学号", 40, line),
        word("姓名", 300, line),
        word("(01)", 500, line, width=30),
        word("(02)", 610, line, width=30),
        word("[03", 720, line, width=30),
        word("[04", 830, line, width=30),
        word("[05", 940, line, width=30),
        word("总评", 1050, line, width=40),
    ]


def data_line(
    sid: str,
    name: str,
    scores: dict[int, int],
    line: int,
) -> list[dict]:
    """一行学生：scores 是 {第几列: 分数}，没给的列就是空白格子。"""

    centers = {1: 512, 2: 622, 3: 732, 4: 842, 5: 952, 6: 1062}
    items = [word(sid, 40, line), word(name, 300, line)]
    for column, score in scores.items():
        items.append(word(str(score), centers[column], line, width=20))
    return items


def page_of(*lines: list[dict], columns: list[dict] | None = None) -> dict:
    words = [item for line in lines for item in line]
    return parse_page(words, columns=columns or None, sid_lengths={8})


# ------ 表头与列名 ------ #
def test_header_columns_and_labels() -> None:
    page = page_of(header_line())
    labels = [item["label"] for item in page["columns"]]
    assert labels == [
        "第一次作业",
        "第二次作业",
        "第三次作业",
        "第四次作业",
        "第五次作业",
    ]
    assert page["hasTotal"] is True


def test_assignment_label_chinese_numbers() -> None:
    assert assignment_label(1) == "第一次作业"
    assert assignment_label(10) == "第十次作业"
    assert assignment_label(12) == "第十二次作业"
    assert assignment_label(21) == "第二十一次作业"


# ------ 按坐标归属列 ------ #
def test_numbers_are_mapped_by_position_not_order() -> None:
    """(02) 空着、只有 (01) 和 (03) 有分数：第三个分数要落在第三列。"""

    page = page_of(
        header_line(),
        data_line("42603026", "张三", {1: 84, 3: 28}, line=2),
    )
    row = page["rows"][0]
    assert row["cells"] == {"第一次作业": True, "第三次作业": True}
    assert row["done"] is True


def test_zero_score_counts_as_not_done() -> None:
    page = page_of(
        header_line(),
        data_line("42603049", "朱文泽", {1: 0, 2: 28}, line=2),
    )
    row = page["rows"][0]
    assert row["cells"] == {"第一次作业": False, "第二次作业": True}
    assert row["done"] is True


def test_all_zero_row_is_not_done() -> None:
    page = page_of(
        header_line(),
        data_line("42603090", "李四", {1: 0, 2: 0}, line=2),
    )
    row = page["rows"][0]
    assert row["done"] is False
    assert row["cells"] == {"第一次作业": False, "第二次作业": False}


def test_total_column_is_ignored() -> None:
    """总评列的数字不能算成作业。"""

    page = page_of(
        header_line(),
        data_line("42603026", "王五", {1: 84, 6: 99}, line=2),
    )
    row = page["rows"][0]
    assert row["cells"] == {"第一次作业": True}


def test_table_without_header_uses_previous_columns() -> None:
    header = page_of(header_line())
    page = parse_page(
        data_line("42603026", "张三", {1: 84, 4: 30}, line=5),
        columns=header["columns"],
        sid_lengths={8},
    )
    row = page["rows"][0]
    assert row["cells"] == {"第一次作业": True, "第四次作业": True}


def test_header_with_misread_number_keeps_column() -> None:
    """OCR 把“(01)”读成“[0”时，这一列不能丢：按顺序补成第一次作业。"""

    broken = [
        word("学号", 40, 1),
        word("姓名", 300, 1),
        word("[0", 500, 1, width=30),  # 读坏的 (01)
        word("[02]", 610, 1, width=30),
        word("[03]", 720, 1, width=30),
        word("总评", 830, 1, width=40),
    ]
    page = page_of(broken, data_line("42603026", "张三", {1: 84, 2: 30, 3: 28}, line=2))
    labels = [item["label"] for item in page["columns"]]
    assert labels == ["第一次作业", "第二次作业", "第三次作业"]
    row = page["rows"][0]
    assert row["cells"] == {
        "第一次作业": True,
        "第二次作业": True,
        "第三次作业": True,
    }
    assert row["review"] is False


def test_header_numbers_used_when_complete() -> None:
    """表头数字能读全时按数字命名（(06)(07) 不会被叫成第一、第二次）。"""

    header = [
        word("学号", 40, 1),
        word("姓名", 300, 1),
        word("(06)", 500, 1, width=30),
        word("(07)", 610, 1, width=30),
    ]
    page = page_of(header, data_line("42603026", "张三", {1: 84}, line=2))
    assert [item["label"] for item in page["columns"]] == ["第六次作业", "第七次作业"]


def test_no_header_falls_back_and_marks_review() -> None:
    page = page_of(data_line("42603026", "张三", {1: 84, 2: 30}, line=2))
    assert [item["label"] for item in page["columns"]] == ["第一次作业", "第二次作业"]
    assert page["rows"][0]["review"] is True


def test_header_and_toolbar_lines_are_skipped() -> None:
    toolbar = [word("显示/隐藏列", 20, 1), word("42630006", 400, 1)]
    page = page_of(toolbar, header_line(line=2), data_line("42603026", "张三", {1: 84}, line=3))
    assert len(page["rows"]) == 1
    assert page["rows"][0]["sid"] == "42603026"


def test_numeric_sids_rejects_class_code() -> None:
    words = [word("202620271ECO10105", 40, 1), word("张三", 300, 1)]
    # 没有名单长度约束时，宽松模式会把它当学号
    assert parse_page(words)["rows"][0]["sid"] == "202620271ECO10105"
    assert parse_page(words, numeric_sids=True)["rows"] == []


def test_row_key_uses_sid_only() -> None:
    assert row_key({"sid": "42603026", "name": "张三", "cells": {}}) == "sid:42603026"
    # 没有学号时退化为整行文本（姓名不参与身份判断）
    assert row_key({"sid": "", "name": "张三", "cells": {}, "raw": "张三 84"}) == "raw:张三 84"


def test_parse_ignores_name_column() -> None:
    """成绩表不解析姓名：姓名由名单按学号补，预览里显示的姓名一定是对的。"""

    page = page_of(
        header_line(),
        data_line("42603026", "张叁", {1: 84}, line=2),
    )
    row = page["rows"][0]
    assert row["sid"] == "42603026"
    assert row["name"] == ""


# ------ 同步 ------ #
def make_classes() -> list[dict]:
    return [
        {
            "id": "c1",
            "name": "一班",
            "students": [
                {"sid": "42603026", "name": "张三", "done": False, "cells": {}},
                {"sid": "42603040", "name": "李四", "done": False, "cells": {}},
            ],
        }
    ]


def test_sync_writes_cells_by_sid() -> None:
    classes = make_classes()
    rows = [
        {
            "sid": "42603026",
            "name": "张三",
            "cells": {"第一次作业": True, "第二次作业": False},
        }
    ]
    result = match.sync(classes, rows)
    assert result["report"]["matched"] == 1
    student = classes[0]["students"][0]
    assert student["cells"] == {"第一次作业": True, "第二次作业": False}
    assert student["done"] is True
    # 没出现的学生保持原样
    assert classes[0]["students"][1]["cells"] == {}


def test_sync_only_done_skips_empty_cells() -> None:
    classes = make_classes()
    rows = [{"sid": "42603026", "name": "张三", "cells": {"第一次作业": False}}]
    result = match.sync(classes, rows, only_done=True)
    assert result["report"]["matched"] == 1
    assert classes[0]["students"][0]["cells"] == {}

    match.sync(classes, rows, only_done=False)
    assert classes[0]["students"][0]["cells"] == {"第一次作业": False}


def test_sync_merges_multiple_captures() -> None:
    """先抓第一次作业、再抓第二次作业：两次结果要能累加。"""

    classes = make_classes()
    match.sync(classes, [{"sid": "42603026", "name": "张三", "cells": {"第一次作业": True}}])
    match.sync(classes, [{"sid": "42603026", "name": "张三", "cells": {"第二次作业": True}}])
    assert classes[0]["students"][0]["cells"] == {
        "第一次作业": True,
        "第二次作业": True,
    }


def test_sync_ignores_ocr_name() -> None:
    """姓名不参与匹配：OCR 认错名字也不影响按学号登记。"""

    classes = make_classes()
    rows = [{"sid": "42603026", "name": "张叁", "cells": {"第一次作业": True}}]
    result = match.sync(classes, rows)
    assert result["report"]["matched"] == 1
    assert result["report"]["conflicts"] == []
    assert classes[0]["students"][0]["cells"] == {"第一次作业": True}


def test_sync_without_sid_is_unmatched() -> None:
    """没有学号的行不再按姓名猜测，直接进“名单里没有”。"""

    classes = make_classes()
    rows = [{"sid": "", "name": "李四", "cells": {"第一次作业": True}}]
    result = match.sync(classes, rows)
    assert result["report"]["matched"] == 0
    assert result["report"]["unmatched"][0]["name"] == "李四"
    assert "学号" in result["report"]["unmatched"][0]["status"]


def test_sync_reports_unmatched_and_duplicate_sid() -> None:
    """同一个学号在多个班里出现时，不猜，列进需要人工确认。"""

    classes = make_classes()
    classes.append(
        {
            "id": "c2",
            "name": "二班",
            "students": [{"sid": "42603026", "name": "张三", "done": False, "cells": {}}],
        }
    )
    rows = [{"sid": "42603026", "cells": {"第一次作业": True}}]
    result = match.sync(classes, rows)
    assert result["report"]["matched"] == 0
    assert "2 个班" in result["report"]["conflicts"][0]["reason"]

    stranger = match.sync(classes, [{"sid": "99999999", "cells": {"第一次作业": True}}])
    assert stranger["report"]["unmatched"][0]["sid"] == "99999999"


def test_set_cell_and_set_done() -> None:
    classes = make_classes()
    match.set_cell(classes, "c1", "42603026", "", "第三次作业", True)
    assert classes[0]["students"][0]["cells"] == {"第三次作业": True}

    match.set_done(classes, "c1", "", "李四", True)
    assert classes[0]["students"][1]["done"] is True

    with pytest.raises(AppError) as error:
        match.set_cell(classes, "c1", "00000000", "", "第一次作业", True)
    assert error.value.code == "STUDENT_NOT_FOUND"