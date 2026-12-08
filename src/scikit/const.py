# ================================================================== #
# @Author: Fantasy_Silence                                           #
# @Time: 2026-11-24                                                  #
# @IDE: Visual Studio Code & PyCharm                                 #
# @Python: 3.12.7                                                    #
# ================================================================== #
# @Description: 全项目唯一的常量表：窗口、路径、设备、算法、Word 默认值 #
# ================================================================== #
# 约定：
#   - 所有“可调常量/默认值”只在这里定义，其它模块一律 from scikit import const；
#   - DEFAULT_TUNING 是算法默认值的唯一来源，Tuning 的字段默认值从这里取；
#   - DEFAULT_EXPORT_SETTINGS 是采集导出工具的出厂设置，也在这里组装；
#   - 业务模块里不再出现魔法数字/魔法字符串。

from __future__ import annotations

# ================================================================== #
# @Description: 应用标识与窗口                                        #
# ================================================================== #
APP_VERSION = "1.2.2"
APP_NAME = "Sciyardcampus Kit"
APP_NAME_CN = "数苑校园工具包"
APP_DIR_NAME = "Sciyardcampus_Kit"
SETTINGS_SCHEMA_VERSION = 1

WINDOW_DEFAULT_WIDTH = 1320
WINDOW_DEFAULT_HEIGHT = 860
WINDOW_MIN_WIDTH = 1040
WINDOW_MIN_HEIGHT = 680
WINDOW_BACKGROUND = "#0b0f18"

# ================================================================== #
# @Description: 数据目录布局                                          #
# ================================================================== #
# 数据根 = 源码运行时是仓库根，打包后是 exe 所在目录；
# 产物统一放 <root>/resources，应用私有文件放 <root>/.scikit。
RESOURCES_DIR_NAME = "resources"
SCIKIT_DIR_NAME = ".scikit"

ROW_PNGS_DIR_NAME = "row_pngs"
ROW_TXT_DIR_NAME = "row_txt"
ROW_PAPER_DIR_NAME = "row_paper"
WORD_OUTPUT_DIR_NAME = "word_output"
# 平时成绩登记：导出的 Excel 与抓取时留下的截图
SCORE_OUTPUT_DIR_NAME = "score_output"
SCORE_SHOTS_DIR_NAME = "score_shots"
# 测试成绩登记：上传的扫描件原图与导出的 Excel
SCAN_PAGES_DIR_NAME = "scan_pages"
SCAN_OUTPUT_DIR_NAME = "scan_output"

PAPER_PNGS_SUBDIR = "pngs"
PAPER_TXTS_SUBDIR = "txts"

SETTINGS_SUBDIR = "settings"
BACKUPS_SUBDIR = "backups"
STORE_MAX_BACKUPS = 5
WEBVIEW_CACHE_DIR_NAME = "webview"
SESSIONS_SUBDIR = "sessions"
PROBE_SUBDIR = "probe"
THUMBS_SUBDIR = "thumbs"
TMP_SUBDIR = "tmp"

PROBE_FILENAME = "probe.png"

# 数据目录解析
DATA_ENV_VAR = "SCIYARDKIT_DATA_DIR"
PORTABLE_FILE = "portable.json"
LOCATION_POINTER_FILE = "location.json"
APPDATA_ENV_VAR = "APPDATA"
APPDATA_FALLBACK_DIR_NAME = ".sciyardcampus_kit"
FALLBACK_DATA_DIR_NAME = "data"
WRITE_PROBE_FILE = ".write-test"

# 只读资源与前端目录
RESOURCE_ICON_SUBDIR = "images"
ICON_FILENAME = "app.ico"
VERSION_FILENAME = "version.json"
WEB_DIR_NAME = "web"
WEB_DIST_DIR_NAME = "dist"
WEB_INDEX_FILENAME = "index.html"
# 随代码发布的只读模型文件：源码是 src/scikit/assets，打包后是 _internal/scikit/assets
ASSETS_DIR_NAME = "assets"

# 开发服务器
DEV_URL_ENV_VAR = "SCIYARDKIT_DEV_URL"
DEFAULT_DEV_URL = "http://127.0.0.1:5173"

# 名称清洗
INVALID_CHARS = '<>:"/\\|?*'
RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
MAX_NAME_LENGTH = 80
MAX_FILENAME_LENGTH = 120

