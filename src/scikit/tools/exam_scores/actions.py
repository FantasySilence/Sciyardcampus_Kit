# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩登记的动作：上传扫描件、识别、复核、导出        #
# ================================================================== #
# 约定（与采集导出 / 平时成绩登记一致）：
#   - 长任务只创建 job 并返回 jobId，不在这里阻塞；
#   - 参数先同步校验，错误立刻以 AppError 返回；
#   - 识别结果落成“批次 JSON”，老师确认后才计入导出；
#   - 一张扫描件 = 一份卷，图片存 resources/scan_pages/<批次id>/<序号>.png。

from __future__ import annotations

import base64
from datetime import datetime

from PIL import Image, ImageOps

from scikit import const
from scikit.errors import AppError
from scikit.pipeline import scan_grade, scan_page, scan_sheet
from scikit.platform import params
from scikit.platform.schema import get_path

from . import repo


# ================================================================== #
# @Description: 公共工具函数                                          #
# ================================================================== #
def _settings(ctx) -> dict:
    """读取本工具当前设置（已按 schema 清洗）。"""

    return ctx.settings("exam_scores")


def _tuning(settings: dict) -> dict:
    """把设置摊平成识别参数，缺项回落 const 默认值。"""

    return {
        "conf_threshold": float(
            get_path(settings, "recognize.confThreshold", const.SCAN_CONF_DEFAULT)
        ),
        "inset": float(get_path(settings, "recognize.inset", const.SCAN_INSET_DEFAULT)),
        "answer_inset": float(
            get_path(settings, "recognize.answerInset", const.SCAN_ANSWER_INSET_DEFAULT)
        ),
        "read_answers": bool(get_path(settings, "recognize.readAnswers", True)),
    }


def _now() -> str:
    """本地时间 ISO 字符串。"""

    return datetime.now().isoformat(timespec="microseconds")


def _state(ctx, batch: dict | None = None) -> dict:
    """一次返回批次 + 合计 + 设置，前端刷新只调这一个动作。"""

    batch = batch if batch is not None else repo.load_batch(ctx)
    return {
        "batch": batch,
        "totals": repo.totals(batch["pages"]),
        "settings": _settings(ctx),
    }


def _basename(path: str) -> str:
    """取文件名（错误提示里用短路径更容易看）。"""

    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def _ensure_batch(ctx, payload: dict) -> dict:
    """
    取当前批次；没有就按 payload.title 新建一个，并把批次 id 固定下来。

    批次 id 决定扫描件目录 resources/scan_pages/<批次id>/。
    """

    batch = repo.load_batch(ctx)
    title = params.text(payload, "title")
    if batch["pages"] or batch["id"]:
        if title and title != batch["title"]:
            batch["title"] = title
        return batch
    return {
        "id": repo.new_batch_id(),
        "title": title or f"测试成绩_{datetime.now().strftime('%Y%m%d')}",
        "createdAt": _now(),
        "updatedAt": _now(),
        "key": repo.empty_batch()["key"],
        "pages": [],
    }


# ================================================================== #
# @Description: 选择题标准答案                                        #
# ================================================================== #
def set_answer_key_action(payload: dict, ctx) -> dict:
    """
    保存选择题标准答案，并立刻给已识别的卷重判（不重新识别）。

    payload.answers：答案串，随便什么格式（"BBBAC..." / "1.B 2.B" / 多行都行），
                     非字母自动忽略，只取 A~D；
    payload.points：每题分值，默认 2（20 题 × 2 = 40，等于得分表单选上限）。
    """

    batch = repo.load_batch(ctx)
    if not batch["id"]:
        raise AppError("NO_BATCH", "还没有批次", "请先上传扫描件，再填标准答案")

    normalized = scan_grade.normalize_key(params.text(payload, "answers"))
    if not normalized["answers"]:
        raise AppError("INVALID_INPUT", "答案里没有 A~D 字母", "请粘贴 20 题的答案，例如 BBBAC…")

    points = params.integer(
        payload,
        "points",
        default=const.SCAN_KEY_POINTS_DEFAULT,
        minimum=1,
        maximum=const.SCAN_KEY_MAX_POINTS,
        label="每题分值",
    )
    normalized["points"] = points
    batch["key"] = normalized
    batch["pages"] = [_apply_grade(page, batch["key"]) for page in batch["pages"]]
    saved = repo.save_batch(ctx, batch)
    state = _state(ctx, saved)
    state["keyInfo"] = {
        "given": normalized["given"],
        "complete": normalized["complete"],
        "stray": normalized["stray"],
        "points": points,
        "regraded": sum(1 for page in saved["pages"] if page.get("grade")),
    }
    return state


