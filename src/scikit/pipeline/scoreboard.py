# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 成绩管理界面抓取：连续滚动截图 + OCR -> 每人每次作业的完成表
# ================================================================== #
# 与采集导出工具的区别：
#   - 成绩表是“一行一个学生”，不用切题，只要把每屏拆成
#     学号 / 姓名 / 每次作业 / 总评；
#   - 只登记“每次作业完成与否”，分数只用来判断有没有交，既不保存也不统计；
#   - 0 分算未完成（老师确认过的口径），空白同样算未完成；
#   - OCR 一定有误差，所以每格都能在临时表格里手工改。
#
# 为什么必须用坐标：
#   成绩表里空格子很常见（(02) 没交就没数字）。只按文本顺序把数字依次对应到列，
#   中间一空后面的分数就整体串位。所以这里拿 tesseract 的词级 TSV，
#   按表头里各列的中心 x 把分数归属到对应列。
#
# 列名：表头里的 (01)(02)[03]… 取数字 N，命名成“第N次作业”；界面若有“总评”列，
#   记录下来但不登记数据（导出时保留空列）。

from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid

from PIL import Image

from scikit import const
from scikit.device.base import Device
from scikit.errors import AppError
from scikit.jobs import Reporter
from scikit.pipeline.artifact_paths import ArtifactPaths
from scikit.pipeline.defaults import Tuning
from scikit.pipeline.ocr import OcrClient

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# 带“分”单位的分数（“85分”要整体当成分数，不能只剩一个“分”字）
_NUMBER_WITH_UNIT = re.compile(r"\d+(?:\.\d+)?\s*分?")
# 表头里作业列的序号：(01) [03] 01 —— 括号可能被 OCR 吃掉一半
_ASSIGNMENT_HEADER = re.compile(r"^[\(\[]?\s*(\d{1,3})\s*[\)\]]?$")
_TRIM = "()[]{}.,;:|/-_*· 「」【】"


