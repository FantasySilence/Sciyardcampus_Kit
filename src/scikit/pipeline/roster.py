# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-12-01                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 班级名单解析：xlsx / csv / txt -> 班级 + 学生列表      #
# ================================================================== #
# 只做数据转换，不碰界面、不写盘：
#   - 先找表头行（学号 / 姓名 / 班级 等关键词），找到就按列名映射，
#     找不到就按“第一列学号、第二列姓名”兜底；
#   - 一个工作簿有多个工作表时，每个工作表算一个班级；
#     表里有“班级”列且取值不止一种时，按取值拆成多个班级；
#   - 学号统一转字符串（Excel 常存成数字，2021010101.0 这种也要收拾干净）。
# 输出结构见 parse_roster()。

from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path

from scikit import const
from scikit.errors import AppError

# csv 常见分隔符；按出现次数最多的那个当分隔符
CSV_DELIMITERS = (",", "\t", ";", "|")
# 文本编码依次尝试：Excel 导出的 csv 通常是 utf-8-sig 或 gbk
TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "utf-16")
# 默认工作表名（Sheet1 / 工作表2）没有信息量，不适合直接当班级名
_GENERIC_SHEET = re.compile(r"^(sheet|工作表)\s*\d*$", re.IGNORECASE)


# ================================================================== #
# @Description: 对外入口                                               #
# ================================================================== #
def parse_roster(path: str | Path, *, display_name: str | None = None) -> list[dict]:
    """
    解析一个名单文件，返回班级列表：

        [{"name": "计算机2101", "source": "名单.xlsx", "sheet": "Sheet1",
          "students": [{"sid": "2021010101", "name": "张三"}, ...]}]

    display_name：前端把文件读成字节上传时，磁盘上的临时文件名没有意义，
    这里用原始文件名来定班级名与“来源”，否则班级会显示成 roster-3f2a…

    文件里一个学生都没解析出来时抛 ROSTER_EMPTY，让前端能给出明确提示。
    """

    file = Path(path)
    if not file.is_file():
        raise AppError("ROSTER_NOT_FOUND", "名单文件不存在", str(file))
    suffix = file.suffix.lower()
    if suffix not in const.ROSTER_SUFFIXES:
        raise AppError(
            "ROSTER_FORMAT_UNSUPPORTED",
            f"不支持的名单格式：{suffix or '无扩展名'}",
            "请上传 .xlsx / .xlsm / .csv / .txt",
        )

    # 上传来源名优先：前端走 <input type=file> 时磁盘文件是临时名
    origin = Path(display_name) if display_name else file
    stem = origin.stem or file.stem
    source = origin.name or file.name
    if suffix in (".xlsx", ".xlsm"):
        sheets = _read_excel(file)
    else:
        sheets = [(stem, _read_delimited(file))]

    # 只有一个工作表时用文件名当班级名；多个工作表时用工作表名
    # （Sheet1 这种默认名没有信息量，退回去用“文件名-工作表名”）
    classes: list[dict] = []
    for sheet_name, rows in sheets:
        if len(sheets) == 1:
            fallback = stem
        elif _GENERIC_SHEET.match(sheet_name):
            fallback = f"{stem}-{sheet_name}"
        else:
            fallback = sheet_name
        classes.extend(_classes_from_rows(rows, source=source, sheet=sheet_name, fallback=fallback))

    classes = [item for item in classes if item["students"]]
    if not classes:
        raise AppError(
            "ROSTER_EMPTY",
            "名单里没有解析到学生",
            "请确认表格里有“学号”和“姓名”两列，且学号位数不少于 4 位",
        )
    return classes


def merge_classes(existing: list[dict], incoming: list[dict], *, replace: bool) -> list[dict]:
    """
    把新解析出来的班级并进已有名单。

    - replace=True：同名班级整体替换（重新上传同一份名单时用）；
    - replace=False：同名班级合并学生（按学号去重，后来的覆盖先来的姓名）；
    - 新班级一律排到末尾，id 由调用方补。
    """

    result = [dict(item) for item in existing]
    index = {item["name"]: position for position, item in enumerate(result)}
    for class_item in incoming:
        name = class_item["name"]
        if name in index:
            position = index[name]
            if replace:
                merged = _merge_students([], class_item["students"])
            else:
                merged = _merge_students(result[position].get("students", []), class_item["students"])
            target = result[position]
            target["students"] = merged
            target["source"] = class_item.get("source", target.get("source", ""))
            target["sheet"] = class_item.get("sheet", target.get("sheet", ""))
        else:
            new_item = dict(class_item)
            new_item["students"] = _merge_students([], class_item["students"])
            index[name] = len(result)
            result.append(new_item)
    return result


