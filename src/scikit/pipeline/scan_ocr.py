# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 扫描页识别流水线：定位 → 切格 → 预处理 → 切字符 → CNN  #
# ================================================================== #
# 这一层不读设置、不写文件、不 import webview：所有 I/O 由 tools/exam_scores 注入。
#
# 单元格预处理（与训练时一致，见 pipeline/cnn.py 顶部说明）：
#   1. 灰度裁剪 → 局部二值化（只留深色墨迹，抹掉表格线的浅灰）
#   2. 去残余表格线（按行/列墨迹占比判定，只去贴边的线）
#   3. 竖向投影切字符（1~2 位数字 / 1 个大写字母）
#   4. 逐字符：比格外的大块（涂改/邻格溢出）删掉 → 按外接框等比缩放到 20×20
#      → 居中放进 28×28 画布 → /255
#   5. 送 CNN 取概率；低置信度不猜，原样返回由老师改。

from __future__ import annotations

import numpy as np
from PIL import Image

from scikit import const
from scikit.pipeline import cnn, scan_image


# ================================================================== #
# @Description: 二值化                                                #
# ================================================================== #
def crop(gray: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    """按 (x0, y0, x1, y1) 裁剪，越界自动收进图内。"""

    height, width = gray.shape[:2]
    x0, y0, x1, y1 = box
    x0 = max(0, min(width - 1, int(x0)))
    y0 = max(0, min(height - 1, int(y0)))
    x1 = max(x0 + 1, min(width, int(x1)))
    y1 = max(y0 + 1, min(height, int(y1)))
    return gray[y0:y1, x0:x1]


def cell_ink(cell: np.ndarray) -> np.ndarray:
    """
    单元格二值化：返回 bool 图，True = 墨迹。

    手写笔是深蓝/黑，格子框线是 0.75 pt 的浅灰（扫描后约 150~200），
    所以用“比格内中位数暗 60”的局部阈值，再叠一个全局上限，白纸不会被当成墨。
    """

    if cell.size == 0:
        return np.zeros((1, 1), dtype=bool)
    background = float(np.median(cell))
    limit = min(background - 60.0, 190.0)
    limit = max(limit, 40.0)
    return cell <= limit


def strip_lines(mask: np.ndarray) -> np.ndarray:
    """
    去掉贴边的表格线（切格已经内缩 8%，按理不该有；扫描歪了会残留）。

    只对“墨迹占比 > 85% 且贴着边”的行/列动手，避免误删长横笔画。
    """

    out = mask.copy()
    height, width = out.shape
    if height == 0 or width == 0:
        return out
    row_ratio = out.sum(axis=1) / float(width)
    col_ratio = out.sum(axis=0) / float(height)
    for index, ratio in enumerate(row_ratio):
        if ratio > 0.85 and index in (0, 1, height - 2, height - 1):
            out[index, :] = False
    for index, ratio in enumerate(col_ratio):
        if ratio > 0.85 and index in (0, 1, width - 2, width - 1):
            out[:, index] = False
    return out


# ================================================================== #
# @Description: 字符切分                                              #
# ================================================================== #
def segment(mask: np.ndarray) -> list[dict]:
    """
    竖向投影切字符，返回从左到右的字符块（含二值子图与 bbox）。

    间隔阈值按格宽取 1.2%，太小会把一位数字劈开，太大两个数字粘一起。
    """

    if mask.size == 0 or not mask.any():
        return []
    height, width = mask.shape
    gap = max(2, int(round(width * const.SCAN_GLYPH_GAP_RATIO)))
    projection = mask.sum(axis=0)
    runs: list[tuple[int, int]] = []
    start = None
    blank = 0
    for x in range(width):
        if projection[x] > 0:
            if start is None:
                start = x
            blank = 0
        elif start is not None:
            blank += 1
            if blank >= gap:
                runs.append((start, x - blank))
                start = None
                blank = 0
    if start is not None:
        runs.append((start, width - 1))

    min_height = max(6, int(height * const.SCAN_GLYPH_MIN_HEIGHT))
    pieces: list[dict] = []
    for x0, x1 in runs:
        block = mask[:, x0:x1 + 1]
        rows = np.nonzero(block.any(axis=1))[0]
        if rows.size < min_height:
            continue
        y0, y1 = int(rows.min()), int(rows.max())
        pieces.append(
            {
                "x": int(x0),
                "y": y0,
                "w": int(x1 - x0 + 1),
                "h": int(y1 - y0 + 1),
                "area": int(block.sum()),
            }
        )
    # 合并“被切碎”的块：手写 4/1 之类常被分成两截，间隔很小
    merged: list[dict] = []
    for piece in pieces:
        if merged:
            last = merged[-1]
            gap_px = piece["x"] - (last["x"] + last["w"])
            if gap_px <= max(2, gap // 2) and max(piece["h"], last["h"]) < height * 0.9:
                x0 = min(last["x"], piece["x"])
                x1 = max(last["x"] + last["w"], piece["x"] + piece["w"])
                y0 = min(last["y"], piece["y"])
                y1 = max(last["y"] + last["h"], piece["y"] + piece["h"])
                merged[-1] = {
                    "x": x0,
                    "y": y0,
                    "w": x1 - x0,
                    "h": y1 - y0,
                    "area": last["area"] + piece["area"],
                }
                continue
        merged.append(dict(piece))
    return merged


def split_touching(mask: np.ndarray, pieces: list[dict], depth: int = 2) -> list[dict]:
    """
    劈开“两个数字写得太近、投影上没有零间隙”的块。

    判据是宽度异常（宽度 > 1.15 倍高度）且中间存在明显低谷；
    `0`、`4` 这类本身较宽的单字中间墨迹是连续的，低谷不够深，不会被劈开。
    """

    result: list[dict] = []
    for piece in pieces:
        result.extend(_split_one(mask, piece, depth))
    return result


def _split_one(mask: np.ndarray, piece: dict, depth: int) -> list[dict]:
    """递归劈一次块；不够宽就原样返回。"""

    if depth <= 0 or piece["w"] <= 1.15 * piece["h"] or piece["w"] < 12:
        return [piece]
    y0, y1 = piece["y"], piece["y"] + piece["h"]
    x0, x1 = piece["x"], piece["x"] + piece["w"]
    projection = mask[y0:y1, x0:x1].sum(axis=0).astype(np.float64)
    if projection.size < 8:
        return [piece]
    low, high = int(projection.size * 0.3), int(projection.size * 0.7)
    if high - low < 4:
        return [piece]
    window = projection[low:high + 1]
    cut = low + int(np.argmin(window))
    # 谷必须明显低于两侧（低于峰值的 30%）才动手，避免把单个宽字劈成两半
    if float(window.min()) > 0.30 * float(max(window.max(), 1.0)):
        return [piece]
    left = _piece_from(mask, x0, x0 + cut, y0, y1)
    right = _piece_from(mask, x0 + cut + 1, x1, y0, y1)
    pieces: list[dict] = []
    for part in (left, right):
        if part is not None:
            pieces.extend(_split_one(mask, part, depth - 1))
    return pieces or [piece]


def _piece_from(mask: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> dict | None:
    """在一个列区间里重新求 bbox（劈开后的左右两半各算各的）。"""

    if x1 <= x0:
        return None
    block = mask[y0:y1, x0:x1]
    rows = np.nonzero(block.any(axis=1))[0]
    cols = np.nonzero(block.any(axis=0))[0]
    if rows.size == 0 or cols.size == 0:
        return None
    return {
        "x": int(x0 + cols.min()),
        "y": int(y0 + rows.min()),
        "w": int(cols.max() - cols.min() + 1),
        "h": int(rows.max() - rows.min() + 1),
        "area": int(block.sum()),
    }


def clean_piece(mask: np.ndarray, piece: dict) -> np.ndarray:
    """
    取出单个字符的二值图，并删掉“比它本身大得多的连通域”。

    典型场景：上学期涂改的分数还在格子里、隔壁的字迹溢出到本格。
    """

    block = np.zeros_like(mask)
    block[piece["y"]:piece["y"] + piece["h"], piece["x"]:piece["x"] + piece["w"]] = mask[
        piece["y"]:piece["y"] + piece["h"], piece["x"]:piece["x"] + piece["w"]
    ]
    parts = scan_image.components(block, min_area=const.SCAN_GLYPH_MIN_AREA)
    if len(parts) <= 1:
        return block
    # 只保留“和最大块尺寸相近”的零件：手写 `i` 的点、断开的一笔要留下，
    # 但贴边的大段框线、邻格溢出、深色涂改要大块地删掉。
    biggest = max(parts, key=lambda item: item["area"])
    keep = np.zeros_like(block)
    for part in parts:
        if part["area"] < const.SCAN_GLYPH_MIN_AREA:
            continue
        much_taller = part["h"] > biggest["h"] * 1.6
        much_wider = part["w"] > biggest["w"] * 1.6
        if (much_taller or much_wider) and part["area"] < 0.6 * biggest["area"]:
            continue
        keep[part["y"]:part["y"] + part["h"], part["x"]:part["x"] + part["w"]] |= block[
            part["y"]:part["y"] + part["h"], part["x"]:part["x"] + part["w"]
        ]
    return keep


def normalize_glyph(mask: np.ndarray) -> np.ndarray:
    """
    把字符二值图做成 CNN 输入：(28, 28) float32，0~1，前景亮。

    与 MNIST/EMNIST 一致的“按外接框等比缩放到 20×20、居中、四周留 4px”。
    """

    canvas = const.SCAN_GLYPH_CANVAS
    box = const.SCAN_GLYPH_BOX
    out = np.zeros((canvas, canvas), dtype=np.float32)
    rows = np.nonzero(mask.any(axis=1))[0]
    cols = np.nonzero(mask.any(axis=0))[0]
    if rows.size == 0 or cols.size == 0:
        return out
    glyph = mask[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    height, width = glyph.shape
    scale = box / float(max(height, width))
    new_h = max(1, int(round(height * scale)))
    new_w = max(1, int(round(width * scale)))
    # 用双线性插值而不是最近邻：扫描件笔画只有 3~5 px，最近邻会把细笔画抽断，
    # MNIST/EMNIST 本身是抗锯齿的灰度图，缩放也要保留灰度边缘。
    scaled = Image.fromarray(glyph.astype(np.uint8) * 255).resize(
        (new_w, new_h), Image.Resampling.BILINEAR
    )
    resized = np.asarray(scaled, dtype=np.float32) / 255.0
    top = (canvas - new_h) // 2
    left = (canvas - new_w) // 2
    out[top:top + new_h, left:left + new_w] = resized
    return out


# ================================================================== #
# @Description: 一格一格的推理                                        #
# ================================================================== #
class CellReader:
    """
    单元格识别器：数字模型 / 字母模型各持一份，批量推理。

    read() 是同步接口（每格一次），适合单页调试；
    整批识别请用 read_cells()，它把整页的字符攒起来一次前向。
    """

    def __init__(self, digits: cnn.ConvClassifier | None = None, letters: cnn.ConvClassifier | None = None):
        self._digits = digits
        self._letters = letters

    @property
    def digits(self) -> cnn.ConvClassifier:
        """数字模型（懒加载，避免启动时读 1 MB 权重）。"""

        if self._digits is None:
            self._digits = cnn.digit_model()
        return self._digits

    @property
    def letters(self) -> cnn.ConvClassifier:
        """字母模型（懒加载）。"""

        if self._letters is None:
            self._letters = cnn.letter_model()
        return self._letters

    # ------ 提取 ------ #
    def glyphs(self, cell: np.ndarray, kind: str = "digit") -> list[np.ndarray]:
        """把一格切成若干 28×28 输入（可能 0 个 = 空白）。"""

        mask = strip_lines(cell_ink(cell))
        if mask.size == 0:
            return []
        ink = float(mask.sum()) / float(mask.size)
        if ink < const.SCAN_INK_MIN_RATIO:
            return []
        pieces = segment(mask)
        if kind == "digit":
            pieces = split_touching(mask, pieces)
        return [normalize_glyph(clean_piece(mask, piece)) for piece in pieces]

    # ------ 识别 ------ #
    def read(self, cell: np.ndarray, kind: str) -> dict:
        """识别一格：返回 {"text", "conf", "issues", "glyphs"}。"""

        inputs = self.glyphs(cell, kind)
        if not inputs:
            return {"text": "", "conf": 1.0, "issues": [], "glyphs": 0}
        model = self.digits if kind == "digit" else self.letters
        texts, confs = model.predict(np.stack(inputs))
        arts = "".join(texts)
        conf = float(np.min(confs))
        issues: list[str] = []
        limit = const.SCAN_MAX_SCORE_DIGITS if kind == "digit" else 1
        if len(texts) > limit:
            issues.append("segment_unsure")
        return {"text": arts, "conf": conf, "issues": issues, "glyphs": len(texts)}


def read_cells(
    gray: np.ndarray,
    boxes: list[tuple[int, int, int, int] | list[int]],
    kind: str,
    reader: CellReader | None = None,
) -> list[dict]:
    """
    批量识别一组格子。

    返回与 boxes 等长的列表，每项 {"text", "conf", "issues", "glyphs"}。
    所有字符攒在一起做一次前向：97 份卷 × 25 格 ≈ 2400 格，逐格推理会慢到不可接受。
    """

    reader = reader or CellReader()
    model = reader.digits if kind == "digit" else reader.letters
    limit = const.SCAN_MAX_SCORE_DIGITS if kind == "digit" else 1

    per_cell: list[list[np.ndarray]] = []
    flat: list[np.ndarray] = []
    for box in boxes:
        inputs = reader.glyphs(crop(gray, tuple(int(value) for value in box)), kind)
        per_cell.append(inputs)
        flat.extend(inputs)

    if flat:
        texts, confs = model.predict(np.stack(flat))
    else:
        texts, confs = [], np.zeros(0, dtype=np.float64)

    results: list[dict] = []
    position = 0
    for inputs in per_cell:
        count = len(inputs)
        if count == 0:
            results.append({"text": "", "conf": 1.0, "issues": [], "glyphs": 0})
            continue
        chunk = texts[position:position + count]
        chunk_conf = confs[position:position + count]
        position += count
        issues: list[str] = []
        if count > limit:
            issues.append("segment_unsure")
        results.append(
            {
                "text": "".join(chunk),
                "conf": float(np.min(chunk_conf)),
                "issues": issues,
                "glyphs": count,
            }
        )
    return results


# ================================================================== #
# @Description: 后处理与校验                                          #
# ================================================================== #
def clean_digits(text: str) -> int | None:
    """把识别出的字符串转成整数：只保留数字，超过 2 位算无效。"""

    digits = "".join(char for char in str(text or "") if char.isdigit())
    if not digits:
        return None
    if len(digits) > const.SCAN_MAX_SCORE_DIGITS:
        return None
    return int(digits)


def clean_letter(text: str) -> str:
    """把识别出的字母规整成单个大写字母；不在 A~D 之外也能保存（由老师判断）。"""

    letters = [char.upper() for char in str(text or "") if char.isalpha()]
    return letters[0] if letters else ""


def score_issues(key: str, value: int | None, conf: float, threshold: float) -> list[str]:
    """单格的校验：范围 + 置信度。"""

    issues: list[str] = []
    if value is None:
        return issues
    low, high = const.SCAN_SCORE_RANGES.get(key, (0, 100))
    if value < low or value > high:
        issues.append("range_error")
    if conf < threshold:
        issues.append(const.SCAN_LOW_CONF_ISSUE)
    return issues


def check_scores(scores: dict) -> dict:
    """
    整卷校验（方案 5.7）：前 5 格之和是否等于总分。

    scores: {"choice": 38, ..., "total": 89}（None = 空白，按 0 计）
    """

    issues: list[str] = []
    parts = [scores.get(key) or 0 for key in const.SCAN_CHECK_KEYS]
    total = scores.get("total")
    sum_ok = total is not None and int(sum(parts)) == int(total)
    if total is not None and not sum_ok:
        issues.append("sum_mismatch")
    return {"sumOk": bool(sum_ok), "sum": int(sum(parts)), "issues": issues}
