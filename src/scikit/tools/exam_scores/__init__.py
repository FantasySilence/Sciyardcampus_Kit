# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩登记工具：扫描得分表 → 逐页复核 → 导出 Excel   #
# ================================================================== #
# 当前实现：
#   1. 上传试卷第一页的扫描件（一张 = 一份卷）；
#   2. 后台逐张识别：定位左右黑条 → 切出 5 个分值格 + 20 个答案格；
#   3. 左侧栏显示识别结果，右侧栏显示原图与定位框，老师可逐格改；
#   4. 确认后导出 Excel（明细 + 答题卡 + 汇总）。
# 识别模型是用户自己训练的 CNN（见 pipeline/cnn.py 与 assets/*.pkl）。

from __future__ import annotations

from scikit.platform.registry import ToolManifest

from .actions import HANDLERS
from .schema import SCHEMA

MANIFEST = ToolManifest(
    id="exam_scores",
    name_key="examScores.name",
    description_key="examScores.description",
    icon="exam",
    order=30,
    version="1.0.0",
    schema=SCHEMA,
    actions=[
        {"id": "check", "labelKey": "examScores.action.check"},
        {"id": "set_answer_key", "labelKey": "examScores.action.setKey"},
        {"id": "pick_files", "labelKey": "examScores.action.pickFiles"},
        {"id": "start_recognize", "labelKey": "examScores.action.recognize"},
        {"id": "start_export", "labelKey": "examScores.action.export"},
    ],
)

LEGACY = None

__all__ = ["HANDLERS", "LEGACY", "MANIFEST", "SCHEMA"]