# ================================================================== #
# @Description: 抓取                                                   #
# ================================================================== #
def capture_scores(
    device: Device,
    ocr: OcrClient,
    paths: ArtifactPaths,
    tuning: Tuning,
    reporter: Reporter,
    *,
    screens: int,
    scroll_ratio: float,
    settle: float,
    sid_min_len: int,
    lang: str,
    config: str,
    sid_lengths: set[int] | None = None,
    numeric_sids: bool = False,
    batch_id: str | None = None,
) -> dict:
    """
    抓取成绩管理界面，返回“每人每次作业”的临时表格：

        {"id", "shotDir", "columns": [...], "hasTotal", "screens": [...],
         "rows": [...], "warnings": [...]}

    每屏：等画面稳定 -> 截图 -> 保存 -> OCR（带坐标）-> 拆行 -> 按学号合并。
    screens <= 0 时一直抓到列表到底（画面不再变化）；否则最多抓 screens 屏。
    """

    batch = batch_id or uuid.uuid4().hex[:12]
    shot_dir = paths.score_shot_dir(batch)
    rows: list[dict] = []
    seen: set[str] = set()
    screens_done: list[dict] = []
    warnings: list[str] = []
    last_digest = ""
    still = 0
    columns: list[dict] = []
    has_total = False
    total_center: float | None = None
    # screens <= 0 表示“一直抓到列表到底”，用最大自动屏数兜底
    auto = screens <= 0
    limit = const.SCORE_SCREENS_MAX_AUTO if auto else screens
    total_screens = None if auto else screens

    reporter.progress(0, total_screens, "准备抓取成绩表", "score")
    reporter.log(
        f"{'抓到列表到底' if auto else f'最多 {screens} 屏'}；"
        "判定规则：每次作业“有非零分数”算完成；请把模拟器停在作业成绩页",
        "info",
    )
    reporter.sleep(const.CAPTURE_FRAME_WAIT)

    for index in range(1, limit + 1):
        reporter.check()
        frame = grab_frame(device, reporter, settle=settle)
        digest = hashlib.md5(frame.tobytes()).hexdigest()
        if index > 1 and digest == last_digest:
            # 偶尔一次滑动没生效并不代表到底：连续几次都不动才算
            still += 1
            if still >= const.SCORE_STILL_LIMIT:
                reporter.log(f"连续 {still} 帧画面没有变化，判定已经到底", "warn")
                break
            reporter.log("画面没有变化，加大距离重试", "warn")
            device.swipe(int(frame.size[1] * const.SCORE_STILL_SCROLL_RATIO))
            reporter.sleep(settle)
            continue
        still = 0
        last_digest = digest

        shot = shot_dir / f"screen-{index}{const.PNG_SUFFIX}"
        frame.save(shot)
        reporter.artifact(paths.rel(shot), {"screen": index})

        page = parse_page(
            ocr.words(frame, lang=lang, config=config),
            columns=columns or None,
            total_center=total_center,
            sid_min_len=sid_min_len,
            sid_lengths=sid_lengths,
            numeric_sids=numeric_sids,
        )
        if page["columns"]:
            columns = page["columns"]
        if page["totalCenter"] is not None:
            total_center = page["totalCenter"]
        has_total = has_total or page["hasTotal"]

        added = 0
        for row in page["rows"]:
            key = row_key(row)
            if key in seen:
                # 同一学生跨屏重复出现：把新识别到的格子并进去
                for existing in rows:
                    if row_key(existing) == key:
                        _merge_cells(existing, row)
                        break
                continue
            seen.add(key)
            row["id"] = uuid.uuid4().hex[:8]
            rows.append(row)
            added += 1

        screens_done.append(
            {
                "index": index,
                "png": paths.rel(shot),
                "rows": len(page["rows"]),
                "added": added,
                "columns": len(page["columns"]),
            }
        )
        reporter.log(
            f"第 {index} 屏：识别 {len(page['rows'])} 行，新增 {added} 人", "info"
        )
        reporter.progress(index, total_screens, f"已抓取 {index} 屏", "score")

        if len(rows) >= const.MAX_SCORE_ROWS:
            warnings.append(f"已达到 {const.MAX_SCORE_ROWS} 人的上限，停止抓取")
            break
        if not auto and index >= screens:
            break

        # 正数 = 手指往下滑 = 内容往上走，露出后面的学生
        device.swipe(int(frame.size[1] * scroll_ratio))
        reporter.sleep(settle)

    if not rows:
        raise AppError(
            "SCORE_TABLE_EMPTY",
            "这一屏没有解析出学生行",
            "请确认模拟器停在作业成绩页、页面上能看到学号；也可以调低“学号最少位数”",
        )
    if not columns:
        warnings.append("没有识别到作业表头，列名按分数个数推断，请核对")
    if not any(row.get("sid") for row in rows):
        warnings.append("所有行都没有解析到学号，同步时只能按姓名匹配")
    reviewed = sum(1 for row in rows if row.get("review"))
    if reviewed:
        warnings.append(f"{reviewed} 行需要人工确认（学号或分数没认全）")

    labels = [item["label"] for item in columns]
    reporter.log(
        f"抓取完成：共 {len(rows)} 人，{len(screens_done)} 屏，"
        f"{len(labels)} 次作业（{('、'.join(labels)) if labels else '未知'}）",
        "success",
    )
    # 结束态一定要给个确定的 total：auto 模式（屏数 0）下 total 一直是 None，
    # 前端进度条会保持“来回移动”的不确定动画，任务结束了还在动
    finished = len(screens_done)
    reporter.progress(finished, total_screens or finished or 1, "抓取完成", "score")
    return {
        "id": batch,
        "shotDir": paths.rel(shot_dir),
        "columns": labels,
        "hasTotal": has_total,
        "screens": screens_done,
        "rows": rows,
        "warnings": warnings,
    }


