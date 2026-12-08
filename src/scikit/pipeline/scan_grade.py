# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 选择题自动评分：标准答案 + 学生答案格 → 得分与对错    #
# ================================================================== #
# 规则（老师确认过的口径）：
#   - 标准答案是老师粘进界面的字符串，非字母一律忽略，只认 A~D；
#   - 每题分值可设，默认 2 分；判过的题数 × 分值 = 这部分满分；
#   - 学生答案与标准答案一致 → 对；写了但不一样 → 错；格子空着 → 算错（0 分），
#     但单独标出来（可能是没写，也可能是没认出来）；
#   - 认成 A~D 之外的字母 → 不判对错，标“需要人工确认”，不计入得分也不计入错题；
#   - **答案分优先**：算出来的分就是“单选”的最终分；手写分保留做对比，
#     两者不一致标 score_conflict（老师只复核冲突的卷）。
#
# 这里只做纯计算，不读写文件、不碰 UI：批次文档与动作层负责存取。

from __future__ import annotations

from scikit import const


def normalize_key(text: str, count: int = const.SCAN_ANSWER_COUNT) -> dict:
    """
    把老师粘进来的答案串规整成 20 个 A~D。

    返回 {answers, given, complete, stray}：
    - answers：规整后的字符串（可能短于 20）；
    - stray：出现了但不是 A~D 的字母（例如题目有 5 个选项时的 E），用来提示。
    """

    letters: list[str] = []
    stray: list[str] = []
    for char in str(text or ""):
        upper = char.upper()
        if upper in const.SCAN_KEY_LETTERS:
            letters.append(upper)
        elif upper.isascii() and upper.isalpha():
            if upper not in stray:
                stray.append(upper)
    letters = letters[:count]
    return {
        "answers": "".join(letters),
        "given": len(letters),
        "complete": len(letters) >= count,
        "stray": stray,
    }


def blank_key(points: int = const.SCAN_KEY_POINTS_DEFAULT) -> dict:
    """没有设置答案时的空答案键（前端据此显示“未设置”）。"""

    return {"answers": "", "given": 0, "complete": False, "stray": [], "points": int(points)}


def grade(answers: dict | None, key: str, points: int) -> dict | None:
    """
    判一份卷的选择题。

    answers：scan_page 产出的 {"items": [{no, letter, conf, issues}], ...}
    key：规整后的标准答案（长度 ≤ 20，第 n 位对应第 n 题）
    """

    if not key:
        return None
    items = []
    if isinstance(answers, dict):
        items = [item for item in (answers.get("items") or []) if isinstance(item, dict)]

    correct: list[int] = []
    wrong: list[int] = []
    blank: list[int] = []
    unsure: list[int] = []
    judged = 0
    total = int(points) * len(key)

    for index, expected in enumerate(key, start=1):
        item = items[index - 1] if index - 1 < len(items) else {}
        letter = str(item.get("letter") or "").upper()
        if not letter:
            # 空着：算错（0 分），但单独标出来，可能是没写也可能是没认到
            blank.append(index)
            judged += 1
            continue
        if letter not in const.SCAN_KEY_LETTERS:
            # 26 类模型给出的 E~Z：不判对错，交给老师看原图
            unsure.append(index)
            continue
        judged += 1
        if letter == expected:
            correct.append(index)
        else:
            wrong.append(index)

    score = len(correct) * int(points)
    return {
        "points": int(points),
        "keyLength": len(key),
        "maxScore": total,
        "score": int(score),
        "correct": correct,
        "wrong": wrong,
        "blank": blank,
        "unsure": unsure,
        "judged": judged,
        "conflict": False,
        "handwritten": None,
    }


def apply(page: dict, key_doc: dict | None, points: int | None = None) -> dict:
    """
    把评分结果写进一页记录，并重算求和校验。

    - page["grade"] 存评分明细；没有答案键时为 None；
    - page["scores"]["choice"] 保留识别到的手写分（手写分），最终分看 grade.score；
    - page["check"] 用“答案优先”的分数重算（答案分替代单选分）。
    """

    key = ""
    if isinstance(key_doc, dict):
        key = str(key_doc.get("answers") or "")
        if points is None:
            points = int(key_doc.get("points") or const.SCAN_KEY_POINTS_DEFAULT)
    points = int(points if points is not None else const.SCAN_KEY_POINTS_DEFAULT)

    result = grade(page.get("answers"), key, points) if key else None
    choice = (page.get("scores") or {}).get("choice") or {}
    handwritten = None if choice.get("blank") else choice.get("value")
    if result is not None:
        result["handwritten"] = handwritten
        result["conflict"] = handwritten is not None and int(handwritten) != result["score"]
    page["grade"] = result
    page["check"] = check_of(page)
    return page


def effective_values(page: dict) -> dict:
    """
    各分值格“最终采用”的分：单选题优先用答案分，其余用手写分。

    空白格按 0 参与求和，但返回的 blank 集合保留，界面仍显示“没写”。
    """

    scores = page.get("scores") or {}
    values: dict[str, int] = {}
    for key in const.SCAN_SCORE_KEYS:
        item = scores.get(key) or {}
        values[key] = int(item.get("value") or 0)
    graded = page.get("grade")
    if isinstance(graded, dict) and graded.get("keyLength"):
        values["choice"] = int(graded.get("score") or 0)
    return values


def check_of(page: dict) -> dict:
    """按“答案优先”的分数重算求和校验（前四项之和 = 总分）。"""

    values = effective_values(page)
    parts = [values[key] for key in const.SCAN_CHECK_KEYS]
    total = values.get("total")
    sum_ok = total is not None and int(sum(parts)) == int(total)
    issues = [] if sum_ok else ["sum_mismatch"]
    return {"sumOk": bool(sum_ok), "sum": int(sum(parts)), "issues": issues}


def issues_of(page: dict) -> list[str]:
    """
    评分相关的问题码，供动作层合并进整卷问题清单。

    - answer_wrong：学生答案与标准答案不一致（不是错误提示，只是便于筛选）
    - answer_blank：格子空着（算 0 分）
    - answer_unsure：认成 E~Z，未判定
    - score_conflict：手写单选分与答案分不一致
    """

    graded = page.get("grade")
    if not isinstance(graded, dict):
        return []
    issues: list[str] = []
    if graded.get("wrong"):
        issues.append(const.SCAN_ANSWER_WRONG)
    if graded.get("blank"):
        issues.append(const.SCAN_ANSWER_BLANK)
    if graded.get("unsure"):
        issues.append("answer_unsure")
    if graded.get("conflict"):
        issues.append(const.SCAN_CONFLICT_ISSUE)
    return issues
