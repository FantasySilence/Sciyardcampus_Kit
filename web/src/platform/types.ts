/**
 * 前后端共享的数据结构（只含 TypeScript 类型，编译后不产生运行时代码）
 *
 * 字段名与后端返回的 JSON 一一对应；修改时需同步检查
 * src/scikit/platform/schema.py、session.py、jobs.py 里的定义。
 */

// ------ 设置 schema ------ //
export interface FieldDef {
  key: string
  label: string
  type: 'int' | 'float' | 'bool' | 'enum' | 'string' | 'path'
  default: unknown
  min: number | null
  max: number | null
  step: number | null
  digits: number
  unit: string
  options: { value: string; label: string }[] | null
  hint: string
  // path 字段的选择方式：dir 选目录，file 选文件
  pick: 'dir' | 'file'
}

export interface GroupDef {
  id: string
  label: string
  fields: FieldDef[]
}

export interface SchemaDef {
  version: number
  groups: GroupDef[]
}

export interface ColumnDef {
  key: string
  nameKey: string
  type: 'int' | 'float' | 'string'
  digits?: number
}

export interface ActionDef {
  id: string
  labelKey: string
}

export interface ToolDef {
  id: string
  nameKey: string
  descriptionKey: string
  icon: string
  order: number
  version: string
  actions: ActionDef[]
  columns: ColumnDef[]
  settingsSchema: SchemaDef
}

// ------ 应用状态 ------ //
export interface StorageInfo {
  path: string
  source: string
  portable: boolean
  writable: boolean
  note: string
  resources: string
  version: string
}

// ------ 缓存（缩略图 / OCR 临时图 / 预检截图） ------ //
export interface CacheDirInfo {
  key: string
  path: string
  bytes: number
  files: number
}

export interface CacheInfo {
  bytes: number
  files: number
  dirs: CacheDirInfo[]
}

export interface AppState {
  version: string
  name: string
  language: string
  theme: 'dark' | 'light'
  lastTool: string
  tools: ToolDef[]
  storage: StorageInfo
  mediaBase: string
}

// ------ 环境自检 ------ //
export interface AdbStatus {
  found: boolean
  path: string
  devices: string[]
  selected?: string
  error?: string
}

export interface TesseractStatus {
  ok: boolean
  path: string
  version: string
  langs: string[]
  missing: string[]
  error: string
  detail?: string
}

export interface EnvStatus {
  data: StorageInfo
  adb: AdbStatus
  tesseract: TesseractStatus
  mouse: { enabled: boolean }
}

// ------ 会话 ------ //
export interface SessionScope {
  mode: 'paper' | 'type'
  paper?: string
  pngType?: string
}

export interface SessionItem {
  index: number
  number: number | null
  kind: string
  png: string
  txt: string
  tags: string[]
  included: boolean
  // Word 里的呈现方式：auto=按标签自动，text=文字，image=原图
  exportMode: 'auto' | 'text' | 'image'
  ocrError: string
  text: string
}

export interface SessionStats {
  total: number
  included: number
  excluded: number
  formula: number
  table: number
  image: number
  // 按当前导出模式统计的“将写文字 / 将贴图”题数
  textCount: number
  imageCount: number
}

export interface Session {
  id: string
  createdAt: string
  updatedAt: string
  source: string
  scope: SessionScope
  items: SessionItem[]
  stats: SessionStats
}

export interface SessionPayload {
  session: Session
  title: string
  docxName: string
  stats: SessionStats
}

export interface HistoryEntry {
  id: string
  title: string
  scope: SessionScope
  source: string
  total: number
  included: number
  updatedAt: string
  docx: string
  docxExists: boolean
}

export interface InventoryItem {
  name: string
  pngs: number
  txts: number
  tags: { formula: number; table: number; image: number }
  docx: string
  updatedAt: string
}

export interface HistoryPayload {
  entries: HistoryEntry[]
  inventory: { types: InventoryItem[]; papers: InventoryItem[] }
}

