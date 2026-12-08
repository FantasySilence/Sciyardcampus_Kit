# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩登记的仓储：一批扫描件 + 每份卷的识别结果      #
# ================================================================== #
# 为什么不用检查会话（SessionStore）：会话按“题号”组织，这里是一张张卷子，
# 结构完全不同。批次存在 <数据根>/.scikit/settings/exam_scores_batch.json，
# 扫描件原图存 <数据根>/resources/scan_pages/<批次id>/<序号>.png。
#
# 一页（前端直接消费）：
# {
#   "id", "seq", "file"(原始文件名), "image"(相对数据根),
#   "sid", "name", "status": pending|recognized|confirmed|failed,
#   "ok", "angle", "size", "locate"(0~1 矩形),
#   "scores": {"choice": {"raw","value","blank","conf","issues"}, ...},
#   "answers": {"string","items","unsure"}, "check": {"sumOk","sum","issues"},
#   "issues", "warnings", "minConf", "elapsedMs", "note", "updatedAt"
# }

from __future__ import annotations

import re
import uuid
from datetime import datetime

from scikit import const

BATCH_DOC = "batch"
DOC_VERSION = 1

_SPLIT = re.compile(r"[_\-\s]+")
_SID_MIN_LEN = 4
_SEQ_MAX_LEN = 3


# ================================================================== #
# @Description: 批次读写                                              #
# ================================================================== #
def load_batch(ctx) -> dict:
    """读取当前批次；结构不对时返回空批次，保证页面能打开。"""

    data = ctx.doc_load("exam_scores", BATCH_DOC, {})
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list):
        return empty_batch()
    pages = [_normalize_page(page) for page in data["pages"] if isinstance(page, dict)]
    pages.sort(key=lambda page: (page["seq"] or 10**9, page["id"]))
    return {
        "id": str(data.get("id") or ""),
        "title": str(data.get("title") or ""),
        "createdAt": str(data.get("createdAt") or ""),
        "updatedAt": str(data.get("updatedAt") or ""),
        "key": _normalize_key(data.get("key")),
        "pages": pages,
    }


def save_batch(ctx, batch: dict) -> dict:
    """写入批次（原子替换 + 备份由 Store 负责），返回读回后的结构。"""

    payload = {
        "version": DOC_VERSION,
        "id": str(batch.get("id") or new_batch_id()),
        "title": str(batch.get("title") or ""),
        "createdAt": str(batch.get("createdAt") or _now()),
        "updatedAt": _now(),
        "key": _normalize_key(batch.get("key")),
        "pages": [_normalize_page(page) for page in batch.get("pages", [])],
    }
    ctx.doc_save("exam_scores", BATCH_DOC, payload)
    return load_batch(ctx)


def empty_batch() -> dict:
    """空批次：界面首次打开时的状态（答案键为空）。"""

    return {
        "id": "",
        "title": "",
        "createdAt": "",
        "updatedAt": "",
        "key": _normalize_key(None),
        "pages": [],
    }


def _normalize_key(raw) -> dict:
    """答案键：答案串 + 每题分值 + 是否完整；旧文档没有就返回空键。"""

    from scikit.pipeline import scan_grade

    if not isinstance(raw, dict):
        return scan_grade.blank_key()
    normalized = scan_grade.normalize_key(str(raw.get("answers") or ""))
    try:
        points = int(raw.get("points") or const.SCAN_KEY_POINTS_DEFAULT)
    except (TypeError, ValueError):
        points = const.SCAN_KEY_POINTS_DEFAULT
    points = max(1, min(const.SCAN_KEY_MAX_POINTS, points))
    normalized["points"] = points
    return normalized


def new_batch_id() -> str:
    """新批次 id（12 位十六进制）。"""

    return uuid.uuid4().hex[:12]


def new_page_id() -> str:
    """新页面 id（8 位十六进制，够用且短）。"""

    return uuid.uuid4().hex[:8]


# ================================================================== #
# @Description: 页面记录清洗                                          #
# ================================================================== #
def normalize_page(page: dict) -> dict:
    """对外暴露的规范化入口（动作层拼记录时用）。"""

    return _normalize_page(page)


def _normalize_page(page: dict) -> dict:
    """补齐一页的全部字段；旧文档缺字段也能正常显示。"""

    scores: dict[str, dict] = {}
    raw_scores = page.get("scores")
    if isinstance(raw_scores, dict):
        for key in const.SCAN_SCORE_KEYS:
            item = raw_scores.get(key)
            if isinstance(item, dict):
                scores[key] = {
                    "raw": str(item.get("raw") or ""),
                    "value": _int_or_zero(item.get("value")),
                    "blank": bool(item.get("blank", False)),
                    "conf": round(float(item.get("conf") or 0.0), 4),
                    "issues": [str(code) for code in (item.get("issues") or [])],
                }

    answers = None
    raw_answers = page.get("answers")
    if isinstance(raw_answers, dict):
        items = []
        for position, item in enumerate(raw_answers.get("items") or [], start=1):
            if not isinstance(item, dict):
                continue
            items.append(
                {
                    "no": int(item.get("no") or position),
                    "letter": str(item.get("letter") or "")[:1].upper(),
                    "conf": round(float(item.get("conf") or 0.0), 4),
                    "issues": [str(code) for code in (item.get("issues") or [])],
                }
            )
        answers = {
            "string": str(raw_answers.get("string") or "")[: const.SCAN_ANSWER_COUNT],
            "items": items,
            "unsure": [int(value) for value in (raw_answers.get("unsure") or [])],
        }

    status = str(page.get("status") or const.SCAN_STATUS_PENDING)
    if status not in const.SCAN_STATUS_VALUES:
        status = const.SCAN_STATUS_PENDING

    check = page.get("check") if isinstance(page.get("check"), dict) else {}
    return {
        "id": str(page.get("id") or new_page_id()),
        "seq": int(page.get("seq") or 0),
        "file": str(page.get("file") or ""),
        "image": str(page.get("image") or ""),
        "sid": str(page.get("sid") or "").strip(),
        "name": str(page.get("name") or "").strip(),
        "status": status,
        "ok": bool(page.get("ok", False)),
        "scores": scores,
        "answers": answers,
        "check": {
            "sumOk": bool(check.get("sumOk", False)),
            "sum": _int_or_zero(check.get("sum")),
            "issues": [str(code) for code in (check.get("issues") or [])],
        },
        "issues": _codes(page.get("issues")),
        "warnings": _codes(page.get("warnings")),
        "grade": _normalize_grade(page.get("grade")),
        "locate": page.get("locate") if isinstance(page.get("locate"), dict) else {},
        "angle": float(page.get("angle") or 0.0),
        "size": page.get("size") if isinstance(page.get("size"), dict) else {},
        "minConf": round(float(page.get("minConf") or 0.0), 4),
        "elapsedMs": int(page.get("elapsedMs") or 0),
        "note": str(page.get("note") or "")[: const.SCAN_NOTE_MAX_LENGTH],
        "updatedAt": str(page.get("updatedAt") or ""),
    }


