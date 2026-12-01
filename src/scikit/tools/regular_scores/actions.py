# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩登记的动作：名单、抓取、同步、预览、导出        #
# ================================================================== #
# 约定（与采集导出工具一致）：
#   - 长任务只创建 job 并返回 jobId，不在这里阻塞；
#   - 参数先同步校验，错误立刻以 AppError 返回；
#   - 抓取结果落盘成“临时表格”，老师确认后才由 sync 写进名单。

from __future__ import annotations

import base64
import uuid
from datetime import datetime

from scikit import const
from scikit.device import create_device
from scikit.errors import AppError
from scikit.pipeline import roster, score_sheet, scoreboard
from scikit.pipeline.defaults import Tuning
from scikit.pipeline.ocr import TesseractOcr
from scikit.platform import params
from scikit.platform.schema import get_path

from . import match, repo


# ================================================================== #
# @Description: 公共工具函数                                           #
# ================================================================== #
def _settings(ctx) -> dict:
    """读取本工具当前设置（已按 schema 清洗）。"""

    return ctx.settings("regular_scores")


def _tuning(settings: dict) -> Tuning:
    """从设置生成算法参数；缺项自动回落到 const.DEFAULT_TUNING。"""

    return Tuning.from_settings(settings)


def _ocr(settings: dict, tuning: Tuning, paths) -> TesseractOcr:
    """按设置创建 OCR 客户端。"""

    return TesseractOcr(
        str(get_path(settings, "ocr.tesseractPath", "") or ""),
        paths.tmp_dir,
        timeout=tuning.ocr_timeout,
    )


def _now() -> str:
    """本地时间 ISO 字符串。"""

    return datetime.now().isoformat(timespec="microseconds")


def _apply_names(rows: list[dict], classes: list[dict]) -> None:
    """
    按学号把名单里的姓名填到临时表格。

    成绩表的姓名不参与识别（OCR 认中文名容易错），预览要显示的姓名一律来自名单；
    名单里没有的学号就不显示姓名，交给老师在“名单里没有的 N 行”里核对。
    """

    names = match.roster_names(classes)
    for row in rows:
        row["name"] = names.get(str(row.get("sid") or ""), "")


def _state(ctx) -> dict:
    """一次返回名单 + 临时表格 + 合计，前端刷新只调这一个动作。"""

    classes = repo.load_classes(ctx)
    batch = repo.load_batch(ctx)
    # 每次都按学号刷新姓名：名单刚导入/改过也能立刻显示正确姓名
    _apply_names(batch.get("rows", []), classes)
    for row in batch.get("rows", []):
        if not row.get("sid"):
            row["review"] = True
    return {
        "classes": repo.public_classes(classes),
        "batch": batch,
        "totals": repo.totals(classes),
    }


# ================================================================== #
# @Description: 班级名单                                               #
# ================================================================== #
def classes_get_action(payload: dict, ctx) -> dict:
    """读取全部班级名单与当前临时表格。"""

    return _state(ctx)


def pick_roster_action(payload: dict, ctx) -> dict:
    """弹出系统文件选择框，选中后直接导入。"""

    window = getattr(ctx.runtime, "window", None)
    if window is None:
        raise AppError(
            "NO_WINDOW",
            "窗口还没有就绪，无法弹出文件选择框",
            "请稍等片刻重试，或在名单区直接拖入文件",
        )
    import webview

    try:
        result = window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=("班级名单 (*.xlsx;*.xlsm;*.csv;*.txt)", "所有文件 (*.*)"),
        )
    except Exception as error:  # noqa: BLE001 - 不同后端实现差异较大
        raise AppError("DIALOG_FAILED", "无法打开文件选择框", str(error)) from error

    paths = [str(item) for item in (result or [])]
    if not paths:
        return {"cancelled": True, **_state(ctx)}

    return {**_import_files(ctx, paths, payload), "cancelled": False}


def import_roster_action(payload: dict, ctx) -> dict:
    """
    导入名单文件。

    payload.paths：绝对路径列表（原生选择框或测试用）；
    payload.files：{"name", "dataBase64"} 列表（前端 <input type=file> 兜底）；
    payload.className：可选，强制统一班级名（一份文件里多个班时自动加序号）；
    payload.replace：同名班级整体替换（默认合并）。
    """

    raw_paths = payload.get("paths") or []
    if isinstance(raw_paths, str):
        raw_paths = [raw_paths]
    paths = [str(item) for item in raw_paths]
    if paths:
        return _import_files(ctx, paths, payload)

    files = payload.get("files") or []
    if not isinstance(files, list) or not files:
        raise AppError("INVALID_INPUT", "请选择至少一个名单文件")
    return _import_bytes(ctx, files, payload)


