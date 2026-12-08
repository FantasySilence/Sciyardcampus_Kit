# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 工具注册与自检：三个工具都能注册、check 都有明确答复    #
# ================================================================== #
# 测试成绩登记曾是占位工具（check 返回 NOT_IMPLEMENTED），现在已实现：
# check 返回 available=true 与模型状态；这里同时守住“未知动作要报错”。

from __future__ import annotations

import pytest

from scikit.tools import exam_scores

TOOLS = ["export", "regular_scores", "exam_scores"]


@pytest.mark.parametrize("tool_id", TOOLS)
def test_tool_is_registered(api, tool_id: str) -> None:
    """三个工具都在注册表里。"""

    result = api.tool_manifests()
    assert result["ok"] is True
    ids = [item["id"] for item in result["data"]]
    assert tool_id in ids


def test_exam_scores_check_reports_models(api) -> None:
    """测试成绩登记的 check 报告两个模型的加载状态。"""

    result = api.tool_call("exam_scores", "check")
    assert result["ok"] is True
    data = result["data"]
    assert data["available"] is True
    assert set(data["models"]) == {"digits", "letters"}
    assert data["models"]["digits"]["classes"] == 10
    assert data["models"]["letters"]["classes"] == 26


def test_exam_scores_manifest_actions(api) -> None:
    """manifest 里列出的动作都在处理器表里。"""

    manifest = exam_scores.MANIFEST.to_dict()
    ids = {item["id"] for item in manifest["actions"]}
    assert ids <= set(exam_scores.HANDLERS)
    assert {"check", "pick_files", "start_recognize", "start_export"} <= ids


@pytest.mark.parametrize("tool_id", TOOLS)
def test_unknown_action_is_rejected(api, tool_id: str) -> None:
    """未知动作统一返回 UNKNOWN_ACTION，不吞掉。"""

    result = api.tool_call(tool_id, "definitely-not-an-action")
    assert result["ok"] is False
    assert result["error"]["code"] == "UNKNOWN_ACTION"