def clear_answer_key_action(payload: dict, ctx) -> dict:
    """清掉标准答案：评分明细一并清空，分数回到“手写分为准”。"""

    batch = repo.load_batch(ctx)
    batch["key"] = repo.empty_batch()["key"]
    batch["pages"] = [_apply_grade(page, None) for page in batch["pages"]]
    saved = repo.save_batch(ctx, batch)
    return _state(ctx, saved)


# ================================================================== #
# @Description: 可用性 / 状态                                          #
# ================================================================== #
def check_action(payload: dict, ctx) -> dict:
    """
    自检：模型文件在不在、能不能跑一格。

    这里不再返回 NOT_IMPLEMENTED —— 测试成绩登记已经可用。
    """

    from scikit.pipeline import cnn

    models = {}
    for kind, loader in (("digits", cnn.digit_model), ("letters", cnn.letter_model)):
        try:
            model = loader()
            models[kind] = {"ok": True, "classes": len(model.labels)}
        except AppError as error:
            models[kind] = {"ok": False, "code": error.code, "message": error.message}
    return {
        "available": all(item["ok"] for item in models.values()),
        "models": models,
        "assetDir": str(cnn.asset_dir()),
    }


def state_action(payload: dict, ctx) -> dict:
    """读取批次现状（前端首屏与刷新都调它）。"""

    return _state(ctx)


# ================================================================== #
# @Description: 上传扫描件                                            #
# ================================================================== #
def pick_files_action(payload: dict, ctx) -> dict:
    """弹系统文件选择框（可多选），选中后直接入库。"""

    window = getattr(ctx.runtime, "window", None)
    if window is None:
        raise AppError(
            "NO_WINDOW",
            "窗口还没有就绪，无法弹出文件选择框",
            "请稍等片刻重试，或把扫描件拖到上传区",
        )
    import webview

    try:
        result = window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=(
                "扫描件 (*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp)",
                "所有文件 (*.*)",
            ),
        )
    except Exception as error:  # noqa: BLE001 - 不同后端实现差异较大
        raise AppError("DIALOG_FAILED", "无法打开文件选择框", str(error)) from error

    paths = [str(item) for item in (result or [])]
    if not paths:
        return {"cancelled": True, **_state(ctx)}
    return {**_import_paths(ctx, paths, payload), "cancelled": False}


def import_files_action(payload: dict, ctx) -> dict:
    """
    导入扫描件。

    payload.paths：绝对路径列表（原生选择框或测试用）；
    payload.files：{"name", "dataBase64"} 列表（前端 <input type=file> 兜底）；
    payload.title：批次名（第一次上传时确定）。
    """

    raw_paths = payload.get("paths") or []
    if isinstance(raw_paths, str):
        raw_paths = [raw_paths]
    paths = [str(item) for item in raw_paths]
    if paths:
        return _import_paths(ctx, paths, payload)

    files = payload.get("files") or []
    if not isinstance(files, list) or not files:
        raise AppError("INVALID_INPUT", "请选择至少一张扫描件")
    return _import_bytes(ctx, files, payload)