# 后缀
PNG_SUFFIX = ".png"
TXT_SUFFIX = ".txt"
DOCX_SUFFIX = ".docx"
XLSX_SUFFIX = ".xlsx"
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
# 班级名单允许的扩展名（.xls 属于旧二进制格式，openpyxl 读不了）
ROSTER_SUFFIXES = frozenset({".xlsx", ".xlsm", ".csv", ".txt"})

# ================================================================== #
# @Description: 本地 HTTP 与缩略图                                    #
# ================================================================== #
HTTP_HOST = "127.0.0.1"
HTTP_PORT = 0  # 0 = 让系统分配随机端口
MB_ICONERROR = 0x10
CLIPBOARD_CF_UNICODETEXT = 13
CLIPBOARD_GMEM_MOVEABLE = 0x0002
MEDIA_MIN_THUMB = 64
MEDIA_MAX_THUMB = 1600
MEDIA_DEFAULT_THUMB = 320
MEDIA_MAX_SOURCE_HEIGHT = 100000
MEDIA_ROUTE = "/media"

# ================================================================== #
# @Description: 任务系统                                              #
# ================================================================== #
JOB_MAX_LOGS = 5000
JOB_MAX_ARTIFACTS = 24
JOB_MAX_JOBS = 20

# ================================================================== #
# @Description: adb / 鼠标通道                                        #
# ================================================================== #
CREATE_NO_WINDOW = 0x08000000

ADB_CANDIDATES = (
    r"D:\BlueStacks_nxt_cn\MuMuPlayer\nx_device\15.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
)
ADB_DEFAULT_ADDRESS = "127.0.0.1:16384"
ADB_TIMEOUT = 15
ADB_CAPTURE_TIMEOUT = 30
ADB_CONNECT_TIMEOUT = 20
ADB_SWIPE_TIMEOUT = 20
ADB_TAP_TIMEOUT = 15
ADB_SERVER_TIMEOUT = 20
ADB_ERROR_DETAIL_LIMIT = 400
ADB_MIN_CHUNK_PIXELS = 40
ADB_SWIPE_PAUSE = 0.4
ADB_EDGE_MARGIN = 10
ADB_NETWORK_PREFIXES = ("127.0.0.1:", "localhost:")

WINDOW_TITLE_KEYWORDS = (
    "MuMu",
    "Android",
    "Emulator",
    "模拟器",
    "夜神",
    "雷电",
    "BlueStacks",
)
MOUSE_MIN_WINDOW_WIDTH = 200
MOUSE_MIN_WINDOW_HEIGHT = 200
MOUSE_MOVE_PAUSE = 0.05
MOUSE_STEP_PIXELS = 10
MOUSE_MIN_STEPS = 8

# ================================================================== #
# @Description: OCR                                                   #
# ================================================================== #
OCR_VERSION_TIMEOUT = 15
OCR_LANGS_TIMEOUT = 15
OCR_ERROR_DETAIL_LIMIT = 500

# ================================================================== #
# @Description: 算法默认值（DEFAULT_TUNING 是唯一来源）                #
# ================================================================== #
DEFAULT_PNG_TYPES = ("选择题", "分析题", "画图题", "计算题")
DEFAULT_PAPER_TYPES = (
    "单选题",
    "多选题",
    "判断题",
    "填空题",
    "选择题",
    "分析题",
    "计算题",
    "画图题",
    "问答题",
    "简答题",
    "论述题",
    "应用题",
    "证明题",
)

OCR_KIND_SUFFIX = {"formula": "_formula", "table": "_table", "image": "_image"}
OCR_KIND_ORDER = ("formula", "table", "image")
OCR_KIND_LABELS = {"formula": "含公式", "table": "含表格", "image": "含图像"}

# Word 导出模式：auto = 有标签贴图、无标签转文字；text/image = 用户显式指定
EXPORT_MODES = ("auto", "text", "image")
DEFAULT_EXPORT_MODE = "auto"
# 单题文字编辑上限：防止把超大文本塞进会话/Word
MAX_TEXT_EDIT_LENGTH = 200000

