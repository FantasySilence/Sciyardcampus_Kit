# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩登记端到端测试：导入名单 → 抓取 → 同步 → 导出  #
# ================================================================== #
# 抓取部分用假设备 + 假 OCR（直接给带坐标的词），测的是
# “解析 → 临时表格 → 写回名单 → Excel”这条链路，不依赖模拟器和 Tesseract。

from __future__ import annotations

from PIL import Image

from scikit.tools.regular_scores import actions

ROSTER_CSV = "学号,姓名\n42603026,张三\n42603040,李四\n42603049,王五\n"

COLUMN_CENTERS = {1: 512, 2: 622, 3: 732, 4: 842, 5: 952, 6: 1062}


def word(text: str, left: int, line: int, width: int = 40) -> dict:
    return {
        "text": text,
        "line": (1, 1, line),
        "left": left,
        "top": line * 40,
        "width": width,
        "height": 20,
        "conf": 95.0,
    }


def header(line: int = 1) -> list[dict]:
    return [
        word("学号", 40, line),
        word("姓名", 300, line),
        word("(01)", 500, line, 30),
        word("(02)", 610, line, 30),
        word("[03", 720, line, 30),
        word("总评", 1050, line, 40),
    ]


def student(sid: str, name: str, scores: dict[int, int], line: int) -> list[dict]:
    items = [word(sid, 40, line), word(name, 300, line)]
    for column, score in scores.items():
        items.append(word(str(score), COLUMN_CENTERS[column], line, 20))
    return items


SCREEN_ONE = header(1) + student("42603026", "张三", {1: 84, 2: 0}, 2) + student(
    "42603040", "李四", {2: 30, 3: 28}, 3
)
SCREEN_TWO = student("42603049", "王五", {1: 90}, 4) + student("99999999", "陌生人", {1: 70}, 5)


class FakeOcr:
    """按顺序返回预设词表的假 OCR。"""

    def __init__(self, pages: list[list[dict]]) -> None:
        self._pages = pages
        self.calls = 0

    def words(self, image, lang=None, config=None) -> list[dict]:  # noqa: ANN001
        page = self._pages[min(self.calls, len(self._pages) - 1)]
        self.calls += 1
        return page

    def text(self, image, lang=None, config=None) -> str:  # noqa: ANN001 - 协议兼容
        return ""


class FakeDevice:
    """按顺序返回几张不同颜色的整屏，记录滑动次数。"""

    channel = "adb"

    def __init__(self, frames: list[Image.Image]) -> None:
        self._frames = frames
        self.swipes: list[int] = []
        self.closed = False

    def describe(self) -> dict:
        return {"channel": "fake"}

    def capture(self) -> Image.Image:
        index = min(len(self.swipes), len(self._frames) - 1)
        return self._frames[index].copy()

    def swipe(self, pixels: int) -> None:
        self.swipes.append(int(pixels))

    def tap(self, x: int, y: int) -> None:
        return

    def close(self) -> None:
        self.closed = True


def make_frames() -> list[Image.Image]:
    return [
        Image.new("RGB", (400, 200), (250, 250, 250)),
        Image.new("RGB", (400, 200), (240, 240, 240)),
        Image.new("RGB", (400, 200), (230, 230, 230)),
    ]


def write_roster(tmp_path):
    file = tmp_path / "计算机2101.csv"
    file.write_text(ROSTER_CSV, encoding="utf-8-sig")
    return file


def import_roster(api, path):
    result = api.tool_call("regular_scores", "import_roster", {"paths": [str(path)]})
    assert result["ok"] is True, result
    return result["data"]


def run_fetch(api, wait_job, monkeypatch, pages, screens=2) -> dict:
    device = FakeDevice(make_frames())
    ocr = FakeOcr(pages)
    monkeypatch.setattr(actions, "create_device", lambda *args, **kwargs: device)
    monkeypatch.setattr(actions, "_ocr", lambda *args, **kwargs: ocr)
    monkeypatch.setattr("scikit.const.CAPTURE_FRAME_WAIT", 0.0)
    api.settings_save("regular_scores", {"capture": {"screens": screens, "settle": 0.01}})

    started = api.tool_call("regular_scores", "start_fetch", {"screens": screens})
    assert started["ok"] is True, started
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot
    assert device.closed is True
    return snapshot["result"]


# ------------------------------------------------------------------ #
def test_import_roster_creates_class(api, tmp_path, data_root) -> None:
    data = import_roster(api, write_roster(tmp_path))
    assert len(data["classes"]) == 1
    item = data["classes"][0]
    assert item["name"] == "计算机2101"
    assert item["stats"]["total"] == 3
    assert (data_root.settings_dir / "regular_scores_classes.json").exists()