def _import_files(ctx, paths: list[str], payload: dict) -> dict:
    """按绝对路径导入（原生选择框走这里）。"""

    className = params.text(payload, "className")
    replace = params.boolean(payload, "replace", default=False)

    incoming: list[dict] = []
    errors: list[str] = []
    for value in paths:
        try:
            incoming.extend(roster.parse_roster(value))
        except AppError as error:
            errors.append(f"{_basename(value)}：{error.message}")
    return _store_import(ctx, incoming, errors, className=className, replace=replace)


def _import_bytes(ctx, files: list[dict], payload: dict) -> dict:
    """按内存中的文件内容导入（前端 <input type=file> 走这里）。"""

    className = params.text(payload, "className")
    replace = params.boolean(payload, "replace", default=False)

    incoming: list[dict] = []
    errors: list[str] = []
    tmp_dir = ctx.paths.tmp_dir
    tmp_dir.mkdir(parents=True, exist_ok=True)

    for item in files:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "名单")
        suffix = _suffix(name)
        if suffix not in const.ROSTER_SUFFIXES:
            errors.append(f"{name}：不支持的格式")
            continue
        try:
            data = base64.b64decode(str(item.get("dataBase64") or ""), validate=True)
        except Exception:  # noqa: BLE001 - 解码失败只影响这个文件
            errors.append(f"{name}：内容不是有效的 base64")
            continue
        target = tmp_dir / f"roster-{uuid.uuid4().hex}{suffix}"
        try:
            target.write_bytes(data)
            # 用原始文件名定班级名，否则会显示成 roster-3f2a…
            incoming.extend(roster.parse_roster(target, display_name=name))
        except (AppError, OSError) as error:
            message = getattr(error, "message", str(error))
            errors.append(f"{name}：{message}")
        finally:
            try:
                target.unlink()
            except OSError:
                pass

    return _store_import(ctx, incoming, errors, className=className, replace=replace)


def _store_import(
    ctx,
    incoming: list[dict],
    errors: list[str],
    *,
    className: str,
    replace: bool,
) -> dict:
    """把解析结果并入名单并保存。"""

    if not incoming:
        hint = "；".join(errors) if errors else "请确认表格里有“学号”和“姓名”两列"
        raise AppError("ROSTER_EMPTY", "没有从名单里解析出学生", hint)

    if className:
        # 一份文件里拆出多个班时，依次加序号，避免同名互相覆盖
        for position, item in enumerate(incoming, start=1):
            item["name"] = className if len(incoming) == 1 else f"{className}-{position}"

    classes = repo.load_classes(ctx)
    merged = roster.merge_classes(classes, incoming, replace=replace)

    # 补 id：已有班级沿用，新班级生成
    existing = {item["name"]: item for item in classes}
    now = _now()
    for item in merged:
        old = existing.get(item["name"])
        item["id"] = old["id"] if old else uuid.uuid4().hex[:12]
        item["createdAt"] = old["createdAt"] if old else now
        item["updatedAt"] = now
        for student in item.get("students", []):
            if not student.get("source"):
                student["source"] = "roster"

    repo.save_classes(ctx, merged)
    state = _state(ctx)
    state["imported"] = [
        {"name": item["name"], "students": len(item["students"])} for item in incoming
    ]
    state["errors"] = errors
    return state


def remove_class_action(payload: dict, ctx) -> dict:
    """删除一个班级（只删名单，不动已导出的 Excel）。"""

    class_id = params.text(payload, "classId")
    if not class_id:
        raise AppError("INVALID_INPUT", "缺少班级 id")
    classes = repo.load_classes(ctx)
    kept = [item for item in classes if item.get("id") != class_id]
    if len(kept) == len(classes):
        raise AppError("CLASS_NOT_FOUND", "没有这个班级", class_id)
    repo.save_classes(ctx, kept)
    return _state(ctx)


def clear_classes_action(payload: dict, ctx) -> dict:
    """清空全部班级名单。"""

    repo.save_classes(ctx, [])
    return _state(ctx)