// ------ 预检 ------ //
export interface ProbeCard {
  headerTop: number
  top: number
  bottom: number
  footer: number
  number: number | null
  kind: string
  complete: boolean
  index: number
}

export interface ProbeResult {
  frame: string
  width: number
  height: number
  cards: ProbeCard[]
  channel: { channel?: string; adb?: string; serial?: string; window?: number[] }
}

// ------ 导出前预览 ------ //
export interface WordPreviewQuestion {
  index: number
  title: string
  mode: 'text' | 'image'
  paragraphs: string[]
  png: string
}

export interface WordPreviewWarning {
  level: 'warn' | 'error'
  text: string
}

export interface WordPreview {
  filename: string
  scopeTitle: string
  font: string
  fontSize: number
  page: { widthCm: number; heightCm: number; marginCm: number }
  questions: WordPreviewQuestion[]
  skipped: { index: number; reason: string }[]
  warnings: WordPreviewWarning[]
  total: number
  textCount: number
  imageCount: number
}

// ------ 平时成绩登记 ------ //
// “第N次作业 -> 是否完成”的格子表；只记完成与否，没有分数
export type ScoreCells = Record<string, boolean>

export interface ScoreStudent {
  sid: string
  name: string
  // 任意一次作业完成即为 true（用于汇总）
  done: boolean
  cells: ScoreCells
  status: string
  source: string
  updatedAt: string
}

export interface ScoreClassStats {
  total: number
  done: number
  undone: number
  rate: number
}

export interface ScoreClass {
  id: string
  name: string
  source: string
  sheet: string
  createdAt: string
  updatedAt: string
  students: ScoreStudent[]
  stats: ScoreClassStats
}

// 从模拟器成绩管理界面抓下来的一行（临时表格）
export interface ScoreRow {
  id: string
  sid: string
  name: string
  cells: ScoreCells
  done: boolean
  status: string
  // OCR 没能完整识别，需要人工确认
  review: boolean
  screen: number
  raw: string
}

export interface ScoreScreen {
  index: number
  png: string
  rows: number
  added: number
  columns?: number
}

export interface ScoreBatch {
  id: string
  createdAt: string
  updatedAt: string
  shotDir: string
  // 表头解析出来的作业列，顺序即表格列顺序
  columns: string[]
  hasTotal: boolean
  screens: ScoreScreen[]
  rows: ScoreRow[]
  warnings: string[]
}

export interface ScoreTotals {
  classes: number
  total: number
  done: number
  undone: number
  rate: number
  columns: string[]
}

export interface SyncReport {
  rows: number
  matched: number
  applied: number
  cells: number
  unmatched: { sid: string; name: string; screen: number; status: string }[]
  conflicts: { sid: string; name: string; reason: string; screen: number }[]
  byClass: Record<string, { name: string; matched: number; applied: number }>
}

export interface ScoresState {
  classes: ScoreClass[]
  batch: ScoreBatch
  totals: ScoreTotals
  report?: SyncReport
  imported?: { name: string; students: number }[]
  errors?: string[]
  cancelled?: boolean
}

export interface ScorePreview {
  classes: ScoreClass[]
  totals: ScoreTotals
  filename: string
}

// ------ 任务 ------ //
export interface JobLog {
  seq: number
  time: string
  level: 'info' | 'warn' | 'error' | 'success'
  text: string
}

export interface JobProgress {
  current: number
  total: number | null
  label: string
  phase: string
}

export interface JobSnapshot {
  id: string
  kind: string
  title: string
  status: 'running' | 'done' | 'failed' | 'cancelled'
  progress: JobProgress
  logs: JobLog[]
  artifacts: { path: string; meta: Record<string, unknown> }[]
  result: Record<string, any> | null
  error: { code: string; message: string; detail: string } | null
  createdAt: number
  startedAt: number | null
  endedAt: number | null
  elapsed: number
}