def _import_paths(ctx, paths: list[str], payload: dict) -> dict:
    """按绝对路径导入。"""

    from pathlib import Path

    batch = _ensure_batch(ctx, payload)
    folder = ctx.paths.scan_page_dir(batch["id"])
    incoming: list[dict] = []
    errors: list[str] = []
    seq = max((page["seq"] for page in batch["pages"]), default=0)

    for value in paths:
        source = Path(value)
        if not source.is_file():
            errors.append(f"{_basename(value)}：文件不存在")
            continue
        if source.suffix.lower() not in const.SCAN_IMAGE_SUFFIXES:
            errors.append(f"{_basename(value)}：不支持的格式")
            continue
        try:
            data = source.read_bytes()
            page = _store_image(ctx, folder, batch, source.name, data, seq + 1)
            seq += 1
        except AppError as error:
            errors.append(f"{_basename(value)}：{error.message}")
            continue
        except OSError as error:
            errors.append(f"{_basename(value)}：{error}")
            continue
        incoming.append(page)

    return _merge_pages(ctx, batch, incoming, errors)


def _import_bytes(ctx, files: list[dict], payload: dict) -> dict:
    """按内存中的文件内容导入（前端 <input type=file> 走这里）。"""

    batch = _ensure_batch(ctx, payload)
    folder = ctx.paths.scan_page_dir(batch["id"])
    incoming: list[dict] = []
    errors: list[str] = []
    seq = max((page["seq"] for page in batch["pages"]), default=0)

    for item in files:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "扫描件")
        suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if f".{suffix}" not in const.SCAN_IMAGE_SUFFIXES:
            errors.append(f"{name}：不支持的格式")
            continue
        try:
            data = base64.b64decode(str(item.get("dataBase64") or ""), validate=True)
        except Exception:  # noqa: BLE001 - 解码失败只影响这个文件
            errors.append(f"{name}：内容不是有效的 base64")
            continue
        try:
            page = _store_image(ctx, folder, batch, name, data, seq + 1)
            seq += 1
        except AppError as error:
            errors.append(f"{name}：{error.message}")
            continue
        except OSError as error:
            errors.append(f"{name}：{error}")
            continue
        incoming.append(page)

    return _merge_pages(ctx, batch, incoming, errors)


def _store_image(ctx, folder, batch: dict, name: str, data: bytes, seq: int) -> dict:
    """
    把一张扫描件落到 resources/scan_pages/<批次id>/<序号>.png，并生成 page 记录。

    统一转存 PNG：① 媒体接口只服务 png/jpg/webp；② 手机拍照的 EXIF 旋转要落平，
    否则定位与切格全歪；③ 序号文件名排序稳定，不依赖中文/空格分隔。
    """

    if not data:
        raise AppError("EMPTY_FILE", "文件是空的", name)
    if len(data) > const.SCAN_MAX_FILE_BYTES:
        limit = const.SCAN_MAX_FILE_BYTES // (1024 * 1024)
        raise AppError("FILE_TOO_LARGE", f"文件超过 {limit} MB", name)

    target = folder / f"{seq:03d}_{_slug(name)}{const.PNG_SUFFIX}"
    try:
        with Image.open(_bytes_reader(data)) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("L", "RGB"):
                image = image.convert("RGB")
            image.save(target, format="PNG", optimize=True)
    except Exception as error:  # noqa: BLE001 - 损坏的图片不该拖垮整批
        raise AppError("IMAGE_INVALID", "无法读取这张图片", f"{name}: {error}") from error

    identity = repo.parse_identity(name)
    page = repo.normalize_page(
        {
            "id": repo.new_page_id(),
            "seq": seq,
            "file": name,
            "image": ctx.paths.rel(target),
            "sid": identity["sid"],
            "status": const.SCAN_STATUS_PENDING,
            "updatedAt": _now(),
        }
    )
    if not page["sid"] and identity["seq"] and not page["seq"]:
        page["seq"] = identity["seq"]
    return page