# ================================================================== #
# @Description: 学生条目工具                                          #
# ================================================================== #
def normalize_sid(value: object) -> str:
    """
    学号归一：去掉空白与不可见字符，整数型浮点去掉 `.0`。

    Excel 把学号存成数字时读出来是 int/float，直接 str() 会得到
    2021010101.0 这种尾巴，同步时永远匹配不上。
    """

    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, float):
        text = f"{value:.0f}" if value.is_integer() else str(value)
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\s\u00a0\u3000]+", "", text)


def normalize_name(value: object) -> str:
    """姓名归一：去空白、全角转半角，保留中文之间的间隔号。"""

    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    return re.sub(r"[\s\u00a0\u3000]+", "", text)


def student_key(student: dict) -> str:
    """学生去重键：有学号认学号，没有学号认姓名。"""

    sid = normalize_sid(student.get("sid"))
    return f"sid:{sid}" if sid else f"name:{normalize_name(student.get('name'))}"


def _merge_students(base: list[dict], incoming: list[dict]) -> list[dict]:
    """按学号合并学生：保留已有完成状态，姓名以新数据为准。"""

    merged: list[dict] = []
    index: dict[str, int] = {}
    for student in list(base) + list(incoming):
        sid = normalize_sid(student.get("sid"))
        name = normalize_name(student.get("name"))
        if not sid and not name:
            continue
        key = student_key({"sid": sid, "name": name})
        if key in index:
            target = merged[index[key]]
            if name:
                target["name"] = name
            # 新数据没带 done 时不要覆盖已有状态
            if "done" in student:
                target["done"] = bool(student["done"])
            for field in ("status", "source", "updatedAt"):
                if student.get(field):
                    target[field] = student[field]
            continue
        index[key] = len(merged)
        merged.append(
            {
                "sid": sid,
                "name": name,
                "done": bool(student.get("done", False)),
                "status": str(student.get("status", "") or ""),
                "source": str(student.get("source", "") or ""),
            }
        )
    return merged


# ================================================================== #
# @Description: 文件读取                                              #
# ================================================================== #
def _read_excel(path: Path) -> list[tuple[str, list[list[str]]]]:
    """读工作簿：返回 [(工作表名, 行列表)]；空工作表直接跳过。"""

    try:
        from openpyxl import load_workbook
    except ImportError as error:  # pragma: no cover - 依赖缺失时的明确提示
        raise AppError(
            "EXCEL_UNAVAILABLE",
            "缺少 openpyxl，无法读取 Excel 名单",
            "请先执行 pip install -r requirements.txt",
        ) from error

    try:
        # read_only 边读边释放，几百行的名单几乎瞬间完成
        workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    except Exception as error:  # noqa: BLE001 - 损坏文件给出可读提示
        raise AppError("ROSTER_UNREADABLE", "无法读取 Excel 名单", str(error)) from error

    try:
        sheets: list[tuple[str, list[list[str]]]] = []
        for sheet in workbook.worksheets:
            rows = [
                [_cell_text(value) for value in row]
                for row in sheet.iter_rows(values_only=True)
            ]
            if any(any(cell for cell in row) for row in rows):
                sheets.append((sheet.title, rows))
        return sheets
    finally:
        workbook.close()


def _cell_text(value: object) -> str:
    """单元格值转文本：None 变空串，数字去掉多余小数，其余保留原样。"""

    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return f"{value:.0f}"
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def _read_delimited(path: Path) -> list[list[str]]:
    """读 csv / txt：先猜编码，再猜分隔符。"""

    raw = path.read_bytes()
    text = ""
    for encoding in TEXT_ENCODINGS:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise AppError(
            "ROSTER_UNREADABLE",
            "无法识别名单文件编码",
            "请另存为 UTF-8 或 GBK 编码的 csv / txt",
        )
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")

    delimiter = _guess_delimiter(text)
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error as error:
        raise AppError("ROSTER_UNREADABLE", "无法解析名单文本", str(error)) from error
    return [[cell.strip() for cell in row] for row in rows]


def _guess_delimiter(text: str) -> str:
    """按首行里出现次数最多的分隔符判断；都没有就按逗号。"""

    first = next((line for line in text.splitlines() if line.strip()), "")
    counts = {item: first.count(item) for item in CSV_DELIMITERS}
    best = max(counts, key=lambda item: counts[item])
    return best if counts[best] else ","


