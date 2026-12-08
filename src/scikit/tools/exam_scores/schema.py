# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 测试成绩登记的设置 schema                             #
# ================================================================== #
# 只有一组「识别」：置信度阈值、切格内缩比例、是否连答题卡一起认。
# 默认值来自 const.DEFAULT_SCAN_SETTINGS，范围来自 const.SCAN_FIELD_LIMITS。

from __future__ import annotations

from scikit import const
from scikit.platform.schema import Field, Group, SettingsSchema

D = const.DEFAULT_SCAN_SETTINGS


def field(key: str, label: str, type_: str, default, *, hint: str = "") -> Field:
    """按 const.SCAN_FIELD_LIMITS 补上 min/max/step/digits。"""

    rule = const.SCAN_FIELD_LIMITS.get(key)
    kwargs: dict = {"hint": hint}
    if rule is not None:
        minimum, maximum, step, digits, unit = rule
        kwargs.update(min=minimum, max=maximum, step=step, digits=digits, unit=unit)
    return Field(key, label, type_, default, **kwargs)


SCHEMA = SettingsSchema(
    version=const.SETTINGS_SCHEMA_VERSION,
    groups=[
        Group(
            "recognize",
            "examScores.settings.recognize",
            [
                field(
                    "recognize.confThreshold",
                    "examScores.field.confThreshold",
                    "float",
                    D["recognize"]["confThreshold"],
                    hint="examScores.hint.confThreshold",
                ),
                field(
                    "recognize.inset",
                    "examScores.field.inset",
                    "float",
                    D["recognize"]["inset"],
                    hint="examScores.hint.inset",
                ),
                field(
                    "recognize.answerInset",
                    "examScores.field.answerInset",
                    "float",
                    D["recognize"]["answerInset"],
                    hint="examScores.hint.answerInset",
                ),
                field(
                    "recognize.readAnswers",
                    "examScores.field.readAnswers",
                    "bool",
                    D["recognize"]["readAnswers"],
                    hint="examScores.hint.readAnswers",
                ),
            ],
        ),
    ],
)