def _merge_pages(ctx, batch: dict, incoming: list[dict], errors: list[str]) -> dict:
    """把新导入的页并入批次并保存。"""

    if not incoming and errors:
        raise AppError("IMPORT_FAILED", "没有导入任何扫描件", "；".join(errors))
    if len(batch["pages"]) + len(incoming) > const.SCAN_MAX_PAGES:
        raise AppError(
            "TOO_MANY_PAGES",
            f"一批最多 {const.SCAN_MAX_PAGES} 张扫描件",
            "请分成多个批次，或先清空当前批次",
        )
    batch["pages"] = list(batch["pages"]) + incoming
    saved = repo.save_batch(ctx, batch)
    state = _state(ctx, saved)
    state["imported"] = len(incoming)
    state["errors"] = errors
    return state


def _slug(name: str) -> str:
    """文件名里只留安全字符（学号/序号都在文件名里时仍能看出来）。"""

    cleaned = "".join(
        char if char.isalnum() or char in "-_" else "_" for char in str(name).rsplit(".", 1)[0]
    )
    return (cleaned or "scan")[: const.MAX_NAME_LENGTH]


def _bytes_reader(data: bytes):
    """把 bytes 包成 PIL 可读的流（io.BytesIO，写清楚是内存流）。"""

    import io

    return io.BytesIO(data)


# ================================================================== #
# @Description: 识别                                                  #
# ================================================================== #
def start_recognize_action(payload: dict, ctx) -> dict:
    """
    后台任务：把还没识别的扫描件逐张认出来。

    payload.ids：只识别这些页（省略 = 全部 pending）；
    payload.force：连已识别的也重跑。
    """

    settings = _settings(ctx)
    tuning = _tuning(settings)
    batch = repo.load_batch(ctx)
    if not batch["pages"]:
        raise AppError("NO_PAGES", "还没有扫描件", "请先上传扫描件再识别")

    wanted = payload.get("ids") or []
    if not isinstance(wanted, list):
        raise AppError("INVALID_INPUT", "ids 必须是数组")
    wanted_ids = {str(item) for item in wanted}
    force = params.boolean(payload, "force", default=False)
    targets = [
        page
        for page in batch["pages"]
        if (not wanted_ids or page["id"] in wanted_ids)
        and (force or page["status"] == const.SCAN_STATUS_PENDING or page["status"] == const.SCAN_STATUS_FAILED)
    ]
    if not targets:
        raise AppError("NOTHING_TO_DO", "没有需要识别的扫描件", "全部已识别，可点「重新识别」")

    def run(job, reporter) -> dict:
        done = 0
        failed = 0
        issues = 0
        for position, page in enumerate(targets, start=1):
            reporter.check()
            reporter.progress(
                position - 1, len(targets), f"识别 {page['seq']:03d} {page['sid'] or page['file']}", "scan"
            )
            reporter.log(f"识别第 {page['seq']} 张：{page['file']}")
            try:
                outcome = _recognize_one(ctx, page, tuning, batch.get("key"))
            except AppError as error:
                reporter.log(f"  失败：{error.message} {error.detail}", "error")
                outcome = repo.normalize_page(
                    {
                        **page,
                        "status": const.SCAN_STATUS_FAILED,
                        "ok": False,
                        "issues": [error.code],
                        "updatedAt": _now(),
                    }
                )
                failed += 1
            else:
                done += 1
                if outcome["issues"]:
                    issues += 1
            # 每张都落盘：中途取消也不丢已识别结果
            current = repo.load_batch(ctx)
            current["pages"] = [
                outcome if item["id"] == page["id"] else item for item in current["pages"]
            ]
            repo.save_batch(ctx, current)
            if outcome["ok"] and outcome["scores"]:
                total = outcome["scores"].get("total", {}).get("value", 0)
                graded = outcome.get("grade")
                extra = ""
                if graded:
                    extra = f"，答案分 {graded['score']}/{graded['maxScore']}"
                    if graded.get("conflict"):
                        extra += "（与手写分不一致）"
                reporter.log(
                    f"  得分 {total}（最低置信 {outcome['minConf']:.2f}）{extra}"
                    + (f"，问题：{'、'.join(outcome['issues'])}" if outcome["issues"] else ""),
                    "warn" if outcome["issues"] else "info",
                )

        reporter.progress(len(targets), len(targets), "识别完成", "scan")
        return {"recognized": done, "failed": failed, "issues": issues, "pages": len(targets)}

    return {"jobId": ctx.jobs.start("scan_recognize", f"识别扫描件（{len(targets)} 张）", run)}


