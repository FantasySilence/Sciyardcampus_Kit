# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 平时成绩登记的设置 schema                             #
# ================================================================== #
# 只保留抓取成绩表必需的设备 / 抓取 / OCR 三组：
#   - 设备：adb 路径、序列号、连接地址（与采集导出互不影响）；
#   - 抓取：抓几屏、每屏滚多少、等多久、学号最少几位；
#   - OCR：tesseract 路径、语言、参数、超时。
# 默认值来自 const.DEFAULT_REGULAR_SCORES_SETTINGS，范围来自
# const.REGULAR_SCORES_FIELD_LIMITS。

from __future__ import annotations

from scikit import const
from scikit.platform.schema import Field, Group, SettingsSchema

D = const.DEFAULT_REGULAR_SCORES_SETTINGS


def field(
    key: str,
    label: str,
    type_: str,
    default,
    *,
    hint: str = "",
    pick: str = "dir",
    options: list[dict] | None = None,
) -> Field:
    """按 const.REGULAR_SCORES_FIELD_LIMITS 补上 min/max/step/digits/unit。"""

    rule = const.REGULAR_SCORES_FIELD_LIMITS.get(key)
    kwargs: dict = {"hint": hint, "pick": pick, "options": options}
    if rule is not None:
        minimum, maximum, step, digits, unit = rule
        kwargs.update(min=minimum, max=maximum, step=step, digits=digits, unit=unit)
    return Field(key, label, type_, default, **kwargs)


SCHEMA = SettingsSchema(
    version=const.SETTINGS_SCHEMA_VERSION,
    groups=[
        Group(
            "device",
            "regularScores.settings.device",
            [
                field(
                    "device.adbPath",
                    "export.field.adbPath",
                    "path",
                    D["device"]["adbPath"],
                    pick="file",
                    hint="export.hint.adbPath",
                ),
                field(
                    "device.serial",
                    "export.field.serial",
                    "string",
                    D["device"]["serial"],
                ),
                field(
                    "device.connectAddress",
                    "export.field.connectAddress",
                    "string",
                    D["device"]["connectAddress"],
                    hint="export.hint.connectAddress",
                ),
            ],
        ),
        Group(
            "capture",
            "regularScores.settings.capture",
            [
                field(
                    "capture.screens",
                    "regularScores.field.screens",
                    "int",
                    D["capture"]["screens"],
                    hint="regularScores.hint.screens",
                ),
                field(
                    "capture.scrollRatio",
                    "regularScores.field.scrollRatio",
                    "float",
                    D["capture"]["scrollRatio"],
                    hint="regularScores.hint.scrollRatio",
                ),
                field(
                    "capture.settle",
                    "regularScores.field.settle",
                    "float",
                    D["capture"]["settle"],
                    hint="regularScores.hint.settle",
                ),
                field(
                    "capture.sidMinLen",
                    "regularScores.field.sidMinLen",
                    "int",
                    D["capture"]["sidMinLen"],
                    hint="regularScores.hint.sidMinLen",
                ),
            ],
        ),
        Group(
            "ocr",
            "regularScores.settings.ocr",
            [
                field(
                    "ocr.tesseractPath",
                    "export.field.tesseractPath",
                    "path",
                    D["ocr"]["tesseractPath"],
                    pick="file",
                    hint="export.hint.tesseractPath",
                ),
                field("ocr.lang", "export.field.ocrLang", "string", D["ocr"]["lang"]),
                field("ocr.config", "export.field.ocrConfig", "string", D["ocr"]["config"]),
                field("ocr.timeout", "export.field.ocrTimeout", "int", D["ocr"]["timeout"]),
            ],
        ),
    ],
)