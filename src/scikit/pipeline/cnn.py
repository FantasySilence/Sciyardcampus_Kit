# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-08                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 手写数字 / 字母 CNN 的推理（纯 numpy 前向）            #
# ================================================================== #
# 模型来自 .temp/cnn_model（作者自己训练，DeepConvNet + Adam）：
#   - cnn_digits_params.pkl  MNIST，10 类（0~9）
#   - cnn_letter_params.pkl  EMNIST 字母，26 类（A~Z，标签 0~25）
# 这里只保留推理所需的前向路径：训练/反向传播留在 .temp 里，不进产品包。
#
# 两个“坑”，改这块之前务必知道：
#   1. 字母模型的输入是 EMNIST 原始存储方向 —— EMNIST 的图是按列存的，
#      直立字母喂进去会被整体判错（B→Q、L→T、S→N）。字母必须先转置成 [x][y]。
#      数字模型（MNIST）方向正常，不要跟着转。
#   2. 预处理必须和训练时一致：前景亮（笔画白、背景黑）、按外接框等比缩放到
#      20×20、居中放进 28×28 画布、像素 /255。见 pipeline/score_scan.py。

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np

from scikit.errors import AppError

# 类别表：索引就是模型输出的下标
DIGIT_LABELS = "0123456789"
LETTER_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

DEFAULT_INPUT_DIM = 28


def _im2col(x: np.ndarray, fh: int, fw: int, stride: int, pad: int) -> np.ndarray:
    """
    卷积的 im2col（只保留推理需要的版本）。

    x: (N, C, H, W) → 输出 (N*out_h*out_w, C*fh*fw)
    """

    n, c, h, w = x.shape
    padded = np.pad(x, ((0, 0), (0, 0), (pad, pad), (pad, pad)), mode="constant")
    out_h = (h + 2 * pad - fh) // stride + 1
    out_w = (w + 2 * pad - fw) // stride + 1
    cols = np.empty((n, c, fh, fw, out_h, out_w), dtype=x.dtype)
    for yi in range(fh):
        y_end = yi + stride * out_h
        for xi in range(fw):
            x_end = xi + stride * out_w
            cols[:, :, yi, xi, :, :] = padded[:, :, yi:y_end:stride, xi:x_end:stride]
    return cols.transpose(0, 4, 5, 1, 2, 3).reshape(n * out_h * out_w, -1)


class _Conv:
    """卷积层前向（pad / stride 与训练一致）。"""

    def __init__(self, weight: np.ndarray, bias: np.ndarray, stride: int = 1, pad: int = 0):
        self.w = weight
        self.b = bias
        self.stride = stride
        self.pad = pad

    def forward(self, x: np.ndarray) -> np.ndarray:
        fn, _, fh, fw = self.w.shape
        n, _, h, w = x.shape
        col = _im2col(x, fh, fw, self.stride, self.pad)
        out = col @ self.w.reshape(fn, -1).T
        # 注意：(N*H*W, FN) + (1,1,FN) 在 numpy 里会静默广播成 (FN,FN,FN) 或直接报错，
        # 偏置必须显式 reshape 成 1×1×FN 再 reshape 回 (FN,)，这里写成 (FN,) 逐元素加
        out = out + self.b.reshape(1, fn)
        out_h = (h + 2 * self.pad - fh) // self.stride + 1
        out_w = (w + 2 * self.pad - fw) // self.stride + 1
        return out.reshape(n, out_h, out_w, fn).transpose(0, 3, 1, 2)


class _MaxPool:
    """2×2 / stride 2 最大池化。"""

    def __init__(self, pool: int = 2, stride: int = 2):
        self.pool = pool
        self.stride = stride

    def forward(self, x: np.ndarray) -> np.ndarray:
        n, c, h, w = x.shape
        out_h = (h - self.pool) // self.stride + 1
        out_w = (w - self.pool) // self.stride + 1
        cols = _im2col(x, self.pool, self.pool, self.stride, 0)
        return cols.reshape(n, out_h, out_w, c, self.pool * self.pool).max(axis=4).transpose(0, 3, 1, 2)


def _softmax(logits: np.ndarray) -> np.ndarray:
    """数值稳定的 softmax（按行）。"""

    shifted = logits - logits.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=1, keepdims=True)