def _recognize_one(ctx, page: dict, tuning: dict, key_doc: dict | None = None) -> dict:
    """识别一张卷，并把结果整理成规范的 page 记录（有答案键就顺手判分）。"""

    source = ctx.paths.resolve_rel(page["image"])
    if not source.is_file():
        raise AppError("IMAGE_MISSING", "扫描件文件不见了", page["image"])
    record = scan_page.recognize_page(
        source,
        conf_threshold=tuning["conf_threshold"],
        inset=tuning["inset"],
        answer_inset=tuning["answer_inset"],
        read_answers=tuning["read_answers"],
    )
    status = (
        const.SCAN_STATUS_RECOGNIZED
        if record["ok"]
        else const.SCAN_STATUS_FAILED
    )
    merged = repo.normalize_page(
        {
            **page,
            **record,
            "status": status,
            "updatedAt": _now(),
        }
    )
    return _apply_grade(merged, key_doc)


def _apply_grade(page: dict, key_doc: dict | None) -> dict:
    """
    用批次的答案键给一页打分，并重算整卷问题。

    没有答案键时清掉 grade（保持“手写分为准”），有键时答案分为准。
    """

    scan_grade.apply(page, key_doc)
    _refresh_issues(page)
    return page


def recognize_page_action(payload: dict, ctx) -> dict:
    """同步识别一张卷（复核页「重新识别这张」用；只重跑这一张，很快）。"""

    page_id = params.text(payload, "id")
    if not page_id:
        raise AppError("INVALID_INPUT", "缺少扫描件 id")
    batch = repo.load_batch(ctx)
    tuning = _tuning(_settings(ctx))
    page = next((item for item in batch["pages"] if item["id"] == page_id), None)
    if page is None:
        raise AppError("PAGE_NOT_FOUND", "没有这张扫描件", page_id)
    outcome = _recognize_one(ctx, page, tuning, batch.get("key"))
    batch["pages"] = [outcome if item["id"] == page_id else item for item in batch["pages"]]
    saved = repo.save_batch(ctx, batch)
    return _state(ctx, saved)


# ================================================================== #
# @Description: 人工复核                                              #
# ================================================================== #
def page_update_action(payload: dict, ctx) -> dict:
    """
    老师改一页：学号 / 姓名 / 五个分数 / 20 个答案 / 备注 / 是否确认。

    payload.id           必填
    payload.sid, name    身份
    payload.scores       {"choice": 38, ...}（数字或空字符串；空 = 不填）
    payload.answers      "BBBAC..."（20 位；不足补空）
    payload.note
    payload.status       confirmed 表示老师已核对
    """

    page_id = params.text(payload, "id")
    if not page_id:
        raise AppError("INVALID_INPUT", "缺少扫描件 id")

    batch = repo.load_batch(ctx)
    page = next((item for item in batch["pages"] if item["id"] == page_id), None)
    if page is None:
        raise AppError("PAGE_NOT_FOUND", "没有这张扫描件", page_id)

    for field in ("sid", "name"):
        if field in payload:
            page[field] = params.text(payload, field)
    if "note" in payload:
        page["note"] = params.text(payload, "note")[: const.SCAN_NOTE_MAX_LENGTH]

    if isinstance(payload.get("scores"), dict):
        _apply_scores(page, payload["scores"])
    if "answers" in payload:
        _apply_answers(page, params.text(payload, "answers"))

    status = params.text(payload, "status")
    if status == const.SCAN_STATUS_CONFIRMED:
        page["status"] = const.SCAN_STATUS_CONFIRMED
    elif status == const.SCAN_STATUS_RECOGNIZED:
        page["status"] = const.SCAN_STATUS_RECOGNIZED
    elif status:
        raise AppError("INVALID_INPUT", "状态只能是已识别或已确认")

    page["updatedAt"] = _now()
    # 有答案键时重算选择题得分：改了答案格或改了手写单选分都要跟着变
    _apply_grade(page, batch.get("key"))
    batch["pages"] = [page if item["id"] == page_id else item for item in batch["pages"]]
    saved = repo.save_batch(ctx, batch)
    return _state(ctx, saved)


