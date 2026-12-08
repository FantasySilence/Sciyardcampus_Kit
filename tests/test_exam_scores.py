# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩登记：识别链路与工具动作的端到端测试             #
# ================================================================== #
# 没有真实扫描件时，按《扫描识别方案》的几何规格“画”一张 A4：
#   白纸 + 左右黑条（5.5 / 4.5 mm、16.7 / 31.4 mm 高）+ 表格线 + 手写数字/字母。
# 再走“上传 → 识别 → 人工修改 → 确认 → 导出 Excel”整条链路。
# 字体用系统 Arial（Windows 自带）；数字只选模型稳定的 1/2/3/5/8/9。

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from scikit import const
from scikit.pipeline import cnn, scan_grade, scan_image, scan_ocr
from scikit.tools.exam_scores import repo

# A4 在 150 dpi 下约 1240 × 1754
PAGE_W, PAGE_H = 1240, 1754
PX_PER_MM = PAGE_W / 210.0
LEFT_BAR_MM = 5.5
RIGHT_BAR_MM = 4.5
GAP_MM = 0.8
CONTENT_MM = 156.0
SCORE_H_MM = 16.7
ANSWER_H_MM = 31.4
# 内容区列宽（cm）：2.2 / 3.6 / 2.7 / 2.7 / 2.7 / 1.7
COLUMN_CM = (2.2, 3.6, 2.7, 2.7, 2.7, 1.7)
SCORE_ROW_RATIO = 0.4311
FONT_PATH = r"C:\Windows\Fonts\arial.ttf"
VALUES = ("38", "15", "8", "28", "89")
LETTERS = "ABCDABCDABCDABCDABCD"


def px(mm: float) -> int:
    """毫米转像素（按 150 dpi 的 A4 宽）。"""

    return int(round(mm * PX_PER_MM))


def geometry(score_top: int = 200) -> dict:
    """按方案算出两块表的矩形与内容区。"""

    left_w = px(LEFT_BAR_MM)
    right_w = px(RIGHT_BAR_MM)
    gap = px(GAP_MM)
    content_w = px(CONTENT_MM)
    table_w = left_w + gap + content_w + gap + right_w
    x0 = (PAGE_W - table_w) // 2
    content_x0 = x0 + left_w + gap
    content_x1 = content_x0 + content_w
    score_bottom = score_top + px(SCORE_H_MM)
    answer_top = score_bottom + 120
    answer_bottom = answer_top + px(ANSWER_H_MM)
    return {
        "left": (x0, score_top, x0 + left_w, score_bottom),
        "right": (content_x1 + gap, score_top, content_x1 + gap + right_w, score_bottom),
        "content": (content_x0, score_top, content_x1, score_bottom),
        "answerLeft": (x0, answer_top, x0 + left_w, answer_bottom),
        "answerRight": (content_x1 + gap, answer_top, content_x1 + gap + right_w, answer_bottom),
        "answer": (content_x0, answer_top, content_x1, answer_bottom),
    }


def _edges(rect: tuple[float, float, float, float], ratios: tuple[float, ...]) -> list[float]:
    """按比例切横向边界。"""

    x0, _, x1, _ = rect
    total = sum(ratios)
    edges = [x0]
    for ratio in ratios:
        edges.append(edges[-1] + (x1 - x0) * ratio / total)
    return edges


def score_cells(geo: dict) -> list[tuple[int, int, int, int]]:
    """得分行 5 个格子（跳过题型列），与方案 5.3 的比例一致。"""

    x0, y0, x1, y1 = geo["content"]
    top = y0 + (y1 - y0) * SCORE_ROW_RATIO
    edges = _edges(geo["content"], COLUMN_CM)
    return [(int(edges[i]), int(top), int(edges[i + 1]), int(y1)) for i in range(1, len(edges) - 1)]


def answer_cells(geo: dict) -> list[tuple[int, int, int, int]]:
    """答题卡 20 个答案格（第 2、4 行）。"""

    x0, y0, x1, y1 = geo["answer"]
    height = y1 - y0
    width = x1 - x0
    rows = (0.1975, 0.5, 0.6975, 1.0)
    # 内容是 15.6 cm 宽：题号列 1.10 cm、每格 1.45 cm
    number_ratio = 1.10 / 15.6
    cell_ratio = 1.45 / 15.6
    boxes = []
    for row in (0, 2):
        top = y0 + height * rows[row]
        bottom = y0 + height * rows[row + 1]
        for index in range(10):
            left = x0 + width * (number_ratio + index * cell_ratio)
            right = x0 + width * (number_ratio + (index + 1) * cell_ratio)
            boxes.append((int(left), int(top), int(right), int(bottom)))
    return boxes