# ================================================================== #
# @Description: 行 -> 班级                                            #
# ================================================================== #
def _classes_from_rows(
    rows: list[list[str]],
    *,
    source: str,
    sheet: str,
    fallback: str,
) -> list[dict]:
    """把一个工作表/文件的行拆成班级列表（可能多个）。"""

    header_index, mapping = _find_header(rows)
    if mapping is None:
        return []

    # 表头下面才是数据；同一工作表里可能按班级分块，所以逐行读
    buckets: dict[str, list[dict]] = {}
    for row in rows[header_index + 1 :]:
        sid = normalize_sid(_pick(row, mapping.get("sid")))
        name = normalize_name(_pick(row, mapping.get("name")))
        if not sid and not name:
            continue
        if _is_noise_row(sid, name):
            continue
        if not _sid_looks_valid(sid):
            # 没有学号也收：个别名单只有姓名，靠姓名匹配
            if not name:
                continue
            sid = ""
        class_name = normalize_name(_pick(row, mapping.get("class"))) or fallback
        buckets.setdefault(class_name, []).append({"sid": sid, "name": name})
        if sum(len(value) for value in buckets.values()) >= const.MAX_ROSTER_ROWS:
            break

    classes: list[dict] = []
    for class_name, students in buckets.items():
        classes.append(
            {
                "name": class_name,
                "source": source,
                "sheet": sheet,
                "students": _dedupe(students),
            }
        )
    return classes


def _dedupe(students: list[dict]) -> list[dict]:
    """同一个班里按学号去重，保留第一次出现的顺序。"""

    seen: set[str] = set()
    result: list[dict] = []
    for student in students:
        key = student_key(student)
        if key in seen:
            continue
        seen.add(key)
        result.append(
            {"sid": student["sid"], "name": student["name"], "done": False, "status": ""}
        )
    return result


def _find_header(rows: list[list[str]]) -> tuple[int, dict | None]:
    """
    找表头行与列映射。

    返回 (表头行号, {"sid": 列, "name": 列, "class": 列|null})；
    前 ROSTER_HEADER_SCAN_ROWS 行都没有学号/姓名列时，退回
    “第一列学号、第二列姓名”，表头行号按 -1 处理（数据从第 0 行开始）。
    """

    for position, row in enumerate(rows[: const.ROSTER_HEADER_SCAN_ROWS]):
        mapping = _match_header(row)
        if mapping is not None and "sid" in mapping and "name" in mapping:
            return position, mapping

    # 没有表头：找一个“第一列像学号、第二列像姓名”的起始行
    for position, row in enumerate(rows):
        if len(row) < 2:
            continue
        if _sid_looks_valid(normalize_sid(row[0])) and normalize_name(row[1]):
            return position - 1, {"sid": 0, "name": 1, "class": None}
    return -1, None


def _match_header(row: list[str]) -> dict | None:
    """在一行里找学号/姓名/班级列；一个都找不到返回 None。"""

    mapping: dict[str, int | None] = {"sid": None, "name": None, "class": None}
    for column, raw in enumerate(row):
        text = normalize_name(raw).lower()
        if not text:
            continue
        if mapping["sid"] is None and _hit(text, const.ROSTER_SID_HEADERS):
            mapping["sid"] = column
        elif mapping["name"] is None and _hit(text, const.ROSTER_NAME_HEADERS):
            mapping["name"] = column
        elif mapping["class"] is None and _hit(text, const.ROSTER_CLASS_HEADERS):
            mapping["class"] = column
    return mapping if any(value is not None for value in mapping.values()) else None


def _hit(text: str, headers: tuple[str, ...]) -> bool:
    """表头匹配：包含关键词即可（“学生学号”也能命中“学号”）。"""

    return any(header.lower() in text for header in headers)


def _pick(row: list[str], column: int | None) -> str:
    """按列号取值；越界返回空串。"""

    if column is None or column < 0 or column >= len(row):
        return ""
    return row[column]


def _sid_looks_valid(sid: str) -> bool:
    """学号至少 4 位、且大部分是数字；纯中文名当学号的一律不要。"""

    if len(sid) < 4 or len(sid) > const.SCORE_SID_MAX_LEN:
        return False
    digits = sum(1 for char in sid if char.isdigit())
    return digits >= 4 and digits >= len(sid) * 0.6


def _is_noise_row(sid: str, name: str) -> bool:
    """表头重复行、合计行之类的噪音一律丢掉。"""

    joined = f"{sid}{name}"
    if not joined:
        return True
    return any(word in joined for word in const.SCORE_NOISE_WORDS)
