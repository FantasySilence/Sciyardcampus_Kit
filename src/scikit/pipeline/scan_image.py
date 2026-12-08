# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 扫描件定位：二值化、倾斜校正、定位条、表格矩形、切格    #
# ================================================================== #
# 只依赖 numpy + Pillow（项目不加 OpenCV 依赖），算法与《扫描识别方案》一致：
#   灰度 → Otsu 二值化 → 找“纯黑实心块”（定位条）→ 判方向 → 倾斜校正
#   → 由两条定位条推表格矩形 → 按列宽/行高比例切格。
#
# 为什么用“实心块”而不是连通域面积：得分表左右各一条 5.5/4.5 mm 宽的纯黑条，
# 只有它能在 k×k 邻域内全黑；正文笔画（0.3 mm）和表格线（0.26 mm）都过不了这一关，
# 所以用积分图做“全黑窗口”检测又快又稳，不依赖 OpenCV。
#
# 几何规格来自试卷端（方案 3.2 / 3.4 / 5.3 / 5.9），单位 mm：
#   左条 5.5 宽、右条 4.5 宽、白缝 0.8、得分表高 16.7、答题卡高 31.4；
#   内容区宽 15.6 cm。比例写死在 const.SCAN_GEOMETRY 里，改试卷端要同步改。

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image

from scikit import const

# 一条定位条在“工作图”上的最小高度（像素）；小图也够用，大图自然更大
MIN_BAR_HEIGHT = 24
# 定位条识别时允许的最小长宽比（16.7 / 5.5 ≈ 3.0，倾斜后略小）
MIN_BAR_ASPECT = 2.0
# 连通域至少保留的面积（工作图像素）
MIN_BLOB_AREA = 24


# ================================================================== #
# @Description: 基础图像操作                                          #
# ================================================================== #
def to_gray(image) -> np.ndarray:
    """PIL 图转 8 位灰度数组（uint8，0=黑，255=白）。"""

    return np.asarray(image.convert("L"), dtype=np.uint8)


def load_gray(path: str | Path) -> np.ndarray:
    """读取图片并转 8 位灰度（uint8，0=黑，255=白）。"""

    with Image.open(path) as image:
        return to_gray(image)


def work_copy(gray: np.ndarray, max_side: int = const.SCAN_WORK_MAX_SIDE) -> tuple[np.ndarray, float]:
    """
    生成缩放后的工作图，返回 (工作图, 缩放比)。

    缩放比 = 工作图宽 / 原图宽；定位与倾斜都在工作图上算，切格坐标再乘回去。
    """

    height, width = gray.shape[:2]
    longest = max(height, width)
    if longest <= max_side:
        return gray, 1.0
    scale = max_side / float(longest)
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    resized = Image.fromarray(gray).resize(size, Image.Resampling.BILINEAR)
    return np.asarray(resized, dtype=np.uint8), scale


def otsu(gray: np.ndarray) -> int:
    """大津阈值：返回把纸（亮）和墨（暗）分开的阈值。"""

    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total <= 0:
        return 127
    levels = np.arange(256, dtype=np.float64)
    weight_bg = np.cumsum(hist)
    weight_fg = total - weight_bg
    mean_bg = np.cumsum(hist * levels) / np.maximum(weight_bg, 1.0)
    mean_fg = (np.sum(hist * levels) - np.cumsum(hist * levels)) / np.maximum(weight_fg, 1.0)
    between = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
    between[~np.isfinite(between)] = 0.0
    return int(np.argmax(between))


def binarize(gray: np.ndarray, threshold: int | None = None) -> np.ndarray:
    """二值化：返回 bool 图，True = 墨（比阈值暗）。"""

    limit = otsu(gray) if threshold is None else int(threshold)
    return gray <= limit


def integral(mask: np.ndarray) -> np.ndarray:
    """积分图（多一行一列 0，方便取任意矩形和）。"""

    data = np.zeros((mask.shape[0] + 1, mask.shape[1] + 1), dtype=np.int32)
    data[1:, 1:] = np.cumsum(np.cumsum(mask.astype(np.int32), axis=0), axis=1)
    return data