def _write(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], text: str, ratio: float) -> None:
    """在格子中央写一个字。"""

    if not text or text == "-":
        return
    x0, y0, x1, y1 = box
    font = ImageFont.truetype(FONT_PATH, max(12, int((y1 - y0) * ratio)))
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text(
        (
            x0 + (x1 - x0 - (bbox[2] - bbox[0])) / 2 - bbox[0],
            y0 + (y1 - y0 - (bbox[3] - bbox[1])) / 2 - bbox[1],
        ),
        text,
        fill=(15, 25, 70),
        font=font,
    )


def make_page(values: tuple[str, ...], letters: str, *, rotate: float = 0.0) -> tuple[Image.Image, dict]:
    """画一张 A4 扫描件，返回 (图, 几何)。"""

    geo = geometry()
    image = Image.new("RGB", (PAGE_W, PAGE_H), (252, 252, 250))
    draw = ImageDraw.Draw(image)

    for box in (geo["left"], geo["right"], geo["answerLeft"], geo["answerRight"]):
        draw.rectangle(box, fill=(0, 0, 0))

    # 得分表：外框 + 6 列 + 表头线（0.75 pt ≈ 1 px 浅灰）
    x0, y0, x1, y1 = geo["content"]
    edges = _edges(geo["content"], COLUMN_CM)
    for x in edges:
        draw.line([(x, y0), (x, y1)], fill=(120, 120, 120), width=1)
    header = y0 + (y1 - y0) * SCORE_ROW_RATIO
    draw.line([(x0, header), (x1, header)], fill=(120, 120, 120), width=1)
    for y in (y0, y1):
        draw.line([(x0, y), (x1, y)], fill=(120, 120, 120), width=1)

    for box, text in zip(score_cells(geo), values, strict=False):
        _write(draw, box, text, 0.72)
    for box, letter in zip(answer_cells(geo), letters, strict=False):
        _write(draw, box, letter, 0.58)

    if rotate:
        image = image.rotate(rotate, resample=Image.Resampling.BILINEAR, fillcolor=(252, 252, 250))
    return image, geo


def save_page(tmp_path: Path, name: str, values=VALUES, letters=LETTERS) -> Path:
    """把画好的卷子存成 png，返回路径。"""

    page, _ = make_page(values, letters)
    target = tmp_path / name
    page.save(target)
    return target


def import_files(api, path: Path, title: str = "第一次随堂测试") -> dict:
    """上传一张扫描件，返回最新状态。"""

    result = api.tool_call("exam_scores", "import_files", {"paths": [str(path)], "title": title})
    assert result["ok"] is True, result
    return result["data"]


def review(api, page_id: str, **payload) -> dict:
    """调 page_update。"""

    body = {"id": page_id, **payload}
    return api.tool_call("exam_scores", "page_update", body)


# ================================================================== #
# @Description: 基础算法                                              #
# ================================================================== #
def test_otsu_separates_ink_from_paper() -> None:
    """Otsu 阈值应该落在纸与墨之间。"""

    page, _ = make_page(VALUES, LETTERS)
    gray = scan_image.to_gray(page)
    limit = scan_image.otsu(gray)
    mask = scan_image.binarize(gray, limit)
    assert 40 < limit < 200
    assert 0.01 < mask.mean() < 0.20  # 黑条 + 表格线 + 字迹，不会整页黑或全白


def test_parse_identity() -> None:
    """文件名解析：批次_序号_学号。"""

    assert repo.parse_identity("2026M1_012_2023010101.png") == {"sid": "2023010101", "seq": 12}
    assert repo.parse_identity("2023010101.jpg")["sid"] == "2023010101"
    assert repo.parse_identity("scan 001.png") == {"sid": "", "seq": 1}
    assert repo.parse_identity("随便起的名字.png")["sid"] == ""


def test_components_counts_disjoint_blobs() -> None:
    """连通域：两个方块算两块。"""

    mask = np.zeros((40, 60), dtype=bool)
    mask[5:15, 5:15] = True
    mask[25:35, 30:45] = True
    blobs = scan_image.components(mask)
    assert len(blobs) == 2
    assert sorted((blob["w"], blob["h"]) for blob in blobs) == [(10, 10), (15, 10)]


