# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 一张扫描件 → 一条可复核的成绩记录                      #
# ================================================================== #
# 编排顺序与《扫描识别方案》第 5 节一致：
#   定位（scan_image）→ 切格 → 逐格 CNN（scan_ocr）→ 后处理校验 → 结构化成前端要的 dict
# 前置条件不满足（定位失败、模型缺失）不抛错给界面，而是返回 ok=False + issues，
# 让老师能在同样的界面里手工补录。

from __future__ import annotations

import time
from pathlib import Path

from scikit import const
from scikit.pipeline import scan_image, scan_ocr


def recognize_page(
    path: str | Path,
    *,
    conf_threshold: float = const.SCAN_CONF_DEFAULT,
    inset: float = const.SCAN_INSET_DEFAULT,
    answer_inset: float = const.SCAN_ANSWER_INSET_DEFAULT,
    read_answers: bool = True,
    reader: scan_ocr.CellReader | None = None,
) -> dict:
    """
    识别一张扫描件，返回前端可直接渲染的页面记录。

    返回字段：
      ok / reason / message
      angle                  校正后的倾斜角（180° 旋转也计入）
      size                   {width, height}（原图像素）
      locate                 归一化矩形（0~1），前端按图片尺寸画框：
                             bars[] / score / answers / scoreCells[] / answerCells[]
      scores                 {"choice": {"raw","value","conf","blank","issues"}, ...}
      answers                {"string", "items": [{no, letter, conf, issues}], "unsure": [no]}
      check                  {sumOk, sum, issues}
      issues / warnings      整卷问题与告警（字符串代码，前端翻译）
      minConf                全卷最低置信度
    """

    started = time.perf_counter()
    gray = scan_image.load_gray(path)
    located = scan_image.locate_page(
        gray,
        want_answers=read_answers,
        score_inset=inset,
        answer_inset=answer_inset,
    )
    size = located["size"]
    warnings = list(located.get("warnings") or [])
    issues: list[str] = []

    if not located["ok"]:
        issues.append(located.get("reason") or "locate_failed")
        return _empty_record(gray, located, issues, warnings, started)

    digits = scan_ocr.read_cells(gray, located["scoreCells"], "digit", reader)
    scores: dict[str, dict] = {}
    confidences: list[float] = []
    for key, result in zip(const.SCAN_SCORE_KEYS, digits, strict=False):
        value = scan_ocr.clean_digits(result["text"])
        blank = value is None
        issues.extend(result["issues"])
        cell_issues = list(result["issues"]) + scan_ocr.score_issues(
            key, value, float(result["conf"]), conf_threshold
        )
        if value is None and not blank_expected(key):
            # 空白格按 0 分（方案 5.7），但记下来给老师复核
            issues.append("blank_cell")
        scores[key] = {
            "raw": result["text"],
            "value": int(value) if value is not None else 0,
            "blank": bool(blank),
            "conf": round(float(result["conf"]), 4),
            "issues": _dedupe(cell_issues),
        }
        confidences.append(float(result["conf"]))

    answers: dict | None = None
    if read_answers and located["answerCells"]:
        letters = scan_ocr.read_cells(gray, located["answerCells"], "letter", reader)
        items: list[dict] = []
        unsure: list[int] = []
        for no, result in enumerate(letters, start=1):
            letter = scan_ocr.clean_letter(result["text"])
            confidence = float(result["conf"])
            cell_issues = list(result["issues"])
            if not letter:
                cell_issues.append("blank_cell")
            elif letter not in const.SCAN_ANSWER_LETTERS:
                # 26 类模型可能给出 A~D 之外的字母：不猜，交给老师
                cell_issues.append("answer_unsure")
            if confidence < conf_threshold:
                cell_issues.append(const.SCAN_LOW_CONF_ISSUE)
            items.append(
                {
                    "no": no,
                    "letter": letter,
                    "conf": round(confidence, 4),
                    "issues": _dedupe(cell_issues),
                }
            )
            if cell_issues:
                unsure.append(no)
            confidences.append(confidence)
        answers = {
            "string": "".join(item["letter"] or "-" for item in items),
            "items": items,
            "unsure": unsure,
        }
        if unsure:
            issues.append("answer_unsure")

    values = {key: scores[key]["value"] for key in const.SCAN_SCORE_KEYS}
    check = scan_ocr.check_scores(values)
    issues.extend(check["issues"])

    min_conf = min(confidences) if confidences else 0.0
    if confidences and any(scores[key]["conf"] < conf_threshold for key in const.SCAN_SCORE_KEYS):
        issues.append(const.SCAN_LOW_CONF_ISSUE)

    return {
        "ok": True,
        "reason": "",
        "message": "",
        "angle": located["angle"],
        "size": size,
        "pixelPerMm": located["pixelPerMm"],
        "locate": overlay(located, size),
        "scores": scores,
        "answers": answers,
        "check": check,
        "issues": _dedupe(issues),
        "warnings": _dedupe(warnings),
        "minConf": round(float(min_conf), 4),
        "elapsedMs": int((time.perf_counter() - started) * 1000),
    }


def blank_expected(key: str) -> bool:
    """总分格允许空白（老师可能只写各题分），其它格空白要提示。"""

    return key == "total"


def overlay(located: dict, size: dict) -> dict:
    """
    把原图坐标转成 0~1 的矩形，前端按 <img> 实际尺寸画框。

    前端只认 {x, y, w, h}，全部相对图片宽高。
    """

    width = max(1, int(size.get("width") or 1))
    height = max(1, int(size.get("height") or 1))

    def norm(rect) -> dict | None:
        if not rect:
            return None
        x0, y0, x1, y1 = rect
        return {
            "x": round(float(x0) / width, 5),
            "y": round(float(y0) / height, 5),
            "w": round(float(x1 - x0) / width, 5),
            "h": round(float(y1 - y0) / height, 5),
        }

    return {
        "bars": [
            {"x": round(bar["x"] / width, 5), "y": round(bar["y"] / height, 5),
             "w": round(bar["w"] / width, 5), "h": round(bar["h"] / height, 5)}
            for bar in located.get("bars", [])
        ],
        "score": norm(located.get("score")),
        "answers": norm(located.get("answers")),
        "scoreCells": [norm(box) for box in located.get("scoreCells", [])],
        "answerCells": [norm(box) for box in located.get("answerCells", [])],
    }


def _empty_record(gray, located: dict, issues: list[str], warnings: list[str], started: float) -> dict:
    """定位失败：仍然返回图片尺寸，界面显示原图 + 手工补录。"""

    return {
        "ok": False,
        "reason": located.get("reason") or "locate_failed",
        "message": located.get("message") or "定位失败",
        "angle": float(located.get("angle") or 0.0),
        "size": located.get("size") or {"width": gray.shape[1], "height": gray.shape[0]},
        "pixelPerMm": located.get("pixelPerMm") or 0.0,
        "locate": overlay(located, located.get("size") or {"width": gray.shape[1], "height": gray.shape[0]}),
        "scores": {},
        "answers": None,
        "check": {"sumOk": False, "sum": 0, "issues": []},
        "issues": _dedupe(issues),
        "warnings": _dedupe(warnings),
        "minConf": 0.0,
        "elapsedMs": int((time.perf_counter() - started) * 1000),
    }


def _dedupe(items: list[str]) -> list[str]:
    """去重但保序（同一个问题只报一次）。"""

    seen: list[str] = []
    for item in items:
        text = str(item or "")
        if text and text not in seen:
            seen.append(text)
    return seen