# ================================================================== #
# @Description: 抓取成绩管理界面                                       #
# ================================================================== #
def start_fetch_action(payload: dict, ctx) -> dict:
    """创建抓取任务：连续截 N 屏 + OCR，结果落成临时表格。"""

    settings = _settings(ctx)
    tuning = _tuning(settings)
    paths = ctx.paths
    screens = params.integer(
        payload,
        "screens",
        default=int(get_path(settings, "capture.screens", const.DEFAULT_TUNING["score_screens"])),
        minimum=0,
        maximum=50,
        label="抓取屏数",
    )
    scroll_ratio = float(
        get_path(settings, "capture.scrollRatio", const.DEFAULT_TUNING["score_scroll_ratio"])
    )
    settle = float(get_path(settings, "capture.settle", const.DEFAULT_TUNING["score_settle"]))
    sid_min = int(
        get_path(settings, "capture.sidMinLen", const.DEFAULT_TUNING["score_sid_min_len"])
    )
    lang = str(get_path(settings, "ocr.lang", const.DEFAULT_TUNING["ocr_lang"]))
    config = str(get_path(settings, "ocr.config", const.DEFAULT_TUNING["ocr_config"]))

    classes = repo.load_classes(ctx)
    lengths = repo.sid_lengths(classes)
    numeric = repo.numeric_sids(classes)

    def run(job, reporter) -> dict:
        device = create_device(settings, tuning, reporter)
        try:
            ocr = _ocr(settings, tuning, paths)
            batch = scoreboard.capture_scores(
                device,
                ocr,
                paths,
                tuning,
                reporter,
                screens=screens,
                scroll_ratio=scroll_ratio,
                settle=settle,
                sid_min_len=sid_min,
                lang=lang,
                config=config,
                sid_lengths=lengths or None,
                numeric_sids=numeric,
            )
        finally:
            try:
                device.close()
            except Exception:  # noqa: BLE001 - 关闭失败不影响结果
                pass

        batch["createdAt"] = _now()
        # 姓名不从 OCR 取：按学号从名单补，预览里显示的姓名一定是名单里的
        _apply_names(batch.get("rows", []), classes)
        saved = repo.save_batch(ctx, batch)
        return {
            "batchId": saved["id"],
            "rows": len(saved["rows"]),
            "screens": len(saved["screens"]),
            "warnings": saved["warnings"],
        }

    title = f"抓取成绩表（{screens} 屏）"
    return {"jobId": ctx.jobs.start("score_fetch", title, run)}


def batch_get_action(payload: dict, ctx) -> dict:
    """只取临时表格（姓名按学号从名单补上）。"""

    batch = repo.load_batch(ctx)
    _apply_names(batch.get("rows", []), repo.load_classes(ctx))
    return {"batch": batch}


def batch_update_action(payload: dict, ctx) -> dict:
    """
    修改临时表格：老师手工修正 OCR 结果后再同步。

    payload.rows: [{"id", "sid"?, "name"?, "cells"?: {"第N次作业": true}}]
                  cells 里出现的列会被整体替换，没出现的保持原样
    payload.remove: [行 id]，从表格里删掉
    """

    batch = repo.load_batch(ctx)
    remove = {str(item) for item in (payload.get("remove") or [])}
    updates = payload.get("rows") or []
    if not isinstance(updates, list):
        raise AppError("INVALID_INPUT", "rows 必须是数组")

    index = {row["id"]: row for row in batch["rows"]}
    for update in updates:
        if not isinstance(update, dict):
            continue
        row = index.get(str(update.get("id") or ""))
        if row is None:
            raise AppError("ROW_NOT_FOUND", "临时表格里没有这一行", str(update.get("id")))
        for field in ("sid", "name"):
            if field in update:
                row[field] = str(update[field] or "").strip()
        if isinstance(update.get("cells"), dict):
            cells = dict(row.get("cells") or {})
            for label, value in update["cells"].items():
                text = str(label or "").strip()
                if text:
                    cells[text] = bool(value)
            row["cells"] = cells
            row["done"] = any(cells.values())
        # 手工改过的行不再提示需要确认
        row["review"] = False

    if remove:
        batch["rows"] = [row for row in batch["rows"] if row["id"] not in remove]

    # 列顺序跟着表格里的格子走（sort_columns 内部会去重，避免列重复）
    batch["columns"] = repo.sort_columns(
        list(batch.get("columns") or []) + repo._columns_from_rows(batch["rows"])
    )
    repo.save_batch(ctx, batch)
    batch = repo.load_batch(ctx)
    _apply_names(batch.get("rows", []), repo.load_classes(ctx))
    return {"batch": batch}


def batch_clear_action(payload: dict, ctx) -> dict:
    """清空临时表格（名单不受影响）。"""

    repo.save_batch(ctx, repo.empty_batch())
    return {"batch": repo.load_batch(ctx)}