# ================================================================== #
# @Description: 定位与切格                                            #
# ================================================================== #
def _assert_inside(found, expected, tolerance: float = 0.03) -> bool:
    """识别出的框应该在手工算出的格子范围内（允许 3% 的收缩误差）。"""

    for actual, want in zip(found, expected, strict=False):
        span = max(1, expected[2] - expected[0])
        assert abs(actual - want) <= max(4, span * tolerance), (found, expected)
    return True


def test_locate_finds_two_tables() -> None:
    """正放的扫描件：4 条定位条、得分表与答题卡都定位到。"""

    page, geo = make_page(VALUES, LETTERS)
    located = scan_image.locate_page(scan_image.to_gray(page))
    assert located["ok"], located
    assert len(located["bars"]) == 4
    assert len(located["scoreCells"]) == 5
    assert len(located["answerCells"]) == 20

    for found, expected in zip(located["scoreCells"], score_cells(geo), strict=False):
        expected = scan_image.inset_rect(expected, const.SCAN_INSET_DEFAULT)
        _assert_inside(found, expected, tolerance=0.02)
    for found, expected in zip(located["answerCells"], answer_cells(geo), strict=False):
        expected = scan_image.inset_rect(expected, const.SCAN_ANSWER_INSET_DEFAULT)
        _assert_inside(found, expected, tolerance=0.02)


def test_locate_survives_tilt_and_180() -> None:
    """倾斜 2.5° 自动纠偏；180° 颠倒能判出来并转回来。"""

    page, _ = make_page(VALUES, LETTERS, rotate=2.5)
    located = scan_image.locate_page(scan_image.to_gray(page))
    assert located["ok"], located
    assert abs(located["angle"]) >= 1.5

    flipped = Image.fromarray(scan_image.to_gray(page)).rotate(
        180, resample=Image.Resampling.BILINEAR
    )
    result = scan_image.locate_page(scan_image.to_gray(flipped))
    assert result["ok"], result
    assert "rotated_180" in result["warnings"]