class ConvClassifier:
    """
    只做推理的 DeepConvNet。

    结构与 .temp/cnn_model/main_net.py 逐层对应：
        conv-relu-conv-relu-pool ×3 → affine-relu-affine → softmax
    """

    def __init__(
        self,
        params: dict,
        labels: str,
        input_dim: int = DEFAULT_INPUT_DIM,
        transpose_input: bool = False,
    ) -> None:
        """
        params: 训练保存的权重字典（W1~W8 / b1~b8）
        labels: 类别表，下标 = 输出下标
        input_dim: 输入边长（模型是 28）
        transpose_input: 输入是否需要转置（EMNIST 字母模型需要）
        """

        self.labels = labels
        self.input_dim = int(input_dim)
        self.transpose_input = bool(transpose_input)
        self.params = params
        self.layers = self._build(params)

    # ------ 构造 ------ #
    @staticmethod
    def _build(params: dict) -> list:
        """按训练时的结构拼前向层；把 dropout 去掉（推理时等价于恒等）。"""

        layers: list = []
        # 6 个卷积：(滤镜数, 卷积核, 步长, 填充) 与 main_net 的默认参数一致
        conv_params = (
            (16, 3, 1, 1),
            (16, 3, 1, 1),
            (32, 3, 1, 1),
            (32, 3, 1, 2),
            (64, 3, 1, 1),
            (64, 3, 1, 1),
        )
        for index, (_, _, stride, pad) in enumerate(conv_params, start=1):
            layers.append(_Conv(params[f"W{index}"], params[f"b{index}"], stride, pad))
            layers.append("relu")
            if index in (2, 4, 6):
                layers.append(_MaxPool(2, 2))
        layers.append(("affine", params["W7"], params["b7"]))
        layers.append("relu")
        layers.append(("affine", params["W8"], params["b8"]))
        return layers

    # ------ 推理 ------ #
    def predict_proba(self, images: np.ndarray) -> np.ndarray:
        """
        批量预测，返回 softmax 概率 (N, 类别数)。

        images: (N, 1, 28, 28) float32，0~1，前景亮。
        """

        x = np.asarray(images, dtype=np.float64)
        if x.ndim == 2:  # 单张 (28, 28)
            x = x[None, None, :, :]
        elif x.ndim == 3:  # (N, 28, 28) —— 批量，别当成单张的 (1, 28, 28)
            x = x[:, None, :, :]
        if x.ndim != 4:
            raise AppError("MODEL_INPUT", "模型输入维度不对", f"shape={x.shape}")
        if self.transpose_input:
            x = x.transpose(0, 1, 3, 2)

        for layer in self.layers:
            if layer == "relu":
                x = np.maximum(x, 0)
            elif isinstance(layer, tuple):
                weight, bias = layer[1], layer[2]
                x = x.reshape(x.shape[0], -1) @ weight + bias
            else:
                x = layer.forward(x)
        return _softmax(x)

    def predict(self, images: np.ndarray) -> tuple[list[str], np.ndarray]:
        """返回 (每个样本的字符, 置信度)。"""

        proba = self.predict_proba(images)
        best = proba.argmax(axis=1)
        return [self.labels[int(i)] for i in best], proba.max(axis=1)


# ------ 加载 ------ #
_PARAMS_CACHE: dict[str, dict] = {}


def asset_dir() -> Path:
    """模型参数所在目录：src/scikit/assets（打包后由 spec 带进包）。"""

    from scikit.paths import assets_dir

    return assets_dir()


def load_params(path: str | Path) -> dict:
    """读取 .pkl 权重；只读加载，加锁由调用方保证（见 model.py 的单例）。"""

    key = str(path)
    if key in _PARAMS_CACHE:
        return _PARAMS_CACHE[key]
    file = Path(path)
    if not file.is_file():
        raise AppError(
            "MODEL_MISSING",
            "找不到手写识别模型文件",
            f"{file}\n请确认安装包完整，或重新训练后放回 assets 目录",
        )
    try:
        with open(file, "rb") as handle:
            data = pickle.load(handle)
    except Exception as error:  # noqa: BLE001 - 损坏的模型要给出明确提示
        raise AppError("MODEL_INVALID", "模型文件无法读取", f"{file}: {error}") from error
    if not isinstance(data, dict) or "W1" not in data:
        raise AppError("MODEL_INVALID", "模型文件格式不对", str(file))
    _PARAMS_CACHE[key] = data
    return data


def digit_model() -> ConvClassifier:
    """数字模型（MNIST 10 类，输入方向正常）。"""

    return ConvClassifier(load_params(asset_dir() / "cnn_digits_params.pkl"), DIGIT_LABELS)


def letter_model() -> ConvClassifier:
    """字母模型（EMNIST 26 类，输入需要转置）。"""

    return ConvClassifier(
        load_params(asset_dir() / "cnn_letter_params.pkl"),
        LETTER_LABELS,
        transpose_input=True,
    )