# ================================================================== #
# @Description: 同步进名单                                             #
# ================================================================== #
def sync_action(payload: dict, ctx) -> dict:
    """
    按学号 + 姓名把临时表格写回班级名单，只登记完成与否。

    payload.onlyDone：只登记“已完成”的行（默认 false，按界面上的状态如实登记）
    payload.classIds：只同步这些班级（默认全部）
    """

    only_done = params.boolean(payload, "onlyDone", default=False)
    raw_ids = payload.get("classIds") or []
    if not isinstance(raw_ids, list):
        raise AppError("INVALID_INPUT", "classIds 必须是数组")
    class_ids = [str(item) for item in raw_ids if str(item)]

    classes = repo.load_classes(ctx)
    if not classes:
        raise AppError("NO_CLASSES", "还没有导入班级名单", "请先上传班级名单再同步")
    batch = repo.load_batch(ctx)
    if not batch["rows"]:
        raise AppError("SCORE_TABLE_EMPTY", "临时表格是空的", "请先抓取成绩管理界面")

    result = match.sync(
        classes, batch["rows"], only_done=only_done, class_ids=class_ids or None
    )
    now = _now()
    touched = set(class_ids) if class_ids else {item["id"] for item in classes}
    for item in result["classes"]:
        if item["id"] in touched:
            item["updatedAt"] = now
    repo.save_classes(ctx, result["classes"])

    state = _state(ctx)
    state["report"] = result["report"]
    return state


def set_done_action(payload: dict, ctx) -> dict:
    """
    老师手工改某个学生某次作业的完成状态。

    payload.label：第N次作业；不传则把这个学生所有作业列一起改
    """

    class_id = params.text(payload, "classId")
    if not class_id:
        raise AppError("INVALID_INPUT", "缺少班级 id")
    sid = params.text(payload, "sid")
    name = params.text(payload, "name")
    if not sid and not name:
        raise AppError("INVALID_INPUT", "缺少学号或姓名")
    done = params.boolean(payload, "done", default=True)
    label = params.text(payload, "label")

    classes = repo.load_classes(ctx)
    if label:
        match.set_cell(classes, class_id, sid, name, label, done)
    else:
        match.set_done(classes, class_id, sid, name, done)
    for item in classes:
        if item["id"] == class_id:
            item["updatedAt"] = _now()
    repo.save_classes(ctx, classes)
    return _state(ctx)


# ================================================================== #
# @Description: 预览 / 导出                                            #
# ================================================================== #
def preview_action(payload: dict, ctx) -> dict:
    """给前端渲染表格：班级 + 学生 + 统计（只读，不落盘）。"""

    classes = repo.load_classes(ctx)
    raw_ids = payload.get("classIds") or []
    if isinstance(raw_ids, list) and raw_ids:
        selected = {str(item) for item in raw_ids}
        classes = [item for item in classes if item.get("id") in selected]
    return {
        "classes": repo.public_classes(classes),
        "totals": repo.totals(classes),
        "filename": score_sheet.default_filename(),
    }


def start_export_action(payload: dict, ctx) -> dict:
    """按班级名单生成 Excel。"""

    classes = repo.load_classes(ctx)
    raw_ids = payload.get("classIds") or []
    if isinstance(raw_ids, list) and raw_ids:
        selected = {str(item) for item in raw_ids}
        classes = [item for item in classes if item.get("id") in selected]
    if not classes:
        raise AppError("NOTHING_TO_EXPORT", "还没有可导出的班级名单")

    filename = params.text(payload, "filename") or score_sheet.default_filename()
    filename = ctx.paths.safe_filename(filename)
    overwrite = params.boolean(payload, "overwrite", default=False)

    target = ctx.paths.score_path(filename)
    if target.exists() and not overwrite:
        raise AppError("FILE_EXISTS", "同名 Excel 已存在", target.name)

    def run(job, reporter) -> dict:
        return score_sheet.build(ctx.paths, classes, filename, reporter, overwrite=True)

    title = f"导出 {filename}"
    return {"jobId": ctx.jobs.start("score_export", title, run)}


# ================================================================== #
# @Description: 内部小工具                                             #
# ================================================================== #
def _basename(path: str) -> str:
    """取文件名（错误提示里用短路径更容易看）。"""

    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def _suffix(name: str) -> str:
    """取小写扩展名（含点）。"""

    lowered = str(name or "").lower()
    position = lowered.rfind(".")
    return lowered[position:] if position >= 0 else ""