# ================================================================== #
# @Description: 单元格识别                                          #
# ================================================================== #
def _render_glyph(text: str) -> np.ndarray:
    """用 Arial 渲染一个字符，做成 28×28 模型输入。"""

    font = ImageFont.truetype(FONT_PATH, 96)
    canvas = Image.new("L", (160, 160), 0)
    draw = ImageDraw.Draw(canvas)
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text(
        ((160 - (bbox[2] - bbox[0])) // 2 - bbox[0], (160 - (bbox[3] - bbox[1])) // 2 - bbox[1]),
        text,
        fill=255,
        font=font,
    )
    return scan_ocr.normalize_glyph(np.asarray(canvas) > 100)


def test_cnn_matches_rendered_glyphs() -> None:
    """推理层与训练框架一致（字母模型要转置输入，否则 B→Q）。"""

    digit = cnn.digit_model()
    letter = cnn.letter_model()
    assert int(digit.predict_proba(_render_glyph("3"))[0].argmax()) == 3
    assert int(letter.predict_proba(_render_glyph("B"))[0].argmax()) == 1


def test_read_cells_splits_two_digits() -> None:
    """两位数的单元格要切成两个字符再拼回来。"""

    page, _ = make_page(VALUES, LETTERS)
    gray = scan_image.to_gray(page)
    located = scan_image.locate_page(gray)
    results = scan_ocr.read_cells(gray, located["scoreCells"], "digit")
    assert [item["text"] for item in results] == list(VALUES)


def test_sum_check_flags_mismatch() -> None:
    """求和校验：对得上才 sumOk。"""

    ok = scan_ocr.check_scores({"choice": 38, "drawing": 15, "analysis": 8, "calc": 28, "total": 89})
    assert ok["sumOk"] is True
    bad = scan_ocr.check_scores({"choice": 38, "drawing": 15, "analysis": 8, "calc": 28, "total": 90})
    assert bad["sumOk"] is False
    assert "sum_mismatch" in bad["issues"]


# ================================================================== #
# @Description: 选择题自动评分                                        #
# ================================================================== #
def test_answer_key_normalization() -> None:
    """答案串只认 A~D：空格、题号、换行都忽略；其他字母单独提示。"""

    normalized = scan_grade.normalize_key("1.B 2.B, 3.D\n4.a5.C")
    assert normalized["answers"] == "BBDAC"
    assert normalized["given"] == 5
    assert normalized["complete"] is False
    stray = scan_grade.normalize_key("B!E1.C")
    assert stray["answers"] == "BC" and stray["stray"] == ["E"]
    full = scan_grade.normalize_key(LETTERS + "ABCD")
    assert len(full["answers"]) == const.SCAN_ANSWER_COUNT
    assert full["complete"] is True


def test_grading_splits_correct_wrong_blank_unsure() -> None:
    """对 / 错 / 空 / 未判（E~Z）四种情况各走各的，未判不计分。"""

    items = [
        {"no": 1, "letter": "A"},
        {"no": 2, "letter": "B"},
        {"no": 3, "letter": "C"},
        {"no": 4, "letter": ""},
        {"no": 5, "letter": "E"},
    ]
    result = scan_grade.grade({"items": items}, "ABDAD", 2)
    assert result["correct"] == [1, 2]
    assert result["wrong"] == [3]
    assert result["blank"] == [4]
    assert result["unsure"] == [5]
    assert result["score"] == 4  # 只有 1、2 题对
    assert result["maxScore"] == 10


def test_grade_conflict_and_effective_value() -> None:
    """答案分优先：手写分只做对比，冲突要标出来。"""

    page = {
        "scores": {"choice": {"value": 38, "blank": False}, "drawing": {"value": 15, "blank": False},
                   "analysis": {"value": 8, "blank": False}, "calc": {"value": 28, "blank": False},
                   "total": {"value": 89, "blank": False}},
        "answers": {"items": [{"no": i, "letter": "B"} for i in range(1, 21)]},
    }
    scan_grade.apply(page, {"answers": "B" * 20, "points": 2})
    assert page["grade"]["score"] == 40
    assert page["grade"]["conflict"] is True
    assert page["grade"]["handwritten"] == 38
    assert page["check"]["sum"] == 40 + 15 + 8 + 28
    assert page["check"]["sumOk"] is False
    assert const.SCAN_CONFLICT_ISSUE in scan_grade.issues_of(page)

    scan_grade.apply(page, None)
    assert page["grade"] is None
    assert page["check"]["sumOk"] is True


def test_set_answer_key_regrades_existing(api, tmp_path: Path, wait_job) -> None:
    """先识别、后填答案：不用重新识别也能立刻判出分数。"""

    import_files(api, save_page(tmp_path, "2026M1_008_2023010108.png"))
    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])

    state = api.tool_call("exam_scores", "state")["data"]
    assert state["batch"]["pages"][0]["grade"] is None

    result = api.tool_call(
        "exam_scores", "set_answer_key", {"answers": LETTERS, "points": 2}
    )
    assert result["ok"] is True, result
    assert result["data"]["keyInfo"]["complete"] is True
    page = result["data"]["batch"]["pages"][0]
    assert page["grade"]["score"] == 40
    assert page["grade"]["wrong"] == []
    assert page["grade"]["conflict"] is True  # 手写 38 ≠ 答案 40
    assert page["check"]["sum"] == 40 + 15 + 8 + 28

    cleared = api.tool_call("exam_scores", "clear_answer_key")
    assert cleared["ok"] is True
    assert cleared["data"]["batch"]["pages"][0]["grade"] is None
    assert cleared["data"]["batch"]["pages"][0]["check"]["sumOk"] is True


def test_set_answer_key_validates(api, tmp_path: Path) -> None:
    """没有批次、没有字母、分值越界都要报错。"""

    empty = api.tool_call("exam_scores", "set_answer_key", {"answers": "ABC"})
    assert empty["ok"] is False and empty["error"]["code"] == "NO_BATCH"

    import_files(api, save_page(tmp_path, "2026M1_009_2023010109.png"))
    no_letters = api.tool_call("exam_scores", "set_answer_key", {"answers": "1. 2. 3."})
    assert no_letters["ok"] is False and no_letters["error"]["code"] == "INVALID_INPUT"

    too_many = api.tool_call(
        "exam_scores", "set_answer_key", {"answers": "ABC", "points": 99}
    )
    assert too_many["ok"] is False