# ================================================================== #
# @Description: 平时成绩登记                                          #
# ================================================================== #
# 只登记“完成 / 未完成”，不统计分数：从模拟器成绩管理界面抓下来的表格
# 只用来判断某位学生这次有没有完成，名单里的人数是唯一的准绳。
MAX_ROSTER_ROWS = 3000
MAX_SCORE_ROWS = 3000
SCORE_STATUS_MAX_LENGTH = 40

# 名单表头识别（大小写与空格不敏感）
ROSTER_SID_HEADERS = ("学号", "学籍号", "学生学号", "学生编号", "考生号", "编号", "sid", "id")
ROSTER_NAME_HEADERS = ("姓名", "学生姓名", "名字", "name")
ROSTER_CLASS_HEADERS = ("班级", "班级名称", "教学班", "行政班", "class")
# 表头行最多往下找这么多行，找不到就按“第一列学号、第二列姓名”处理
ROSTER_HEADER_SCAN_ROWS = 8

# OCR 行解析：学号至少几位、姓名允许的字符
SCORE_SID_MIN_LEN = 6
SCORE_SID_MAX_LEN = 24
SCORE_SID_PATTERN = r"[0-9A-Za-z]{%d,%d}"
SCORE_NAME_PATTERN = r"[\u4e00-\u9fa5\u00b7]{2,8}"
# 表头/按钮一类的噪音行，整行跳过
SCORE_NOISE_WORDS = (
    "学号",
    "姓名",
    "序号",
    "班级",
    "状态",
    "成绩",
    "操作",
    "导出",
    "全部",
    "筛选",
    "搜索",
    "输入",
    "显示",
    "隐藏",
    # 数苑成绩管理界面的标签页与列名
    "总评",
    "作业",
    "测试",
    "考试",
    "平均",
    "排名",
    "学分",
    "绩点",
)
# 完成判定：每次作业那一列“有非零分数”才算完成（0 分与空白都算未完成）
SCORE_TOTAL_WORDS = ("总评", "总分")
# 表头里作业列的序号：(01) [03] 01 —— 取数字 N，命名成“第N次作业”
SCORE_ASSIGNMENT_LABEL = "第{}次作业"
# 抓取屏数：0 = 一直抓到列表到底（真实班级动辄上百行，固定屏数容易漏人）
SCORE_SCREENS_AUTO = 0
# 自动模式的安全上限，防止列表无限加载时任务跑不停
SCORE_SCREENS_MAX_AUTO = 60
# 连续多少帧画面不变才判定“到底”：偶尔一次滑动失败不算到底
SCORE_STILL_LIMIT = 3
# 判定到底前加大滑动距离，确认真的没有更多学生
SCORE_STILL_SCROLL_RATIO = 0.95
# 完成判定关键词：只用来给个初值，最终由老师在临时表格里确认
SCORE_DONE_KEYWORDS = ("已完成", "已交", "已提交", "已批阅", "完成", "通过", "√", "✓")
SCORE_NOT_DONE_KEYWORDS = (
    "未完成",
    "未交",
    "未提交",
    "未批阅",
    "未开始",
    "缺交",
    "未通过",
    "×",
    "✗",
)
# 全角数字/字母 -> 半角，OCR 经常混着出
FULLWIDTH_OFFSET = 0xFEE0

# 公式里的排版符号 -> LaTeX
MATH_SYMBOLS = {
    "\u00d7": r"\times ",
    "\u00f7": r"\div ",
    "\u2264": r"\leq ",
    "\u2265": r"\geq ",
    "\u2260": r"\neq ",
    "\u00b7": r"\cdot ",
}

# 文本分段与公式识别的正则（字符串形式，textfmt 里编译）
TEXT_OPTION_PATTERN = r"^[ABCD][\s\u4e00-\u9fff]"
TEXT_SUB_ITEM_PATTERN = r"^[（(]\d+[）)]"
TEXT_MATH_PATTERN = (
    r"(?<![A-Za-z])(?:(?![A-Za-z]{3})"
    r"[A-Za-z0-9()\[\]{}^_.,+\-*/=<>\u00b7\u00d7\u00f7\u2264\u2265\u2260 ]){3,}"
    r"(?![A-Za-z])"
)
TEXT_FORMULA_WORD_PATTERN = r"[A-Za-z]{3,}"
TEXT_FORMULA_DIGIT_LETTER_PATTERN = r"[A-Za-z]\d|\d[A-Za-z]"
TEXT_TRAILING_PUNCT = ",.;:，。；："
TEXT_LINE_ALNUM_MIN = 3
TEXT_LINE_ASCII_RATIO = 0.6
TEXT_FORMULA_MIN_LENGTH = 3
TEXT_FORMULA_OPERATORS = ("=", "^", "_")