def grab_frame(
    device: Device,
    reporter: Reporter,
    *,
    max_retry: int = 2,
    settle: float = 0.3,
) -> Image.Image:
    """
    截图，并等到画面稳定（连续两帧差别很小）再返回。

    为什么不用采集导出的 capture_clean()：
    它按“蓝色选中块比例”判断文本有没有被长按选中——那是为试卷页写的。
    数苑成绩管理页顶部有一大片蓝色标签页，占比轻松超过阈值，会导致
    无故点击一次屏幕，把表格点进“设置作业总评成绩”弹窗。这里只看
    “画面有没有变”，既不误触，也能避开滑动动画中途的帧。
    """

    frame = device.capture()
    for _ in range(max(0, max_retry)):
        reporter.sleep(max(0.05, float(settle)))
        current = device.capture()
        if _same_frame(frame, current):
            return current
        frame = current
    return frame


def _same_frame(left: Image.Image, right: Image.Image, tolerance: float = 0.002) -> bool:
    """两帧差异小于千分之二就算“画面没变”。"""

    if left.size != right.size:
        return False
    digest_left = left.convert("L").resize((64, 36)).tobytes()
    digest_right = right.convert("L").resize((64, 36)).tobytes()
    diff = sum(1 for a, b in zip(digest_left, digest_right, strict=False) if abs(a - b) > 6)
    return diff / len(digest_left) < tolerance


# ================================================================== #
# @Description: 一屏词 -> 列 + 行                                      #
# ================================================================== #
def parse_page(
    words: list[dict],
    *,
    columns: list[dict] | None = None,
    total_center: float | None = None,
    sid_min_len: int | None = None,
    sid_lengths: set[int] | None = None,
    numeric_sids: bool = False,
) -> dict:
    """
    把一屏 OCR 词拆成 {columns, hasTotal, totalCenter, rows}。

    columns：已知列（上一屏表头解析出来的），没有表头时沿用；
    total_center：总评列的横向中心，数据行本身不带“总评”字样，靠它跳过总评分。
    """

    minimum = int(sid_min_len or const.SCORE_SID_MIN_LEN)
    sid_pattern = re.compile(const.SCORE_SID_PATTERN % (minimum, const.SCORE_SID_MAX_LEN))
    lines = _group_lines(words)

    page_columns = [dict(item) for item in (columns or [])]
    page_total = total_center
    has_total = total_center is not None
    header_columns, header_total = _read_header(lines)
    if header_columns:
        page_columns = header_columns
    if header_total is not None:
        page_total = header_total
        has_total = True

    rows: list[dict] = []
    for line_words in lines:
        row = _parse_line(
            line_words,
            page_columns,
            total_center=page_total,
            sid_pattern=sid_pattern,
            sid_lengths=sid_lengths,
            numeric_sids=numeric_sids,
        )
        if row is not None:
            rows.append(row)

    # 没有表头又没有已知列：按识别到的分数个数推断列名（并标记需要核对）
    if not page_columns:
        width = max((len(row["cells"]) for row in rows), default=0)
        page_columns = [
            {"label": assignment_label(position), "center": 0.0}
            for position in range(1, width + 1)
        ]
        for row in rows:
            row["review"] = True

    return {
        "columns": page_columns,
        "hasTotal": has_total,
        "totalCenter": page_total,
        "rows": rows,
    }


def assignment_label(number: int) -> str:
    """第 1 次作业 -> “第一次作业”。"""

    return f"第{_chinese_number(number)}次作业"


def label_number(label: str) -> int:
    """从“第三次作业”“第3次作业”里取回序号（认不出来返回 9999）。"""

    text = str(label or "")
    match = re.search(r"(\d+)", text)
    if match:
        return int(match.group(1))
    match = re.search(r"第([一二三四五六七八九十百]+)次", text)
    if match:
        return _chinese_to_number(match.group(1))
    return 9999


def row_key(row: dict) -> str:
    """
    跨屏去重键：**只看学号**。

    OCR 认出来的中文姓名经常错一两个字（彧→或、潋→激），按姓名合并会把同一个人
    拆成两条、或把两个人并成一条。所以成绩表只认学号；姓名在预览里由名单补上。
    认不到学号的行退化为整行文本做键（它们后面必须人工补学号）。
    """

    sid = str(row.get("sid", "") or "")
    if sid:
        return f"sid:{sid}"
    return f"raw:{row.get('raw', '')}"