def _apply_scores(page: dict, raw_scores: dict) -> None:
    """写入老师改过的分数：逐个字段校验范围，空白保留 blank 标记。"""

    scores = dict(page.get("scores") or {})
    for key in const.SCAN_SCORE_KEYS:
        if key not in raw_scores:
            continue
        value = raw_scores[key]
        item = dict(scores.get(key) or {})
        if value is None or (isinstance(value, str) and not value.strip()):
            item.update({"raw": "", "value": 0, "blank": True, "issues": []})
        else:
            try:
                number = int(round(float(value)))
            except (TypeError, ValueError) as error:
                raise AppError("INVALID_INPUT", f"「{_score_label(key)}」必须是整数") from error
            low, high = const.SCAN_SCORE_RANGES[key]
            if number < low or number > high:
                raise AppError(
                    "INVALID_INPUT",
                    f"「{_score_label(key)}」应在 {low}~{high} 之间",
                    str(number),
                )
            item.update(
                {"raw": str(number), "value": number, "blank": False, "conf": 1.0, "issues": []}
            )
        scores[key] = item
    page["scores"] = scores


def _apply_answers(page: dict, text: str) -> None:
    """写入老师改过的答案串（不足 20 位补空，非 A~D 也保留以便发现错位）。"""

    letters = [char.upper() for char in str(text or "") if char.isalpha() or char == "-"]
    answers = dict(page.get("answers") or {})
    items = []
    for index in range(const.SCAN_ANSWER_COUNT):
        letter = letters[index] if index < len(letters) else ""
        if letter == "-":
            letter = ""
        items.append({"no": index + 1, "letter": letter, "conf": 1.0, "issues": []})
    answers["items"] = items
    answers["string"] = "".join(item["letter"] or "-" for item in items)
    answers["unsure"] = []
    page["answers"] = answers


def _recheck(page: dict) -> dict:
    """改完分数后重算求和校验（单选优先用答案分）。"""

    return scan_grade.check_of(page)


def _refresh_issues(page: dict) -> None:
    """
    老师改过之后重算整卷问题清单。

    只保留“当前仍然成立”的问题：格子里还挂着的（低置信度、范围错误、切分不确定）、
    求和校验、空白格、答案不是 A~D，以及自动评分带来的冲突/错题提示。
    旧识别留下的问题不会一直挂着吓人。
    """

    issues: list[str] = []
    for key in const.SCAN_SCORE_KEYS:
        item = (page.get("scores") or {}).get(key)
        if not item:
            continue
        issues.extend(item.get("issues") or [])
        if item.get("blank") and key != "total":
            issues.append("blank_cell")
    issues.extend((page.get("check") or {}).get("issues") or [])
    issues.extend(scan_grade.issues_of(page))

    answers = page.get("answers")
    if answers:
        for item in answers.get("items") or []:
            issues.extend(item.get("issues") or [])
            letter = str(item.get("letter") or "")
            if letter and letter not in const.SCAN_ANSWER_LETTERS:
                issues.append("answer_unsure")

    page["issues"] = _codes(issues)


def _codes(values) -> list[str]:
    """去重保序的问题码清单。"""

    seen: list[str] = []
    for value in values or []:
        code = str(value or "")[:40]
        if code and code not in seen:
            seen.append(code)
    return seen