# 题卡标题里的“题目N”
CARD_HEADER_NUMBER_PATTERN = r"题\s*目\s*(\d{1,3})"

# 历史/默认标题
DEFAULT_PAPER_TITLE = "未命名试卷"
DEFAULT_TYPE_TITLE = "未命名题型"

# 采集循环
CAPTURE_STILL_LIMIT = 3
CAPTURE_TALL_RATIO = 0.75
CAPTURE_SELECTION_WAIT = 0.8
CAPTURE_FRAME_WAIT = 1.0
CAPTURE_STILL_RETRY_RATIO = 0.6
CAPTURE_STILL_RETRY_FACTOR = 1.2
CAPTURE_STILL_RETRY_MIN_SCROLL = 60
CAPTURE_PAGES_MIN = 1
CAPTURE_PAGES_MAX = 5000
CAPTURE_DEFAULT_SCROLL_RATIO = 0.5
CAPTURE_TARGET_SCROLL_MIN_RATIO = 0.5
CAPTURE_TARGET_SCROLL_MAX_RATIO = 0.8
CAPTURE_TALL_SKIP_SCROLL = 20
SELECTION_BLUE_MIN = 180
SELECTION_BLUE_RED_DIFF = 40

# 致命 OCR 错误码：整批停止，让用户先修环境
FATAL_OCR_CODES = frozenset(
    {
        "TESSERACT_MISSING",
        "TESSERACT_FAILED",
        "TESSERACT_TIMEOUT",
        "TESSERACT_LANG_MISSING",
    }
)

# Word 页面（A4 + 2.54cm 页边距）
WORD_PAGE_WIDTH_CM = 21
WORD_PAGE_HEIGHT_CM = 29.7
WORD_PAGE_MARGIN_CM = 2.54
WORD_DEFAULT_PAPER_NAME = "试卷"
WORD_DEFAULT_TYPE_NAME = "题目"
TXT_PARAGRAPH_SEPARATOR = "\n\n"

# ================================================================== #
# @Description: 测试成绩登记（扫描试卷识别）                          #
# ================================================================== #
# 与《扫描识别方案-得分统计表.md》一一对应：几何规格来自试卷端，
# 算法阈值是本项目实测出来的（改之前先看方案第 3、5 节）。
SCAN_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"})
SCAN_MAX_PAGES = 500
# 单张扫描件上限：A4 600 dpi 灰阶 PNG 也远小于 40 MB
SCAN_MAX_FILE_BYTES = 40 * 1024 * 1024
SCAN_MAX_SCORE_DIGITS = 2
# 答题卡：2 行答案 × 每行 10 格（第 1–10、11–20 题）
SCAN_ANSWER_PER_ROW = 10
SCAN_ANSWER_ROWS = 2
SCAN_ANSWER_COUNT = SCAN_ANSWER_PER_ROW * SCAN_ANSWER_ROWS
SCAN_ANSWER_LETTERS = "ABCD"
# 置信度低于它整卷标 low_conf（每格单独标注，不阻塞保存）
SCAN_CONF_DEFAULT = 0.90

SCAN_STATUS_PENDING = "pending"
SCAN_STATUS_RECOGNIZED = "recognized"
SCAN_STATUS_CONFIRMED = "confirmed"
SCAN_STATUS_FAILED = "failed"
SCAN_STATUS_VALUES = (
    SCAN_STATUS_PENDING,
    SCAN_STATUS_RECOGNIZED,
    SCAN_STATUS_CONFIRMED,
    SCAN_STATUS_FAILED,
)

# 得分表 5 个分值格（第 1 列“题型”不参与识别）与允许范围（方案 5.7）
SCAN_SCORE_FIELDS = (
    {"key": "choice", "max": 40},
    {"key": "drawing", "max": 18},
    {"key": "analysis", "max": 10},
    {"key": "calc", "max": 32},
    {"key": "total", "max": 100},
)
SCAN_SCORE_KEYS = tuple(item["key"] for item in SCAN_SCORE_FIELDS)
SCAN_SCORE_RANGES = {item["key"]: (0, item["max"]) for item in SCAN_SCORE_FIELDS}
SCAN_CHECK_KEYS = ("choice", "drawing", "analysis", "calc")