def test_import_from_base64_keeps_original_class_name(api) -> None:
    """前端 <input type=file> 走 base64 上传时，班级名要用原文件名。"""

    import base64

    payload = {
        "files": [
            {
                "name": "周一下午班.csv",
                "dataBase64": base64.b64encode(
                    "学号,姓名\n42603026,张三\n".encode("utf-8-sig")
                ).decode(),
            }
        ]
    }
    result = api.tool_call("regular_scores", "import_roster", payload)
    assert result["ok"] is True, result
    item = result["data"]["classes"][0]
    assert item["name"] == "周一下午班"
    assert item["source"] == "周一下午班.csv"


def test_import_roster_rejects_empty(api, tmp_path) -> None:
    file = tmp_path / "空的.csv"
    file.write_text("a,b\n", encoding="utf-8")
    result = api.tool_call("regular_scores", "import_roster", {"paths": [str(file)]})
    assert result["ok"] is False
    assert result["error"]["code"] == "ROSTER_EMPTY"


def test_fetch_builds_matrix(api, tmp_path, wait_job, monkeypatch) -> None:
    import_roster(api, write_roster(tmp_path))
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE, SCREEN_TWO])

    batch = api.tool_call("regular_scores", "batch_get")["data"]["batch"]
    assert batch["columns"] == ["第一次作业", "第二次作业", "第三次作业"]
    assert batch["hasTotal"] is True

    rows = {row["sid"]: row for row in batch["rows"]}
    assert rows["42603026"]["cells"] == {"第一次作业": True, "第二次作业": False}
    assert rows["42603040"]["cells"] == {"第二次作业": True, "第三次作业": True}
    assert rows["42603049"]["cells"] == {"第一次作业": True}
    assert "99999999" in rows


def test_sync_writes_cells(api, tmp_path, wait_job, monkeypatch) -> None:
    import_roster(api, write_roster(tmp_path))
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE, SCREEN_TWO])

    synced = api.tool_call("regular_scores", "sync", {})
    assert synced["ok"] is True, synced
    data = synced["data"]
    report = data["report"]
    assert report["matched"] == 3  # 陌生人的学号不在名单里
    assert [item["sid"] for item in report["unmatched"]] == ["99999999"]

    students = {item["sid"]: item for item in data["classes"][0]["students"]}
    assert students["42603026"]["cells"] == {"第一次作业": True, "第二次作业": False}
    assert students["42603040"]["cells"] == {"第二次作业": True, "第三次作业": True}
    assert students["42603040"]["name"] == "李四"
    assert students["42603026"]["done"] is True
    assert data["totals"]["columns"] == ["第一次作业", "第二次作业", "第三次作业"]


def test_sync_without_roster_fails(api, wait_job, monkeypatch) -> None:
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE])
    result = api.tool_call("regular_scores", "sync")
    assert result["ok"] is False
    assert result["error"]["code"] == "NO_CLASSES"


def test_batch_update_cells_and_remove(api, tmp_path, wait_job, monkeypatch) -> None:
    import_roster(api, write_roster(tmp_path))
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE, SCREEN_TWO])

    batch = api.tool_call("regular_scores", "batch_get")["data"]["batch"]
    target = next(row for row in batch["rows"] if row["sid"] == "42603026")
    # 姓名由名单按学号补上，不来自 OCR
    assert target["name"] == "张三"

    updated = api.tool_call(
        "regular_scores",
        "batch_update",
        {"rows": [{"id": target["id"], "cells": {"第二次作业": True}}]},
    )
    assert updated["ok"] is True, updated
    row = next(item for item in updated["data"]["batch"]["rows"] if item["id"] == target["id"])
    assert row["cells"]["第二次作业"] is True
    assert row["done"] is True
    assert row["review"] is False

    stranger = next(row for row in batch["rows"] if row["sid"] == "99999999")
    removed = api.tool_call("regular_scores", "batch_update", {"remove": [stranger["id"]]})
    assert all(item["sid"] != "99999999" for item in removed["data"]["batch"]["rows"])


def test_auto_screens_ends_with_determinate_progress(api, tmp_path, wait_job, monkeypatch) -> None:
    """抓取屏数 0（抓到到底）结束时，进度必须有确定的 total。

    total 为空时前端会一直显示“来回移动”的不确定动画，任务结束了还在动。
    """

    import_roster(api, write_roster(tmp_path))
    device = FakeDevice(make_frames())
    ocr = FakeOcr([SCREEN_ONE, SCREEN_TWO])
    monkeypatch.setattr(actions, "create_device", lambda *args, **kwargs: device)
    monkeypatch.setattr(actions, "_ocr", lambda *args, **kwargs: ocr)
    monkeypatch.setattr("scikit.const.CAPTURE_FRAME_WAIT", 0.0)
    api.settings_save("regular_scores", {"capture": {"screens": 0, "settle": 0.01}})

    started = api.tool_call("regular_scores", "start_fetch", {"screens": 0})
    assert started["ok"] is True, started
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot

    progress = snapshot["progress"]
    assert progress["total"] is not None
    assert progress["total"] >= 1
    assert progress["current"] == progress["total"]
    assert progress["label"] == "抓取完成"