def _score_label(key: str) -> str:
    """分数格的中文名（错误提示用）。"""

    labels = {
        "choice": "单项选择题",
        "drawing": "画图题",
        "analysis": "分析题",
        "calc": "计算题",
        "total": "总分",
    }
    return labels.get(key, key)


def remove_pages_action(payload: dict, ctx) -> dict:
    """删除若干扫描件（只删记录，不动已导出的 Excel）。"""

    raw = payload.get("ids") or []
    if not isinstance(raw, list) or not raw:
        raise AppError("INVALID_INPUT", "缺少要删除的扫描件 id")
    removed = {str(item) for item in raw}
    batch = repo.load_batch(ctx)
    batch["pages"] = [page for page in batch["pages"] if page["id"] not in removed]
    saved = repo.save_batch(ctx, batch)
    return _state(ctx, saved)


def set_title_action(payload: dict, ctx) -> dict:
    """改批次名。"""

    title = params.text(payload, "title")
    batch = repo.load_batch(ctx)
    if not batch["id"]:
        raise AppError("INVALID_INPUT", "还没有批次，请先上传扫描件")
    batch["title"] = title[: const.MAX_NAME_LENGTH]
    saved = repo.save_batch(ctx, batch)
    return _state(ctx, saved)


def batch_clear_action(payload: dict, ctx) -> dict:
    """
    清空当前批次。

    扫描件原图保留在 resources/scan_pages/（和产物一样当历史留档），
    批次记录清空后，下次上传会开一个新的批次目录。
    """

    ctx.doc_save("exam_scores", repo.BATCH_DOC, {})
    return _state(ctx, repo.empty_batch())


# ================================================================== #
# @Description: 预览 / 导出                                            #
# ================================================================== #
def preview_action(payload: dict, ctx) -> dict:
    """给前端渲染统计（只读，不落盘）。"""

    batch = repo.load_batch(ctx)
    pages = repo.exportable(batch["pages"])
    return {
        "batch": batch,
        "totals": repo.totals(batch["pages"]),
        "export": scan_sheet.totals(pages),
        "exportable": len(pages),
        "skipped": len(batch["pages"]) - len(pages),
        "hasAnswers": repo.has_answers(pages),
        "key": batch["key"],
        "filename": scan_sheet.default_filename(),
    }


def start_export_action(payload: dict, ctx) -> dict:
    """生成 Excel（明细 + 答题卡 + 汇总）。"""

    batch = repo.load_batch(ctx)
    pages = repo.exportable(batch["pages"])
    if not pages:
        raise AppError(
            "NOTHING_TO_EXPORT",
            "没有可导出的成绩",
            "请先识别并确认至少一份卷",
        )

    filename = params.text(payload, "filename") or scan_sheet.default_filename()
    filename = ctx.paths.safe_filename(filename)
    overwrite = params.boolean(payload, "overwrite", default=False)
    target = ctx.paths.scan_path(filename)
    if target.exists() and not overwrite:
        raise AppError("FILE_EXISTS", "同名 Excel 已存在", target.name)

    export_batch = {**batch, "pages": pages}

    def run(job, reporter) -> dict:
        return scan_sheet.build(ctx.paths, export_batch, filename, reporter, overwrite=True)

    return {"jobId": ctx.jobs.start("scan_export", f"导出 {filename}", run)}


HANDLERS = {
    "check": check_action,
    "state": state_action,
    "set_answer_key": set_answer_key_action,
    "clear_answer_key": clear_answer_key_action,
    "pick_files": pick_files_action,
    "import_files": import_files_action,
    "start_recognize": start_recognize_action,
    "recognize_page": recognize_page_action,
    "page_update": page_update_action,
    "remove_pages": remove_pages_action,
    "set_title": set_title_action,
    "batch_clear": batch_clear_action,
    "preview": preview_action,
    "start_export": start_export_action,
}