# 试卷端几何（单位 mm；方案 3.2 / 3.4）。比例是相对“内容区宽 15.6 cm”。
SCAN_GEOMETRY = {
    "left_bar_mm": 5.5,
    "right_bar_mm": 4.5,
    "bar_gap_mm": 0.8,
    "score_bar_height_mm": 16.7,
    "answer_bar_height_mm": 31.4,
    # 得分表：6 列的累计宽度比例
    "score_columns": (0.0, 0.1410, 0.3718, 0.5449, 0.7179, 0.8910, 1.0),
    # 表头行 0→0.4311，得分行 0.4311→1.0
    "score_rows": (0.0, 0.4311, 1.0),
    # 答题卡：题号列 1.10 cm / 15.6 cm，每格 1.45 cm / 15.6 cm
    "answer_number_ratio": 0.0705,
    "answer_cell_ratio": 0.092949,
    # 4 行累计高度：0.62 / 0.95 / 0.62 / 0.95 cm
    "answer_rows": (0.0, 0.1975, 0.5, 0.6975, 1.0),
}

# 定位与切格阈值
SCAN_WORK_MAX_SIDE = 1600          # 定位用的工作图长边上限（px）
SCAN_CORE_MIN_RATIO = 0.95         # “全黑窗口”里允许 5% 噪点
SCAN_BAR_MIN_FILL = 0.85           # 定位条的实心度下限（方案 5.1）
SCAN_SKEW_MAX_DEGREE = 10.0        # 允许的最大倾斜（方案 4.2）
SCAN_SKEW_MIN_DEGREE = 0.12        # 小于这个角度不转，避免无谓重采样
SCAN_SCALE_TOLERANCE = 0.15        # 条高/条宽偏差超过 15% → 打印缩放异常告警
SCAN_INSET_DEFAULT = 0.08          # 得分格向内收缩（方案 5.3）
SCAN_ANSWER_INSET_DEFAULT = 0.10   # 答案格向内收缩（方案 5.9）
SCAN_INK_MIN_RATIO = 0.004         # 单元格里墨迹少于此比例视为空白
SCAN_GLYPH_MIN_HEIGHT = 0.34       # 字符高度下限（相对格高）
SCAN_GLYPH_GAP_RATIO = 0.012       # 竖直投影的零间隙宽度（相对格宽）
SCAN_GLYPH_MIN_AREA = 12           # 去噪：面积小于它的连通域删掉
SCAN_GLYPH_CANVAS = 28             # CNN 输入边长
SCAN_GLYPH_BOX = 20                # 等比缩放后的外接框（MNIST/EMNIST 约定）
SCAN_LOW_CONF_ISSUE = "low_conf"
# 老师给单卷写的备注上限
SCAN_NOTE_MAX_LENGTH = 200

# 选择题标准答案（老师把题目的答案粘进来，程序自动算这部分的得分）
# - 每题分值可设，默认 2 分：20 题 × 2 = 40，正好等于得分表单选列的上限；
# - 答案串里的非字母（空格/逗号/换行/“1.”之类）全部忽略，只认 A~D；
# - 少于 20 题也能用：没给的题不判、不计分，界面上提示“答案不完整”。
SCAN_KEY_POINTS_DEFAULT = 2
SCAN_KEY_MAX_POINTS = 40
SCAN_KEY_LETTERS = SCAN_ANSWER_LETTERS
# 学生答案与标准答案不一致、或格子空着没写时的问题码
SCAN_ANSWER_WRONG = "answer_wrong"
SCAN_ANSWER_BLANK = "answer_blank"
# 自动评分与手写“单选”分不一致（答案分为准，冲突只做提示）
SCAN_CONFLICT_ISSUE = "score_conflict"