def test_batch_update_does_not_duplicate_columns(api, tmp_path, wait_job, monkeypatch) -> None:
    """保存修改后列不能翻倍：之前“已有列 + 行里推出的列”直接拼接，每保存一次就多一组。"""

    import_roster(api, write_roster(tmp_path))
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE, SCREEN_TWO])

    expected = ["第一次作业", "第二次作业", "第三次作业"]
    batch = api.tool_call("regular_scores", "batch_get")["data"]["batch"]
    assert batch["columns"] == expected

    target = next(row for row in batch["rows"] if row["sid"] == "42603026")
    for _ in range(3):
        result = api.tool_call(
            "regular_scores",
            "batch_update",
            {"rows": [{"id": target["id"], "cells": {"第二次作业": True}}]},
        )
        assert result["ok"] is True, result
        assert result["data"]["batch"]["columns"] == expected

    assert api.tool_call("regular_scores", "batch_get")["data"]["batch"]["columns"] == expected


def test_sort_columns_dedupes_and_orders() -> None:
    from scikit.tools.regular_scores import repo

    labels = ["第二次作业", "第一次作业", "第二次作业", "第三次作业", "", "第一次作业"]
    assert repo.sort_columns(labels) == ["第一次作业", "第二次作业", "第三次作业"]


def test_manual_cell_toggle(api, tmp_path) -> None:
    data = import_roster(api, write_roster(tmp_path))
    class_id = data["classes"][0]["id"]

    toggled = api.tool_call(
        "regular_scores",
        "set_done",
        {"classId": class_id, "sid": "42603026", "label": "第一次作业", "done": True},
    )
    assert toggled["ok"] is True, toggled
    student = toggled["data"]["classes"][0]["students"][0]
    assert student["cells"] == {"第一次作业": True}
    assert student["source"] == "manual"

    removed = api.tool_call("regular_scores", "remove_class", {"classId": class_id})
    assert removed["ok"] is True
    assert removed["data"]["classes"] == []


def test_preview_returns_columns(api, tmp_path, data_root) -> None:
    import_roster(api, write_roster(tmp_path))
    client = api
    preview = client.tool_call("regular_scores", "preview")
    assert preview["ok"] is True
    assert preview["data"]["filename"].endswith(".xlsx")
    assert sorted(path.name for path in data_root.score_output_dir.glob("*")) == []


def test_export_builds_matrix(api, tmp_path, data_root, wait_job, monkeypatch) -> None:
    import_roster(api, write_roster(tmp_path))
    run_fetch(api, wait_job, monkeypatch, [SCREEN_ONE, SCREEN_TWO])
    api.tool_call("regular_scores", "sync", {})

    started = api.tool_call("regular_scores", "start_export", {"filename": "平时成绩.xlsx"})
    assert started["ok"] is True, started
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot
    result = snapshot["result"]
    assert result["total"] == 3
    assert result["columns"] == ["第一次作业", "第二次作业", "第三次作业"]

    from openpyxl import load_workbook

    target = data_root.root / result["path"]
    workbook = load_workbook(target)
    # 每个班一张逐人矩阵表，不再有“汇总”
    assert workbook.sheetnames == ["计算机2101"]
    assert "汇总" not in workbook.sheetnames

    sheet = workbook["计算机2101"]
    assert [cell.value for cell in sheet[1]] == [
        "序号",
        "学号",
        "姓名",
        "第一次作业",
        "第二次作业",
        "第三次作业",
        "总评",
    ]
    # 张三：第一次作业有分数，第二次是 0 分 -> 空格
    assert sheet.cell(2, 2).value == "42603026"
    assert sheet.cell(2, 3).value == "张三"
    assert sheet.cell(2, 4).value == "✓"
    assert sheet.cell(2, 5).value is None
    # 总评列留白
    assert all(sheet.cell(row, 7).value is None for row in range(2, 5))
    workbook.close()


def test_export_requires_assignment_data(api) -> None:
    result = api.tool_call("regular_scores", "start_export")
    assert result["ok"] is False
    assert result["error"]["code"] in ("NOTHING_TO_EXPORT",)


def test_classes_get_shape(api) -> None:
    data = api.tool_call("regular_scores", "classes_get")["data"]
    assert data["classes"] == []
    assert data["batch"]["rows"] == []
    assert data["batch"]["columns"] == []
    assert data["totals"]["total"] == 0