def _codes(values) -> list[str]:
    """错误码数组：只留短字符串，去重保序。"""

    seen: list[str] = []
    for value in values or []:
        code = str(value or "")[:40]
        if code and code not in seen:
            seen.append(code)
    return seen


def _normalize_grade(raw) -> dict | None:
    """
    选择题评分明细。

    没有答案键的批次里它是 None；有的话前端要拿到对/错/空/未判的题号。
    """

    if not isinstance(raw, dict):
        return None
    return {
        "points": _int_or_zero(raw.get("points")),
        "keyLength": _int_or_zero(raw.get("keyLength")),
        "maxScore": _int_or_zero(raw.get("maxScore")),
        "score": _int_or_zero(raw.get("score")),
        "correct": [int(value) for value in (raw.get("correct") or [])],
        "wrong": [int(value) for value in (raw.get("wrong") or [])],
        "blank": [int(value) for value in (raw.get("blank") or [])],
        "unsure": [int(value) for value in (raw.get("unsure") or [])],
        "judged": _int_or_zero(raw.get("judged")),
        "conflict": bool(raw.get("conflict", False)),
        "handwritten": (
            None if raw.get("handwritten") is None else _int_or_zero(raw.get("handwritten"))
        ),
    }


def _int_or_zero(value) -> int:
    """把 JSON 里的数字/字符串转成整数；None 视为 0。"""

    try:
        return int(round(float(value or 0)))
    except (TypeError, ValueError):
        return 0


# ================================================================== #
# @Description: 文件名里的身份                                        #
# ================================================================== #
def parse_identity(filename: str) -> dict:
    """
    从文件名取学号与序号。

    约定（方案 4.2）：<考试批次>_<序号>_<学号>.png，例如
    2026M1_012_2023010101.png → 序号 12、学号 2023010101。
    取不到就留空，交给老师在左侧栏手填；不猜。
    """

    stem = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if "." in stem:
        stem = stem.rsplit(".", 1)[0]
    tokens = [token for token in _SPLIT.split(stem) if token]
    sid = ""
    for token in reversed(tokens):
        if token.isdigit() and len(token) >= _SID_MIN_LEN:
            sid = token
            break
    seq = 0
    for token in tokens:
        if token.isdigit() and len(token) <= _SEQ_MAX_LEN and (not sid or token != sid):
            seq = int(token)
            break
    return {"sid": sid, "seq": seq}


# ================================================================== #
# @Description: 统计                                                  #
# ================================================================== #
def totals(pages: list[dict]) -> dict:
    """
    批次合计：份数、各状态数、总分统计、求和一致数、有问题数。

    平均分只统计“总分非空”的卷（空白总分不是 0 分，是没写）。
    """

    pages = list(pages)
    values = [
        page["scores"]["total"]["value"]
        for page in pages
        if page.get("scores")
        and page["scores"].get("total")
        and not page["scores"]["total"]["blank"]
    ]
    return {
        "pages": len(pages),
        "confirmed": sum(1 for page in pages if page["status"] == const.SCAN_STATUS_CONFIRMED),
        "recognized": sum(1 for page in pages if page["status"] == const.SCAN_STATUS_RECOGNIZED),
        "pending": sum(1 for page in pages if page["status"] == const.SCAN_STATUS_PENDING),
        "failed": sum(1 for page in pages if page["status"] == const.SCAN_STATUS_FAILED),
        "issues": sum(1 for page in pages if page.get("issues")),
        "sumOk": sum(1 for page in pages if page.get("check") and page["check"].get("sumOk")),
        "scored": len(values),
        "average": round(sum(values) / len(values), 2) if values else 0.0,
        "high": max(values) if values else 0,
        "low": min(values) if values else 0,
    }


def exportable(pages: list[dict]) -> list[dict]:
    """参与导出的卷：已确认 + 已识别（未识别的跳过并告警）。"""

    return [
        page
        for page in pages
        if page.get("status") in (const.SCAN_STATUS_CONFIRMED, const.SCAN_STATUS_RECOGNIZED)
    ]


def has_answers(pages: list[dict]) -> bool:
    """批次里是否有答题卡数据（决定要不要多导一张表）。"""

    return any(page.get("answers") and page["answers"].get("items") for page in pages)


def _now() -> str:
    """本地时间 ISO 字符串。"""

    return datetime.now().isoformat(timespec="microseconds")