DEFAULT_TUNING = {
    # 模拟器分辨率
    "screen_width": 1600,
    "screen_height": 900,
    # 题卡构图与识别
    "card_safe_top": 130,
    "card_top_margin": 30,
    "card_bottom_margin": 52,
    "card_footer_gap": 10,
    "card_red": (200, 80, 80),
    "card_dark_lum": 140,
    "card_footer_lum": 165,
    "card_footer_width": 500,
    "card_footer_min": 6,
    "card_header_width": 430,
    "card_header_pad": 4,
    "card_header_height": 34,
    "target_header_top": 220,
    "thumb_width": 200,
    "thumb_height": 60,
    "thumb_ink_lum": 170,
    "same_ratio": 0.008,
    "selection_ratio": 0.003,
    "selection_tap": (1550, 450),
    # 滑动
    "adb_duration": 1500,
    "adb_min_duration": 300,
    "adb_ms_per_pixel": 3,
    "max_swipe_ratio": 0.6,
    "start_x_ratio": 0.5,
    "start_y_ratio": 0.8,
    "drag_duration": 0.45,
    "hold_before_release": 0.2,
    # 混合试卷
    "paper_type_check_every": 5,
    "paper_jump": 4,
    "paper_recent": 5,
    "paper_footer_psm": "--psm 7",
    "paper_footer_width": 620,
    "paper_footer_pad": 6,
    "paper_footer_height": 26,
    "paper_types": DEFAULT_PAPER_TYPES,
    # OCR
    "ocr_lang": "chi_sim+eng",
    "ocr_config": "--psm 6",
    "ocr_scale": 1,
    "ocr_mark_math": True,
    "ocr_timeout": 60,
    # 版面判断
    "shape_dark_lum": 160,
    "shape_table_h_ratio": 0.18,
    "shape_table_h_min": 120,
    "shape_table_v_ratio": 0.12,
    "shape_table_v_min": 60,
    "shape_table_h_lines": 3,
    "shape_table_v_lines": 3,
    "shape_figure_span": 100,
    "shape_line_gap": 3,
    # Word
    "word_font": "宋体",
    "word_font_size": 10.5,
    "word_title_suffix": "题库",
    "word_question_title": "第%d题",
    # 采集
    "pages": 200,
    "warmup": 2.0,
    "png_types": DEFAULT_PNG_TYPES,
    # 平时成绩：抓取成绩管理界面
    "score_screens": SCORE_SCREENS_AUTO,
    # 单次只滚 0.35 屏：一屏 10 行时约滚 4~5 行，相邻两屏一定有重叠，
    # 不会把正好落在屏幕上下边缘的行跳过去（实测 0.55 屏仍会漏掉边界行）
    "score_scroll_ratio": 0.35,
    "score_settle": 1.5,
    "score_sid_min_len": SCORE_SID_MIN_LEN,
}

# ================================================================== #
# @Description: 工具出厂设置                                          #
# ================================================================== #
# 设置字段的校验范围：(min, max, step, digits, unit)
EXPORT_FIELD_LIMITS = {
    "screen.width": (800, 3840, 10, 4, ""),
    "screen.height": (600, 2160, 10, 4, ""),
    "capture.pages": (1, 5000, 1, 4, ""),
    "capture.warmup": (0, 30, 0.5, 1, "秒"),
    "card.safeTop": (0, 600, 5, 4, ""),
    "card.topMargin": (0, 200, 1, 4, ""),
    "card.bottomMargin": (0, 200, 1, 4, ""),
    "card.footerGap": (0, 100, 1, 4, ""),
    "card.redR": (0, 255, 1, 4, ""),
    "card.redG": (0, 255, 1, 4, ""),
    "card.redB": (0, 255, 1, 4, ""),
    "card.darkLum": (0, 255, 1, 4, ""),
    "card.footerLum": (0, 255, 1, 4, ""),
    "card.footerWidth": (100, 1600, 10, 4, ""),
    "card.footerMin": (0, 100, 1, 4, ""),
    "card.targetHeaderTop": (0, 900, 10, 4, ""),
    "card.sameRatio": (0, 0.1, 0.001, 3, ""),
    "card.selectionRatio": (0, 0.1, 0.001, 3, ""),
    "card.selectionTapX": (0, 1920, 10, 4, ""),
    "card.selectionTapY": (0, 1080, 10, 4, ""),
    "swipe.duration": (100, 5000, 50, 0, "毫秒"),
    "swipe.minDuration": (100, 2000, 50, 0, "毫秒"),
    "swipe.msPerPixel": (1, 20, 1, 4, ""),
    "swipe.maxRatio": (0.1, 1, 0.05, 2, ""),
    "swipe.startXRatio": (0, 1, 0.05, 2, ""),
    "swipe.startYRatio": (0, 1, 0.05, 2, ""),
    "swipe.dragDuration": (0.1, 3, 0.05, 2, "秒"),
    "swipe.holdBeforeRelease": (0, 2, 0.05, 2, "秒"),
    "paper.typeCheckEvery": (1, 50, 1, 4, ""),
    "paper.jump": (1, 50, 1, 4, ""),
    "paper.recent": (1, 20, 1, 4, ""),
    "paper.footerWidth": (100, 1600, 10, 4, ""),
    "paper.footerPad": (0, 50, 1, 4, ""),
    "paper.footerHeight": (5, 100, 1, 4, ""),
    "ocr.scale": (1, 3, 1, 4, ""),
    "ocr.timeout": (10, 300, 5, 0, "秒"),
    "shape.darkLum": (0, 255, 1, 4, ""),
    "shape.tableHRatio": (0, 1, 0.01, 2, ""),
    "shape.tableHMin": (10, 1600, 10, 4, ""),
    "shape.tableVRatio": (0, 1, 0.01, 2, ""),
    "shape.tableVMin": (10, 900, 10, 4, ""),
    "shape.tableHLines": (1, 20, 1, 4, ""),
    "shape.tableVLines": (1, 20, 1, 4, ""),
    "shape.figureSpan": (10, 900, 10, 4, ""),
    "shape.lineGap": (0, 20, 1, 4, ""),
    "word.fontSize": (5, 30, 0.5, 1, "磅"),
}