# ================================================================== #
# @Description: 工具动作                                             #
# ================================================================== #
def test_import_and_recognize(api, tmp_path: Path, wait_job) -> None:
    """上传 → 识别：分数、答案、定位框都进批次。"""

    source = save_page(tmp_path, "2026M1_001_2023010101.png")
    state = import_files(api, source)
    assert len(state["batch"]["pages"]) == 1
    page = state["batch"]["pages"][0]
    assert page["sid"] == "2023010101"
    assert page["status"] == const.SCAN_STATUS_PENDING
    assert page["image"].startswith("resources/scan_pages/")
    assert state["batch"]["title"] == "第一次随堂测试"

    started = api.tool_call("exam_scores", "start_recognize")
    assert started["ok"] is True, started
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot

    state = api.tool_call("exam_scores", "state")["data"]
    page = state["batch"]["pages"][0]
    assert page["status"] == const.SCAN_STATUS_RECOGNIZED
    assert [page["scores"][key]["value"] for key in const.SCAN_SCORE_KEYS] == [38, 15, 8, 28, 89]
    assert page["check"]["sumOk"] is True
    assert page["answers"]["string"] == LETTERS
    assert len(page["locate"]["scoreCells"]) == 5
    assert len(page["locate"]["answerCells"]) == 20
    assert state["totals"]["recognized"] == 1


def test_page_update_edits_and_confirms(api, tmp_path: Path, wait_job) -> None:
    """老师改分、改答案、改学号后确认。"""

    source = save_page(tmp_path, "2026M1_002_2023010102.png")
    import_files(api, source)
    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])

    page_id = api.tool_call("exam_scores", "state")["data"]["batch"]["pages"][0]["id"]
    updated = review(
        api,
        page_id,
        sid="2023010199",
        name="张三",
        scores={"total": 90},
        answers="BBBBCCCCDDDDAAAABBBB",
        note="第 3 题涂改",
        status=const.SCAN_STATUS_CONFIRMED,
    )
    assert updated["ok"] is True, updated
    page = updated["data"]["batch"]["pages"][0]
    assert page["sid"] == "2023010199"
    assert page["name"] == "张三"
    assert page["scores"]["total"]["value"] == 90
    assert page["check"]["sumOk"] is False
    assert page["answers"]["string"] == "BBBBCCCCDDDDAAAABBBB"
    assert page["status"] == const.SCAN_STATUS_CONFIRMED
    assert updated["data"]["totals"]["confirmed"] == 1


def test_page_update_rejects_out_of_range(api, tmp_path: Path) -> None:
    """分数超出范围要报错，不能静默写进去。"""

    state = import_files(api, save_page(tmp_path, "2026M1_003_2023010103.png"))
    page_id = state["batch"]["pages"][0]["id"]
    result = review(api, page_id, scores={"choice": 41})
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_INPUT"


def test_export_writes_excel(api, tmp_path: Path, wait_job) -> None:
    """导出 Excel：明细 / 答题卡 / 汇总 三张表。"""

    import_files(api, save_page(tmp_path, "2026M1_004_2023010104.png"))
    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])

    started = api.tool_call(
        "exam_scores", "start_export", {"filename": "成绩导出", "overwrite": True}
    )
    assert started["ok"] is True, started
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot
    result = snapshot["result"]
    assert result["name"] == "成绩导出.xlsx"

    from openpyxl import load_workbook

    target = tmp_path / result["path"]
    assert target.is_file()
    workbook = load_workbook(target)
    try:
        assert workbook.sheetnames == ["明细", "答题卡", "汇总"]
        sheet = workbook["明细"]
        assert [cell.value for cell in sheet[1]][:3] == ["序号", "学号", "姓名"]
        assert str(sheet.cell(2, 2).value) == "2023010104"
        assert sheet.cell(2, 8).value == 89
        assert workbook["答题卡"].cell(2, 3).value == "A"
        assert workbook["汇总"].cell(1, 1).value == "指标"
    finally:
        workbook.close()


def test_page_update_keeps_answer_positions(api, tmp_path: Path) -> None:
    """答案串里的空位要保留：B-D 不能变成 BD。"""

    state = import_files(api, save_page(tmp_path, "2026M1_006_2023010106.png"))
    page_id = state["batch"]["pages"][0]["id"]
    updated = review(api, page_id, answers="B-D")
    assert updated["ok"] is True, updated
    page = updated["data"]["batch"]["pages"][0]
    letters = [item["letter"] for item in page["answers"]["items"]]
    assert letters[0] == "B"
    assert letters[1] == ""
    assert letters[2] == "D"
    assert page["answers"]["string"].startswith("B-D")