# ================================================================== #
# @Description: 内部解析                                               #
# ================================================================== #
def _group_lines(words: list[dict]) -> list[list[dict]]:
    """
    把词按行分组，并按 x 从左到右排序；同时把挨得很近的词合并成一个。

    tesseract 会把“朱玉琳”拆成“朱玉”+“琳”、把“总评”拆成“总”+“评”、
    把“学号”拆成“学”+“号”。不合并的话姓名会被截断、总评列识别不到。
    """

    buckets: dict[tuple, list[dict]] = {}
    for word in words or []:
        if not str(word.get("text", "")).strip():
            continue
        key = word.get("line") or (0, 0, int(word.get("top", 0)) // 20)
        buckets.setdefault(key, []).append(word)

    lines: list[list[dict]] = []
    for items in buckets.values():
        lines.append(_merge_close_words(sorted(items, key=lambda item: item.get("left", 0))))
    lines.sort(key=lambda items: min(item.get("top", 0) for item in items))
    return lines


def _merge_close_words(items: list[dict], max_gap: int = 34) -> list[dict]:
    """
    把同一行里挨得很近（含轻微重叠）的词并成一个。

    OCR 常把一个词切碎：“朱玉”+“琳”、“总”+“评”、“学”+“号”，
    这两块的框有时还会重叠几十像素，所以下界要放宽到负数。
    """

    if not items:
        return items
    merged: list[dict] = [dict(items[0])]
    for item in items[1:]:
        last = merged[-1]
        gap = int(item.get("left", 0)) - (int(last.get("left", 0)) + int(last.get("width", 0)))
        if gap <= max_gap:
            last["text"] = f"{last.get('text', '')}{item.get('text', '')}"
            last["width"] = int(item.get("left", 0)) + int(item.get("width", 0)) - int(
                last.get("left", 0)
            )
            continue
        merged.append(dict(item))
    return merged


def _read_header(lines: list[list[dict]]) -> tuple[list[dict], float | None]:
    """
    找表头行，返回 (作业列, 总评列中心)。

    作业列：表头里形如 (01) (02) [03] 的词。这里**不只靠数字**：
    OCR 常把“(01)”读成“[0”“[01)”之类，数字读不全时如果丢弃这一列，
    整列分数都会归不到列上（实测会让整表行都变成待确认）。
    所以先按顺序收集“带数字或括号的表头词”，数字都能读全且递增就用数字命名，
    否则按出现顺序命名成第一次、第二次…（位置仍然用词的实际中心）。
    总评列只记中心，不登记数据（导出时保留空列）。
    """

    for line_words in lines:
        texts = [str(word.get("text", "")) for word in line_words]
        joined = "".join(texts)
        if "学号" not in joined or "姓名" not in joined:
            continue

        tokens: list[dict] = []
        total_center: float | None = None
        for word in line_words:
            text = str(word.get("text", "")).strip()
            center = float(word.get("left", 0) + word.get("width", 0) / 2)
            if any(item in text for item in const.SCORE_TOTAL_WORDS):
                total_center = center
                continue
            if not (_looks_like_column_header(text)):
                continue
            tokens.append({"text": text, "center": center})

        if not tokens:
            if total_center is not None:
                return [], total_center
            continue

        tokens.sort(key=lambda item: item["center"])
        numbers = [_header_number(item["text"]) for item in tokens]
        complete = all(number is not None for number in numbers) and all(
            left < right for left, right in zip(numbers, numbers[1:], strict=False)
        )

        columns = []
        for position, token in enumerate(tokens, start=1):
            ordinal = numbers[position - 1] if complete else position
            columns.append(
                {"label": assignment_label(int(ordinal)), "center": token["center"]}
            )
        return columns, total_center
    return [], None


def _looks_like_column_header(text: str) -> bool:
    """像不像一次作业的列表头：带数字或括号的短词。"""

    value = str(text or "").strip()
    if not value or len(value) > 8:
        return False
    if not any(char.isdigit() for char in value):
        return False
    return True


def _header_number(text: str) -> int | None:
    """从表头词里取序号：(01) [03] 01 → 1/3/1；读不全返回 None。"""

    match = _ASSIGNMENT_HEADER.match(str(text or "").strip())
    if not match:
        return None
    number = int(match.group(1))
    if number <= 0 or number > 99:
        return None
    return number


def _parse_line(
    line_words: list[dict],
    columns: list[dict],
    *,
    total_center: float | None,
    sid_pattern: re.Pattern[str],
    sid_lengths: set[int] | None,
    numeric_sids: bool,
) -> dict | None:
    """
    解析一行：学号 + 各列分数（按 x 归属）。

    这里**不识别姓名**：OCR 对中文名的准确率不足以用来匹配，姓名统一由名单按学号补，
    这样预览里显示的姓名一定是对的。
    """

    texts = [str(word.get("text", "")).strip() for word in line_words]
    raw = unicodedata.normalize("NFKC", " ".join(texts)).strip()
    if not raw:
        return None
    if _is_header_line(texts) or _starts_with_noise(raw):
        return None

    sid = ""
    sid_index = -1
    for index, word in enumerate(line_words):
        candidate = _sid_candidate(word, sid_pattern, sid_lengths, numeric_sids)
        if candidate:
            sid, sid_index = candidate, index
            break

    cells: dict[str, bool] = {}
    unassigned = 0
    ordered: list[float] = []
    for index, word in enumerate(line_words):
        if index == sid_index:
            continue
        text = str(word.get("text", "")).strip().strip(_TRIM)
        if not _is_number(text):
            continue
        value = _to_number(text)
        center = float(word.get("left", 0) + word.get("width", 0) / 2)
        if not columns:
            # 没有表头也没有已知列：按出现顺序当成第一次、第二次…（并标记核对）
            ordered.append(value)
            cells[assignment_label(len(ordered))] = bool(value > 0)
            continue
        label = _column_label(center, columns, total_center)
        if label is None:
            # 归不到列上的数字：可能是总评列，也可能是布局变了
            if total_center is None or abs(center - total_center) > 40:
                unassigned += 1
            continue
        cells[label] = bool(value > 0)

    if not sid and not cells:
        return None
    if not sid:
        keyword = _find_keyword(raw)
        if keyword is None and not cells:
            return None

    length_ok = not sid_lengths or not sid or len(sid) in sid_lengths
    return {
        "sid": sid,
        "name": "",
        "cells": cells,
        "done": any(cells.values()),
        "status": "",
        "review": bool((not sid) or (not length_ok) or unassigned),
        "screen": 0,
        "raw": raw[:120],
    }


def _sid_candidate(
    word: dict,
    pattern: re.Pattern[str],
    sid_lengths: set[int] | None,
    numeric_sids: bool,
) -> str:
    """这个词像不像学号；像就返回清洗后的学号。"""

    cleaned = re.sub(r"[^\w]", "", str(word.get("text", "")))
    if not pattern.fullmatch(cleaned):
        return ""
    if numeric_sids and not cleaned.isdigit():
        return ""
    digits = sum(1 for char in cleaned if char.isdigit())
    if digits < max(4, len(cleaned) // 2):
        return ""
    if sid_lengths and len(cleaned) not in sid_lengths:
        return ""
    return cleaned


def _column_label(
    center: float,
    columns: list[dict],
    total_center: float | None,
) -> str | None:
    """
    按横向中心把分数归到最近的作业列。

    列与列之间取中点做边界；最外侧按半列宽外扩，超出范围就不认。
    """

    if not columns:
        return None
    centers = [float(item.get("center", 0.0)) for item in columns]
    # 已知中心（来自表头）才做区间判断；否则顺序回退
    if any(center_ > 0 for center_ in centers):
        best_index = 0
        best_distance = abs(center - centers[0])
        for index, column_center in enumerate(centers):
            if column_center <= 0:
                continue
            distance = abs(center - column_center)
            if distance < best_distance:
                best_distance, best_index = distance, index
        # 离总评更近就当总评
        if total_center is not None and abs(center - total_center) < best_distance:
            return None
        # 太远说明不在任何一列
        gap = _column_gap(centers)
        if best_distance > max(60.0, gap * 0.6):
            return None
        return str(columns[best_index]["label"])
    return None


def _column_gap(centers: list[float]) -> float:
    """列间距（没有就按 110 像素估）。"""

    ordered = sorted(item for item in centers if item > 0)
    if len(ordered) < 2:
        return 110.0
    gaps = [b - a for a, b in zip(ordered, ordered[1:], strict=False) if b > a]
    return sum(gaps) / len(gaps) if gaps else 110.0


def _merge_cells(target: dict, source: dict) -> None:
    """同一学号在两屏里都出现：把新识别到的格子并进去（只加不冲）。"""

    cells = target.setdefault("cells", {})
    for label, done in (source.get("cells") or {}).items():
        cells[label] = bool(done) if not cells.get(label) else bool(cells.get(label)) or bool(done)
    target["done"] = any(cells.values())
    target["review"] = bool(target.get("review")) and bool(source.get("review"))


# ================================================================== #
# @Description: 小工具                                                 #
# ================================================================== #
def _is_number(text: str) -> bool:
    """整个 token 就是一个分数（整数、小数，允许带“分”）。"""

    return bool(re.fullmatch(r"\d+(?:\.\d+)?分?", text or ""))


def _to_number(text: str) -> float:
    """把“92”“92.5”“92分”都转成数字。"""

    return float(_NUMBER.search(text or "").group(0))


def _has_chinese(text: str) -> bool:
    """是否含汉字。"""

    return any("\u4e00" <= char <= "\u9fa5" for char in str(text or ""))


def _is_header_line(texts: list[str]) -> bool:
    """整行是不是表头/工具条（有学号词或表头词，且没有像学号的 token）。"""

    if not texts:
        return True
    joined = "".join(texts)
    if "学号" in joined and "姓名" in joined:
        return True
    noise = sum(
        1 for text in texts if any(word in text for word in const.SCORE_NOISE_WORDS)
    )
    if noise == 0:
        return False
    if any(
        re.fullmatch(
            rf"\d{{{const.SCORE_SID_MIN_LEN},{const.SCORE_SID_MAX_LEN}}}", text
        )
        for text in texts
    ):
        return False
    return noise >= 2 or noise == len(texts)


def _starts_with_noise(text: str) -> bool:
    """行首是不是表头/标题词（“作业1 提交情况”“成绩统计”）。"""

    head = str(text or "").strip().split(" ")[0]
    cleaned = re.sub(r"[^\u4e00-\u9fa5A-Za-z]", "", head)
    if not cleaned:
        return False
    return any(cleaned.startswith(word) for word in const.SCORE_NOISE_WORDS)


def _find_keyword(text: str) -> str | None:
    """找文本里出现的第一个状态关键词（未完成类优先）。"""

    for keyword in const.SCORE_NOT_DONE_KEYWORDS:
        if keyword in text:
            return keyword
    for keyword in const.SCORE_DONE_KEYWORDS:
        if keyword in text:
            return keyword
    return None


def _chinese_number(value: int) -> str:
    """1 -> 一，10 -> 十，12 -> 十二，21 -> 二十一（够用到 99）。"""

    digits = "零一二三四五六七八九"
    number = int(value)
    if number <= 0:
        return str(number)
    if number < 10:
        return digits[number]
    if number == 10:
        return "十"
    if number < 20:
        return "十" + digits[number % 10]
    if number < 100:
        tens, ones = divmod(number, 10)
        return digits[tens] + "十" + (digits[ones] if ones else "")
    return str(number)


def _chinese_to_number(text: str) -> int:
    """把“十二”“二十一”这样的中文数字转回整数。"""

    digits = {char: index for index, char in enumerate("零一二三四五六七八九")}
    value = 0
    current = 0
    for char in str(text or ""):
        if char in digits:
            current = digits[char]
        elif char == "十":
            value += (current or 1) * 10
            current = 0
        elif char == "百":
            value += (current or 1) * 100
            current = 0
        else:
            return 9999
    return value + current