# 平时成绩登记的设置范围（字段少，单独一张表，避免和采集导出混在一起）
REGULAR_SCORES_FIELD_LIMITS = {
    "capture.screens": (0, 50, 1, 0, "屏"),
    "capture.scrollRatio": (0.2, 1, 0.05, 2, ""),
    "capture.settle": (0.2, 10, 0.2, 1, "秒"),
    "capture.sidMinLen": (4, SCORE_SID_MAX_LEN, 1, 0, "位"),
    "ocr.timeout": (10, 300, 5, 0, "秒"),
}

APP_PREFS_DEFAULT = {
    "language": "zh_CN",
    "theme": "dark",
    "lastTool": "export",
    "window": {},
}

DEFAULT_EXPORT_SETTINGS = {
    "device": {
        "adbPath": "",
        "serial": "",
        "connectAddress": ADB_DEFAULT_ADDRESS,
        "allowMouseFallback": False,
        "windowKeywords": ",".join(WINDOW_TITLE_KEYWORDS),
    },
    "screen": {
        "width": DEFAULT_TUNING["screen_width"],
        "height": DEFAULT_TUNING["screen_height"],
    },
    "capture": {
        "pages": DEFAULT_TUNING["pages"],
        "types": ",".join(DEFAULT_PNG_TYPES),
        "paperTypes": ",".join(DEFAULT_PAPER_TYPES),
        "warmup": DEFAULT_TUNING["warmup"],
    },
    "card": {
        "safeTop": DEFAULT_TUNING["card_safe_top"],
        "topMargin": DEFAULT_TUNING["card_top_margin"],
        "bottomMargin": DEFAULT_TUNING["card_bottom_margin"],
        "footerGap": DEFAULT_TUNING["card_footer_gap"],
        "redR": DEFAULT_TUNING["card_red"][0],
        "redG": DEFAULT_TUNING["card_red"][1],
        "redB": DEFAULT_TUNING["card_red"][2],
        "darkLum": DEFAULT_TUNING["card_dark_lum"],
        "footerLum": DEFAULT_TUNING["card_footer_lum"],
        "footerWidth": DEFAULT_TUNING["card_footer_width"],
        "footerMin": DEFAULT_TUNING["card_footer_min"],
        "targetHeaderTop": DEFAULT_TUNING["target_header_top"],
        "sameRatio": DEFAULT_TUNING["same_ratio"],
        "selectionRatio": DEFAULT_TUNING["selection_ratio"],
        "selectionTapX": DEFAULT_TUNING["selection_tap"][0],
        "selectionTapY": DEFAULT_TUNING["selection_tap"][1],
    },
    "swipe": {
        "duration": DEFAULT_TUNING["adb_duration"],
        "minDuration": DEFAULT_TUNING["adb_min_duration"],
        "msPerPixel": DEFAULT_TUNING["adb_ms_per_pixel"],
        "maxRatio": DEFAULT_TUNING["max_swipe_ratio"],
        "startXRatio": DEFAULT_TUNING["start_x_ratio"],
        "startYRatio": DEFAULT_TUNING["start_y_ratio"],
        "dragDuration": DEFAULT_TUNING["drag_duration"],
        "holdBeforeRelease": DEFAULT_TUNING["hold_before_release"],
    },
    "paper": {
        "typeCheckEvery": DEFAULT_TUNING["paper_type_check_every"],
        "jump": DEFAULT_TUNING["paper_jump"],
        "recent": DEFAULT_TUNING["paper_recent"],
        "footerPsm": DEFAULT_TUNING["paper_footer_psm"],
        "footerWidth": DEFAULT_TUNING["paper_footer_width"],
        "footerPad": DEFAULT_TUNING["paper_footer_pad"],
        "footerHeight": DEFAULT_TUNING["paper_footer_height"],
    },
    "ocr": {
        "tesseractPath": "",
        "lang": DEFAULT_TUNING["ocr_lang"],
        "config": DEFAULT_TUNING["ocr_config"],
        "scale": DEFAULT_TUNING["ocr_scale"],
        "markMath": DEFAULT_TUNING["ocr_mark_math"],
        "timeout": DEFAULT_TUNING["ocr_timeout"],
    },
    "shape": {
        "darkLum": DEFAULT_TUNING["shape_dark_lum"],
        "tableHRatio": DEFAULT_TUNING["shape_table_h_ratio"],
        "tableHMin": DEFAULT_TUNING["shape_table_h_min"],
        "tableVRatio": DEFAULT_TUNING["shape_table_v_ratio"],
        "tableVMin": DEFAULT_TUNING["shape_table_v_min"],
        "tableHLines": DEFAULT_TUNING["shape_table_h_lines"],
        "tableVLines": DEFAULT_TUNING["shape_table_v_lines"],
        "figureSpan": DEFAULT_TUNING["shape_figure_span"],
        "lineGap": DEFAULT_TUNING["shape_line_gap"],
    },
    "word": {
        "font": DEFAULT_TUNING["word_font"],
        "fontSize": DEFAULT_TUNING["word_font_size"],
        "titleSuffix": DEFAULT_TUNING["word_title_suffix"],
        "questionTitle": DEFAULT_TUNING["word_question_title"],
    },
}