def test_overlay_rects_are_normalized(api, tmp_path: Path, wait_job) -> None:
    """定位框必须是 0~1 的相对坐标，前端才能按图片尺寸缩放。"""

    import_files(api, save_page(tmp_path, "2026M1_007_2023010107.png"))
    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])
    state = api.tool_call("exam_scores", "state")["data"]
    locate = state["batch"]["pages"][0]["locate"]
    rects = list(locate["scoreCells"]) + [locate["score"]]
    for rect in rects:
        assert rect, locate
        assert 0.0 <= rect["x"] < 1.0 and 0.0 <= rect["y"] < 1.0
        assert 0.0 < rect["w"] <= 1.0 and 0.0 < rect["h"] <= 1.0
        assert rect["x"] + rect["w"] <= 1.0001
        assert rect["y"] + rect["h"] <= 1.0001


def test_export_includes_grading_columns(api, tmp_path: Path, wait_job) -> None:
    """有答案键时：明细写答案分/手写分/错题数，答题卡多一行标准答案。"""

    state = import_files(api, save_page(tmp_path, "2026M1_010_2023010110.png"))
    page_id = state["batch"]["pages"][0]["id"]
    # 答案故意把第 3、7 题改掉 → 18 对 2 错，答案分 36（手写分是 38）
    chars = list(LETTERS)
    for index in (2, 6):
        chars[index] = "A" if chars[index] != "A" else "B"
    wrong_key = "".join(chars)
    api.tool_call("exam_scores", "set_answer_key", {"answers": wrong_key, "points": 2})

    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])
    api.tool_call("exam_scores", "page_update", {"id": page_id, "sid": "2023010110"})

    started = api.tool_call(
        "exam_scores", "start_export", {"filename": "带评分", "overwrite": True}
    )
    snapshot = wait_job(api, started["data"]["jobId"])
    assert snapshot["status"] == "done", snapshot

    from openpyxl import load_workbook

    book = load_workbook(tmp_path / snapshot["result"]["path"])
    try:
        detail = book["明细"]
        header = [cell.value for cell in detail[1]]
        assert "单选(手写)" in header and "错题数" in header
        assert detail.cell(2, 4).value == 36  # 答案分：18 对 × 2
        assert detail.cell(2, 9).value == 38  # 手写分
        assert detail.cell(2, 10).value == 2  # 错题数

        answers = book["答题卡"]
        assert answers.cell(2, 1).value == "标准答案"
        assert answers.cell(2, 3).value == "A"
        assert answers.cell(3, 3).value == "A"

        summary = {row[0].value: row[1].value for row in book["汇总"].iter_rows(min_row=2, max_col=2)}
        assert summary["单选(答案)均分"] == 36
        assert summary["错题总数"] == 2
    finally:
        book.close()


def test_blank_page_is_recognized_as_blank(api, tmp_path: Path, wait_job) -> None:
    """空白卷：识别成功、不报错，分数记成空白（不是 0 分）。"""

    source = save_page(tmp_path, "blank_001_2023010105.png", ("", "", "", "", ""), "-" * 20)
    import_files(api, source)
    started = api.tool_call("exam_scores", "start_recognize")
    wait_job(api, started["data"]["jobId"])
    state = api.tool_call("exam_scores", "state")["data"]
    page = state["batch"]["pages"][0]
    assert page["status"] == const.SCAN_STATUS_RECOGNIZED
    assert all(page["scores"][key]["blank"] for key in const.SCAN_SCORE_KEYS)
    assert state["totals"]["scored"] == 0


def test_clear_batch_keeps_images(api, tmp_path: Path, wait_job) -> None:
    """清空批次：记录清掉，扫描件原图仍留在 resources 里。"""

    source = save_page(tmp_path, "2026M1_005_2023010106.png")
    state = import_files(api, source)
    image = state["batch"]["pages"][0]["image"]
    cleared = api.tool_call("exam_scores", "batch_clear")
    assert cleared["ok"] is True
    assert cleared["data"]["batch"]["pages"] == []
    assert (tmp_path / image).is_file()


pytestmark = pytest.mark.skipif(
    not Path(FONT_PATH).exists(), reason="需要 Windows 自带 Arial 字体"
)
