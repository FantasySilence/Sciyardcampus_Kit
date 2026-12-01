# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩登记工具：上传名单 → 抓取成绩界面 → 同步 → 导出 #
# ================================================================== #
# 这个工具只登记“完成 / 未完成”，不统计分数：
#   - 名单：可上传多个 xlsx / csv，一个文件里多个班级也能拆开；
#   - 抓取：从模拟器的成绩管理界面连续截屏 + OCR，生成临时表格；
#   - 同步：按学号 + 姓名把临时表格对回名单，只写完成状态；
#   - 导出：生成 Excel（汇总 + 每班一张表）。

from __future__ import annotations

from scikit.platform.registry import ToolManifest

from .actions import (
    batch_clear_action,
    batch_get_action,
    batch_update_action,
    classes_get_action,
    clear_classes_action,
    import_roster_action,
    pick_roster_action,
    preview_action,
    remove_class_action,
    set_done_action,
    start_export_action,
    start_fetch_action,
    sync_action,
)
from .schema import SCHEMA

MANIFEST = ToolManifest(
    id="regular_scores",
    name_key="regularScores.name",
    description_key="regularScores.description",
    icon="regular",
    order=30,
    version="1.0.0",
    schema=SCHEMA,
    actions=[
        {"id": "import_roster", "labelKey": "regularScores.action.import"},
        {"id": "start_fetch", "labelKey": "regularScores.action.fetch"},
        {"id": "sync", "labelKey": "regularScores.action.sync"},
        {"id": "start_export", "labelKey": "regularScores.action.export"},
    ],
)

HANDLERS = {
    "classes_get": classes_get_action,
    "pick_roster": pick_roster_action,
    "import_roster": import_roster_action,
    "remove_class": remove_class_action,
    "clear_classes": clear_classes_action,
    "start_fetch": start_fetch_action,
    "batch_get": batch_get_action,
    "batch_update": batch_update_action,
    "batch_clear": batch_clear_action,
    "sync": sync_action,
    "set_done": set_done_action,
    "preview": preview_action,
    "start_export": start_export_action,
}

LEGACY = None