# 平时成绩登记的出厂设置：只留抓取成绩表必需的设备 / 抓取 / OCR 三组
DEFAULT_REGULAR_SCORES_SETTINGS = {
    "device": {
        "adbPath": "",
        "serial": "",
        "connectAddress": ADB_DEFAULT_ADDRESS,
    },
    "capture": {
        "screens": DEFAULT_TUNING["score_screens"],
        "scrollRatio": DEFAULT_TUNING["score_scroll_ratio"],
        "settle": DEFAULT_TUNING["score_settle"],
        "sidMinLen": DEFAULT_TUNING["score_sid_min_len"],
    },
    "ocr": {
        "tesseractPath": "",
        "lang": DEFAULT_TUNING["ocr_lang"],
        "config": DEFAULT_TUNING["ocr_config"],
        "timeout": DEFAULT_TUNING["ocr_timeout"],
    },
}

# 测试成绩登记的出厂设置：识别阈值 + 是否连答题卡一起认
DEFAULT_SCAN_SETTINGS = {
    "recognize": {
        "confThreshold": SCAN_CONF_DEFAULT,
        "inset": SCAN_INSET_DEFAULT,
        "answerInset": SCAN_ANSWER_INSET_DEFAULT,
        "readAnswers": True,
    },
}

# 测试成绩登记的设置范围（字段少，单独一张表）
SCAN_FIELD_LIMITS = {
    "recognize.confThreshold": (0.5, 0.999, 0.005, 3, ""),
    "recognize.inset": (0.0, 0.3, 0.01, 2, ""),
    "recognize.answerInset": (0.0, 0.3, 0.01, 2, ""),
}
