# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 班级名单解析测试：xlsx / csv / txt、表头识别、去重      #
# ================================================================== #

from __future__ import annotations

import pytest

from scikit.errors import AppError
from scikit.pipeline import roster


def write_csv(path, text: str, encoding: str = "utf-8-sig"):
    path.write_text(text, encoding=encoding)
    return path


def test_parse_csv_with_header(tmp_path) -> None:
    file = write_csv(
        tmp_path / "计算机2101.csv",
        "学号,姓名,班级\n"
        "2021010101,张三,计算机2101\n"
        "2021010102,李四,计算机2101\n",
    )
    classes = roster.parse_roster(file)
    assert len(classes) == 1
    assert classes[0]["name"] == "计算机2101"
    assert [student["sid"] for student in classes[0]["students"]] == [
        "2021010101",
        "2021010102",
    ]
    assert classes[0]["students"][0]["done"] is False


def test_parse_csv_splits_by_class_column(tmp_path) -> None:
    file = write_csv(
        tmp_path / "名单.csv",
        "学号,姓名,教学班\n"
        "2021010101,张三,一班\n"
        "2021010102,李四,二班\n"
        "2021010103,王五,一班\n",
    )
    classes = roster.parse_roster(file)
    assert {item["name"] for item in classes} == {"一班", "二班"}
    first = next(item for item in classes if item["name"] == "一班")
    assert len(first["students"]) == 2


def test_parse_csv_without_header_falls_back_to_columns(tmp_path) -> None:
    file = write_csv(tmp_path / "无表头.csv", "2021010101,张三\n2021010102,李四\n")
    classes = roster.parse_roster(file)
    assert classes[0]["name"] == "无表头"
    assert [student["name"] for student in classes[0]["students"]] == ["张三", "李四"]


def test_parse_tab_delimited_and_gbk(tmp_path) -> None:
    file = tmp_path / "名单.txt"
    file.write_bytes("学号\t姓名\n2021010101\t张三\n".encode("gbk"))
    classes = roster.parse_roster(file)
    assert classes[0]["students"][0]["name"] == "张三"


def test_parse_xlsx_multiple_sheets(tmp_path) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    first = workbook.active
    first.title = "第一班"
    first.append(["学号", "姓名"])
    first.append([2021010101, "张三"])  # 数字型学号
    first.append([2021010102, "李四"])
    second = workbook.create_sheet("第二班")
    second.append(["学号", "姓名"])
    second.append([2021010201, "王五"])
    path = tmp_path / "两个班.xlsx"
    workbook.save(path)

    classes = roster.parse_roster(path)
    names = {item["name"] for item in classes}
    assert names == {"第一班", "第二班"}
    # 数字型学号不能变成 2021010101.0
    first_class = next(item for item in classes if item["name"] == "第一班")
    assert first_class["students"][0]["sid"] == "2021010101"


def test_duplicate_students_are_deduped(tmp_path) -> None:
    file = write_csv(
        tmp_path / "重复.csv",
        "学号,姓名\n2021010101,张三\n2021010101,张三\n2021010102,李四\n",
    )
    classes = roster.parse_roster(file)
    assert len(classes[0]["students"]) == 2


def test_header_noise_rows_are_ignored(tmp_path) -> None:
    file = write_csv(
        tmp_path / "带合计.csv",
        "学号,姓名\n2021010101,张三\n合计,,2\n学号,姓名\n",
    )
    classes = roster.parse_roster(file)
    assert [student["sid"] for student in classes[0]["students"]] == ["2021010101"]


def test_unsupported_format_and_empty_file(tmp_path) -> None:
    bad = tmp_path / "名单.xls"
    bad.write_bytes(b"not really excel")
    with pytest.raises(AppError) as error:
        roster.parse_roster(bad)
    assert error.value.code == "ROSTER_FORMAT_UNSUPPORTED"

    empty = write_csv(tmp_path / "空.csv", "a,b\n")
    with pytest.raises(AppError) as error:
        roster.parse_roster(empty)
    assert error.value.code == "ROSTER_EMPTY"


def test_merge_classes_keeps_done_state() -> None:
    existing = [
        {
            "id": "a",
            "name": "一班",
            "source": "旧.xlsx",
            "sheet": "",
            "students": [{"sid": "1", "name": "张三", "done": True, "status": "已完成"}],
        }
    ]
    incoming = [
        {
            "name": "一班",
            "source": "新.xlsx",
            "sheet": "",
            "students": [{"sid": "1", "name": "张三"}, {"sid": "2", "name": "李四"}],
        }
    ]
    merged = roster.merge_classes(existing, incoming, replace=False)
    assert len(merged) == 1
    assert len(merged[0]["students"]) == 2
    # 合并时已有的完成状态不能被空数据冲掉
    assert merged[0]["students"][0]["done"] is True

    replaced = roster.merge_classes(existing, incoming, replace=True)
    assert all(student["done"] is False for student in replaced[0]["students"])


def test_normalize_sid_handles_excel_numbers() -> None:
    assert roster.normalize_sid(2021010101) == "2021010101"
    assert roster.normalize_sid(2021010101.0) == "2021010101"
    assert roster.normalize_sid(" 2021 010101 ") == "2021010101"
    assert roster.normalize_sid(None) == ""
    # 全角数字也要归一
    assert roster.normalize_sid("２０２１０１０１０１") == "2021010101"