def box_sums(data: np.ndarray, size: int) -> np.ndarray:
    """积分图上的 size×size 窗口和，返回 (H-size+1, W-size+1)。"""

    return data[size:, size:] - data[:-size, size:] - data[size:, :-size] + data[:-size, :-size]


def solid_mask(mask: np.ndarray, size: int, ratio: float = const.SCAN_CORE_MIN_RATIO) -> np.ndarray:
    """
    找出 size×size 邻域内几乎全黑的像素（定位条的“实心核”）。

    只对外扩 size//2：条的边缘只被窗口覆盖一部分，不按核心算，
    这样核心 bbox 就是条的真实 bbox（倾斜时也不偏）。
    """

    if size <= 0 or mask.shape[0] < size or mask.shape[1] < size:
        return np.zeros_like(mask)
    sums = box_sums(integral(mask), size)
    core = sums >= int(size * size * ratio)
    padded = np.zeros_like(mask)
    offset = size // 2
    padded[offset:offset + core.shape[0], offset:offset + core.shape[1]] = core
    return padded


def components(mask: np.ndarray, min_area: int = 1) -> list[dict]:
    """
    连通域（8 邻域）；用行程编码 + 并查集实现，稀疏图很快，斜条也不会卡成百万次循环。

    返回每项的 bbox、面积，以及若干行列“行程”（refine 阶段拼回整条时要用）。
    """

    height, width = mask.shape[:2]
    found: list[dict] = []
    if height == 0 or width == 0 or not mask.any():
        return found

    runs: list[tuple[int, int, int]] = []  # (y, x_start, x_end) 半开区间
    for y in range(height):
        row = mask[y]
        if not row.any():
            continue
        padded = np.concatenate(([False], row, [False]))
        edges = np.flatnonzero(padded[1:] != padded[:-1])
        for index in range(0, edges.size, 2):
            runs.append((y, int(edges[index]), int(edges[index + 1])))
    if not runs:
        return found

    parent = list(range(len(runs)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a: int, b: int) -> None:
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[max(root_a, root_b)] = min(root_a, root_b)

    row_runs: dict[int, list[int]] = {}
    for index, (y, _, _) in enumerate(runs):
        row_runs.setdefault(y, []).append(index)
    for y, indexes in row_runs.items():
        for other in (y + 1,):
            next_indexes = row_runs.get(other)
            if not next_indexes:
                continue
            i = j = 0
            while i < len(indexes) and j < len(next_indexes):
                _, a0, a1 = runs[indexes[i]]
                _, b0, b1 = runs[next_indexes[j]]
                if a0 < b1 + 1 and b0 < a1 + 1:  # 8 邻域：允许 ±1 的列间隙
                    union(indexes[i], next_indexes[j])
                if a1 < b1:
                    i += 1
                else:
                    j += 1

    groups: dict[int, list[int]] = {}
    for index in range(len(runs)):
        groups.setdefault(find(index), []).append(index)

    for members in groups.values():
        area = 0
        x_min = width
        x_max = -1
        y_min = height
        y_max = -1
        keep: list[tuple[int, int, int]] = []
        for index in members:
            y, x0, x1 = runs[index]
            area += x1 - x0
            x_min = min(x_min, x0)
            x_max = max(x_max, x1)
            y_min = min(y_min, y)
            y_max = max(y_max, y)
            keep.append(runs[index])
        if area >= min_area:
            found.append(
                {
                    "area": int(area),
                    "x": int(x_min),
                    "y": int(y_min),
                    "w": int(x_max - x_min),
                    "h": int(y_max - y_min + 1),
                    "runs": keep,
                }
            )
    return found


# ================================================================== #
# @Description: 倾斜校正                                              #
# ================================================================== #
def _rotate(gray: np.ndarray, angle: float) -> np.ndarray:
    """旋转整图（正向 = 逆时针），空白补白。"""

    if abs(angle) < 1e-6:
        return gray
    rotated = Image.fromarray(gray).rotate(
        angle, resample=Image.Resampling.BILINEAR, expand=False, fillcolor=255
    )
    return np.asarray(rotated, dtype=np.uint8)


def _resize_like(gray: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """把图缩放到指定 (h, w)（工作图与原图共用同一套坐标比例时用）。"""

    if gray.shape[:2] == shape:
        return gray
    image = Image.fromarray(gray).resize((shape[1], shape[0]), Image.Resampling.BILINEAR)
    return np.asarray(image, dtype=np.uint8)


def measure_skew(mask: np.ndarray, blob: dict) -> float | None:
    """
    用一条定位条的“每行墨迹重心”拟合倾斜角（度，逆时针为正）。

    返回 None 表示这条条太脏/太短，量不出来。
    """

    height, width = mask.shape[:2]
    x0 = max(0, blob["x"])
    x1 = min(width, blob["x"] + blob["w"])
    y0 = max(0, blob["y"])
    y1 = min(height, blob["y"] + blob["h"])
    if y1 - y0 < 8 or x1 - x0 < 2:
        return None
    band = mask[y0:y1, x0:x1]
    rows = np.nonzero(band.any(axis=1))[0]
    if rows.size < 8:
        return None
    # 两端容易受圆角/毛刺影响，只取中间 70% 的行
    low, high = int(rows.size * 0.15), int(rows.size * 0.85)
    rows = rows[low:high]
    if rows.size < 6:
        return None
    columns = np.arange(x1 - x0, dtype=np.float64)
    counts = band.sum(axis=1).astype(np.float64)
    xs = (band[rows] * columns).sum(axis=1) / np.maximum(counts[rows], 1.0)
    ys = rows.astype(np.float64) + y0
    ys_centered = ys - ys.mean()
    denominator = float((ys_centered**2).sum())
    if denominator <= 0:
        return None
    slope = float((ys_centered * (xs - xs.mean())).sum() / denominator)
    return math.degrees(math.atan(slope))


def detect_bars(mask: np.ndarray, core_size: int) -> list[dict]:
    """
    找出所有“定位条”候选。

    返回按面积降序的列表，每项 {x, y, w, h, area}（工作图坐标）。
    """

    core = solid_mask(mask, core_size)
    blobs = components(core, min_area=max(MIN_BLOB_AREA, core_size * core_size // 2))
    bars: list[dict] = []
    for blob in blobs:
        if blob["h"] < MIN_BAR_HEIGHT:
            continue
        if blob["h"] < MIN_BAR_ASPECT * blob["w"]:
            continue
        refined = _refine_bar(mask, blob, core_size)
        if refined is None:
            continue
        bars.append(refined)
    bars.sort(key=lambda item: -item["area"])
    return bars


def _refine_bar(mask: np.ndarray, core: dict, core_size: int) -> dict | None:
    """
    把“实心核”还原成整条：核心四周各少算了约 core_size/2。

    做法：从核心所在的行出发，向上/下逐行找“x 区间仍然重叠”的墨迹行程，
    一直扩展到断开为止。定位条与表格之间有 0.8 mm 白缝，扩展不会拐到表格线上；
    倾斜时 x 区间会跟着行平移，所以也跟得住。
    """

    margin = max(2, core_size // 2 + 1)
    height, width = mask.shape[:2]
    pad_x0 = max(0, core["x"] - margin)
    pad_y0 = max(0, core["y"] - margin)
    pad_x1 = min(width, core["x"] + core["w"] + margin)
    pad_y1 = min(height, core["y"] + core["h"] + margin)
    sub = mask[pad_y0:pad_y1, pad_x0:pad_x1]
    by_row: dict[int, list[tuple[int, int]]] = {}
    for y, x0, x1 in _runs_of(sub):
        by_row.setdefault(y, []).append((x0, x1))
    if not by_row:
        return None

    core_top = max(0, core["y"] - pad_y0)
    core_bottom = min(sub.shape[0] - 1, core["y"] + core["h"] - 1 - pad_y0)
    x_lo = core["x"] - pad_x0
    x_hi = core["x"] + core["w"] - pad_x0
    rows = [row for row in range(core_top, core_bottom + 1) if row in by_row]
    if not rows:
        return None

    top, bottom = rows[0], rows[-1]
    while bottom + 1 in by_row:
        hits = [pair for pair in by_row[bottom + 1] if pair[0] < x_hi and pair[1] > x_lo]
        if not hits:
            break
        for start, end in hits:
            x_lo = min(x_lo, start)
            x_hi = max(x_hi, end)
        bottom += 1
    while top - 1 in by_row:
        hits = [pair for pair in by_row[top - 1] if pair[0] < x_hi and pair[1] > x_lo]
        if not hits:
            break
        for start, end in hits:
            x_lo = min(x_lo, start)
            x_hi = max(x_hi, end)
        top -= 1

    area = sum(end - start for row in range(top, bottom + 1) for start, end in by_row.get(row, []))
    bar = {
        "x": int(pad_x0 + x_lo),
        "y": int(pad_y0 + top),
        "w": int(x_hi - x_lo),
        "h": int(bottom - top + 1),
        "area": int(area),
    }
    rigid = {
        "x": max(0, core["x"] - margin),
        "y": max(0, core["y"] - margin),
        "w": int(core["w"] + 2 * margin),
        "h": int(core["h"] + 2 * margin),
        "area": int(core["area"]),
    }
    # 与核心相比膨胀太多，说明把邻接的表格线/正文吞了，退回核心外扩
    if bar["h"] > 4 * rigid["h"] or bar["w"] > 4 * rigid["w"]:
        return rigid
    fill = bar["area"] / float(bar["w"] * bar["h"])
    if fill < const.SCAN_BAR_MIN_FILL:
        return None
    return bar


def _runs_of(mask: np.ndarray) -> list[tuple[int, int, int]]:
    """把 bool 图按行切成行程（y, x 起点, x 终点[开区间]）。"""

    height = mask.shape[0]
    runs: list[tuple[int, int, int]] = []
    for y in range(height):
        row = mask[y]
        if not row.any():
            continue
        padded = np.concatenate(([False], row, [False]))
        edges = np.flatnonzero(padded[1:] != padded[:-1])
        for index in range(0, edges.size, 2):
            runs.append((y, int(edges[index]), int(edges[index + 1])))
    return runs


def deskew(gray: np.ndarray, work: np.ndarray, bars: list[dict], core_size: int) -> tuple[np.ndarray, np.ndarray, float, bool]:
    """
    估计并校正倾斜，返回 (新原图, 新工作图, 校正角度, 是否校正成功)。

    倾斜校正不自乱阵脚：倾斜角大时“实心核”检测本身就不稳，所以两种角都真转一次，
    比较旋转后的核心高度是否回到不倾斜时的水平 —— 高度最大者即为解。
    """

    mask = binarize(work)
    measured = [measure_skew(mask, bar) for bar in bars[:4]]
    measured = [value for value in measured if value is not None]
    if not measured:
        return gray, work, 0.0, False
    estimate = float(np.median(measured))
    estimate = max(-const.SCAN_SKEW_MAX_DEGREE, min(const.SCAN_SKEW_MAX_DEGREE, estimate))
    if abs(estimate) < const.SCAN_SKEW_MIN_DEGREE:
        return gray, work, 0.0, True

    def best_height(value: float) -> tuple[float, int]:
        (left_height, left_count), (right_height, right_count) = best_height_in(value)
        return left_height + right_height, left_count + right_count

    def best_height_in(value: float) -> tuple[float, int]:
        """子图左右两半各取最实心的候选，再拼回“两条核心高度之和”。"""

        rotated = _rotate(work, value)
        rotated_mask = binarize(rotated)
        detected = detect_bars(rotated_mask, core_size)
        if not detected:
            return (0.0, 0), (0.0, 0)
        middle = rotated_mask.shape[1] / 2.0
        halves = []
        for part in (
            [bar for bar in detected if bar["x"] + bar["w"] / 2.0 < middle],
            [bar for bar in detected if bar["x"] + bar["w"] / 2.0 >= middle],
        ):
            if not part:
                halves.append((0.0, 0))
                continue
            solid = sorted(part, key=lambda bar: -bar["area"] / float(bar["w"] * bar["h"]))
            halves.append((float(solid[0]["h"]), len(part)))
        return halves[0], halves[1]

    candidates = _dedupe_angles((-estimate, estimate, 0.0))
    scored = [(best_height(angle), angle) for angle in candidates]
    (best_stats, best_angle) = max(scored, key=lambda item: (item[0][1], item[0][0]))
    if best_stats[1] < 2 or abs(best_angle) < 1e-9:
        return gray, work, 0.0, False
    return _rotate(gray, best_angle), _rotate(work, best_angle), best_angle, True


def _dedupe_angles(values: tuple[float, ...]) -> tuple[float, ...]:
    """去掉几乎相同的候选角（0 与 ±0.0 之类）。"""

    result: list[float] = []
    for value in values:
        rounded = round(float(value), 3)
        if rounded not in [round(item, 3) for item in result]:
            result.append(rounded)
    return tuple(result)


# ================================================================== #
# @Description: 定位条配对、方向判定、表格矩形                        #
# ================================================================== #
def pair_bars(bars: list[dict], image_width: int) -> list[dict]:
    """
    把定位条两两配对成“表”。

    同一张表的左右两条：同高（差 ≤12%）、上下对齐、水平相隔很远且互不重叠。
    真实几何下两条中心距约 30 倍条宽（16.76 cm / 5.5 mm），门槛取 6 倍：
    既能排除“同一条被切碎的两段”，也不会因为扫描件只截了表格而误杀。
    """

    pairs: list[dict] = []
    used: set[int] = set()
    ordered = sorted(bars, key=lambda item: -item["area"])
    for i, first in enumerate(ordered):
        if i in used:
            continue
        for j in range(i + 1, len(ordered)):
            if j in used:
                continue
            second = ordered[j]
            if abs(first["h"] - second["h"]) > 0.12 * max(first["h"], second["h"]):
                continue
            overlap = min(first["y"] + first["h"], second["y"] + second["h"]) - max(first["y"], second["y"])
            if overlap < 0.8 * min(first["h"], second["h"]):
                continue
            left, right = (first, second) if first["x"] <= second["x"] else (second, first)
            center_distance = abs(
                (left["x"] + left["w"] / 2.0) - (right["x"] + right["w"] / 2.0)
            )
            if center_distance < 6 * min(left["w"], right["w"]):
                continue
            # 两条在竖直方向必须完全错开：同一侧叠起来的碎块不算
            overlap_x = min(left["x"] + left["w"], right["x"] + right["w"]) - max(left["x"], right["x"])
            if overlap_x > 0.4 * min(left["w"], right["w"]):
                continue
            if center_distance > 0.99 * image_width:
                continue
            used.add(i)
            used.add(j)
            pairs.append({"left": left, "right": right})
            break
    return pairs


def classify_pair(pair: dict) -> str:
    """
    按条高/条宽比区分得分表与答题卡。

    得分表高 16.7 mm、答案卡高 31.4 mm，条宽相同 → 比值 3.04 vs 5.71。
    """

    left = pair["left"]
    ratio = left["h"] / max(left["w"], 1)
    middle = (const.SCAN_GEOMETRY["score_bar_height_mm"] / const.SCAN_GEOMETRY["left_bar_mm"] + const.SCAN_GEOMETRY["answer_bar_height_mm"] / const.SCAN_GEOMETRY["left_bar_mm"]) / 2
    return "score" if ratio < middle else "answers"


def table_rect(pair: dict, pixel_per_mm: float) -> tuple[float, float, float, float]:
    """由左右两条推内容区矩形 (x0, y0, x1, y1)。"""

    left = pair["left"]
    right = pair["right"]
    gap = const.SCAN_GEOMETRY["bar_gap_mm"] * pixel_per_mm
    x0 = left["x"] + left["w"] + gap
    x1 = right["x"] - gap
    y0 = float(min(left["y"], right["y"]))
    y1 = float(max(left["y"] + left["h"], right["y"] + right["h"]))
    return x0, y0, x1, y1


def scale_hint(pair: dict) -> float:
    """由两条实测宽度反推“每毫米多少像素”（左右各算一次取中位数）。"""

    geometry = const.SCAN_GEOMETRY
    values = [
        pair["left"]["w"] / geometry["left_bar_mm"],
        pair["right"]["w"] / geometry["right_bar_mm"],
    ]
    return float(np.median(values))


# ================================================================== #
# @Description: 切格                                                  #
# ================================================================== #
def slice_columns(rect: tuple[float, float, float, float], ratios: tuple[float, ...]) -> list[tuple[float, float, float, float]]:
    """按横向比例把矩形切成若干竖条，返回矩形列表。"""

    x0, y0, x1, y1 = rect
    width = x1 - x0
    cells = []
    for index in range(len(ratios) - 1):
        cells.append((x0 + width * ratios[index], y0, x0 + width * ratios[index + 1], y1))
    return cells


def inset_rect(rect: tuple[float, float, float, float], ratio: float) -> tuple[int, int, int, int]:
    """四边向内收缩 ratio（相对宽/高），返回整数像素框。"""

    x0, y0, x1, y1 = rect
    dx = (x1 - x0) * ratio
    dy = (y1 - y0) * ratio
    return (
        int(round(x0 + dx)),
        int(round(y0 + dy)),
        int(round(x1 - dx)),
        int(round(y1 - dy)),
    )


def score_cells(rect: tuple[float, float, float, float], inset: float) -> list[tuple[int, int, int, int]]:
    """
    得分表的 5 个分值格（跳过第 1 列“题型”）。

    只切“得分行”：表头行占 0 → 0.4311，得分行 0.4311 → 1.0。
    """

    ratios = const.SCAN_GEOMETRY["score_columns"]
    rows = const.SCAN_GEOMETRY["score_rows"]
    x0, y0, x1, y1 = rect
    top = y0 + (y1 - y0) * rows[1]
    columns = slice_columns((x0, top, x1, y1), ratios)
    return [inset_rect(column, inset) for column in columns[1:]]


def answer_cells(rect: tuple[float, float, float, float], inset: float) -> list[tuple[int, int, int, int]]:
    """答题卡的 20 个答案格：第 2 行（1–10）与第 4 行（11–20）。"""

    geometry = const.SCAN_GEOMETRY
    ratios = geometry["answer_rows"]
    number_ratio = geometry["answer_number_ratio"]
    cell_ratio = geometry["answer_cell_ratio"]
    x0, y0, x1, y1 = rect
    width = x1 - x0
    height = y1 - y0
    boxes: list[tuple[int, int, int, int]] = []
    for row_index in (1, 3):
        top = y0 + height * ratios[row_index]
        bottom = y0 + height * ratios[row_index + 1]
        for k in range(const.SCAN_ANSWER_PER_ROW):
            left = x0 + width * (number_ratio + k * cell_ratio)
            right = x0 + width * (number_ratio + (k + 1) * cell_ratio)
            boxes.append(inset_rect((left, top, right, bottom), inset))
    return boxes


# ================================================================== #
# @Description: 一次性定位                                            #
# ================================================================== #
def core_size_for(width: int) -> int:
    """全黑窗口边长：按图宽取 0.8%，限定在 [5, 17] 像素。"""

    return int(max(5, min(17, round(width * 0.008))))


def locate_page(
    gray: np.ndarray,
    *,
    want_answers: bool = True,
    score_inset: float = const.SCAN_INSET_DEFAULT,
    answer_inset: float = const.SCAN_ANSWER_INSET_DEFAULT,
) -> dict:
    """
    定位一张扫描件，返回全部几何信息。

    返回：
    {
      "ok": bool, "reason": str, "angle": float, "scale": float,
      "size": {"width", "height"},
      "bars": [...],            # 原图坐标
      "score":  [x0,y0,x1,y1] | None,
      "answers": [x0,y0,x1,y1] | None,
      "scoreCells": [5 个框],
      "answerCells": [20 个框],
      "pixelPerMm": float,      # 原图坐标下每毫米像素
      "warnings": [str],
    }
    所有矩形都是“原图坐标”的整数像素；want_answers=False 时不切答案格。
    """

    work, scale = work_copy(gray)
    core = core_size_for(work.shape[1])
    mask = binarize(work)
    bars = detect_bars(mask, core)
    warnings: list[str] = []
    angle = 0.0

    if len(bars) < 2:
        return _failed(gray, "locate_failed", "没找到定位条", "")

    gray, work, angle, skewed = deskew(gray, work, bars, core)
    if skewed:
        work, scale = work_copy(gray)
        core = core_size_for(work.shape[1])
        mask = binarize(work)
        bars = detect_bars(mask, core)
        if len(bars) < 2:
            return _failed(gray, "locate_failed", "倾斜校正后没找到定位条", "skew_lost")

    pairs = pair_bars(bars, work.shape[1])
    if not pairs:
        return _failed(gray, "locate_failed", "定位条没配成对", "")

    # 方向：正向时宽条在左（左 5.5 > 右 4.5）；多数配对反了就是整页 180°
    reversed_pairs = sum(1 for pair in pairs if pair["left"]["w"] < pair["right"]["w"])
    if reversed_pairs * 2 > len(pairs):
        warnings.append("rotated_180")
        gray = np.ascontiguousarray(np.rot90(gray, 2))
        work, scale = work_copy(gray)
        core = core_size_for(work.shape[1])
        mask = binarize(work)
        bars = detect_bars(mask, core)
        pairs = pair_bars(bars, work.shape[1])
        if not pairs:
            return _failed(gray, "locate_failed", "旋转 180° 后定位条仍未配对", "rotated_180")
        angle = (angle + 180.0) % 360.0

    score_pair = None
    answer_pair = None
    for pair in pairs:
        kind = classify_pair(pair)
        if kind == "score" and score_pair is None:
            score_pair = pair
        elif kind == "answers" and answer_pair is None:
            answer_pair = pair
    if score_pair is None:
        # 试卷上不一定有答题卡（只印第 1 页得分表时只有一对），按得分表处理
        score_pair = max(
            pairs,
            key=lambda item: item["left"]["w"] * item["left"]["h"] + item["right"]["w"] * item["right"]["h"],
        )
        warnings.append("answers_missing")

    score_mm = scale_hint(score_pair)
    score_rect_work = table_rect(score_pair, score_mm)
    answer_rect_work = None
    if answer_pair is not None:
        if want_answers:
            answer_rect_work = table_rect(answer_pair, scale_hint(answer_pair))
        else:
            warnings.append("answers_skipped")
    else:
        warnings.append("answers_missing")

    # 校验比例：条高 / 条宽 与方案一致才继续（打印缩放异常时按比例重算并告警）
    expected = const.SCAN_GEOMETRY["score_bar_height_mm"] / const.SCAN_GEOMETRY["left_bar_mm"]
    actual = score_pair["left"]["h"] / max(score_pair["left"]["w"], 1)
    if abs(actual / expected - 1.0) > const.SCAN_SCALE_TOLERANCE:
        warnings.append("scale_mismatch")

    score_rect = tuple(value / scale for value in score_rect_work)
    answer_rect = (
        tuple(value / scale for value in answer_rect_work) if answer_rect_work else None
    )

    boxes = score_cells(score_rect, score_inset)
    answer_boxes = answer_cells(answer_rect, answer_inset) if answer_rect else []

    height, width = gray.shape[:2]
    return {
        "ok": True,
        "reason": "",
        "angle": round(float(angle), 2),
        "scale": scale,
        "size": {"width": int(width), "height": int(height)},
        "bars": [_int_bar(bar, scale) for bar in bars],
        "score": _int_rect(score_rect),
        "answers": _int_rect(answer_rect) if answer_rect else None,
        "scoreCells": [list(box) for box in boxes],
        "answerCells": [list(box) for box in answer_boxes],
        "pixelPerMm": round(float(score_mm / scale), 4),
        "warnings": warnings,
    }


def _int_bar(bar: dict, scale: float) -> dict:
    """工作图坐标 → 原图坐标（四舍五入）。"""

    return {
        "x": int(round(bar["x"] / scale)),
        "y": int(round(bar["y"] / scale)),
        "w": int(round(bar["w"] / scale)),
        "h": int(round(bar["h"] / scale)),
    }


def _int_rect(rect: tuple[float, float, float, float]) -> list[int]:
    """矩形转整数列表，方便 JSON。"""

    return [int(round(value)) for value in rect]


def _failed(gray: np.ndarray, reason: str, message: str, warning: str) -> dict:
    """定位失败时的统一结构（带图片尺寸，前端仍能显示原图）。"""

    height, width = gray.shape[:2]
    return {
        "ok": False,
        "reason": reason,
        "message": message,
        "angle": 0.0,
        "scale": 1.0,
        "size": {"width": int(width), "height": int(height)},
        "bars": [],
        "score": None,
        "answers": None,
        "scoreCells": [],
        "answerCells": [],
        "pixelPerMm": 0.0,
        "warnings": [warning] if warning else [],
    }
