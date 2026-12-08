<!--
  StepUpload.vue —— 第①步：上传扫描件

  负责：
  - 设定批次名（“2026 微观经济学第一次随堂测试”这类）；
  - 上传试卷第一页的图片（原生多选框；浏览器里退回 <input type=file>）；
  - 列出扫描件：序号 / 文件 / 学号 / 状态 / 总分 / 问题，可单删或清空；
  - 「开始识别」是后台任务：轮询进度与日志，完成后刷新批次状态。
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { callTool } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { useJob } from '../../platform/jobs'
import { notify, notifyError } from '../../platform/toast'
import type { ScanPage, ScanState } from '../../platform/types'
import LogConsole from '../../ui/LogConsole.vue'
import ProgressBar from '../../ui/ProgressBar.vue'

const props = defineProps<{ state: ScanState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScanState): void
  (e: 'next'): void
}>()

const job = useJob()
const busy = ref(false)
const title = ref(props.state.batch.title)
const selected = ref<string[]>([])
const confirmClear = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const handled = ref('')

// 选择题标准答案：批次级，保存后立刻按答案重判已识别的卷
const KEY_POINTS_DEFAULT = 2
const keyText = ref(props.state.batch.key?.answers ?? '')
const keyPoints = ref(props.state.batch.key?.points ?? KEY_POINTS_DEFAULT)
const keyBusy = ref(false)

const pages = computed(() => props.state.batch.pages)
const pendingCount = computed(() => pages.value.filter((page) => page.status === 'pending').length)
const running = computed(() => job.running.value)
const storedKey = computed(() => props.state.batch.key)
const keySummary = computed(() => {
  const key = storedKey.value
  if (!key?.answers) return t('examScores.upload.keyCount', { given: 0, count: 20, points: key?.points ?? KEY_POINTS_DEFAULT, max: 0 })
  return t('examScores.upload.keyCount', {
    given: key.given,
    count: 20,
    points: key.points,
    max: key.given * key.points,
  })
})

watch(
  () => props.state.batch.key,
  (key) => {
    keyText.value = key?.answers ?? ''
    keyPoints.value = key?.points ?? KEY_POINTS_DEFAULT
  },
)

async function saveKey() {
  keyBusy.value = true
  try {
    const data = await callTool<ScanState>('exam_scores', 'set_answer_key', {
      answers: keyText.value,
      points: Number(keyPoints.value) || KEY_POINTS_DEFAULT,
    })
    apply(data)
    notify('success', t('examScores.upload.keySaved'), keySummary.value)
  } catch (error) {
    notifyError(error)
  } finally {
    keyBusy.value = false
  }
}

async function clearKey() {
  keyBusy.value = true
  try {
    const data = await callTool<ScanState>('exam_scores', 'clear_answer_key')
    keyText.value = ''
    apply(data)
  } catch (error) {
    notifyError(error)
  } finally {
    keyBusy.value = false
  }
}


watch(
  () => props.state.batch.title,
  (value) => {
    if (!running.value) title.value = value
  },
)

function apply(data: ScanState) {
  emit('updated', data)
}

async function saveTitle() {
  if (!props.state.batch.id || title.value === props.state.batch.title) return
  try {
    const data = await callTool<ScanState>('exam_scores', 'set_title', { title: title.value })
    apply(data)
  } catch (error) {
    notifyError(error)
  }
}

async function pickFiles() {
  busy.value = true
  try {
    const data = await callTool<ScanState & { cancelled?: boolean }>('exam_scores', 'pick_files', {
      title: title.value.trim(),
    })
    if (data.cancelled) return
    apply(data)
    reportImport(data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

/** 原生对话框不可用时（开发模式的浏览器里）走 base64 导入。 */
async function onFilesPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length) return

  busy.value = true
  try {
    const payload = await Promise.all(
      files.map(async (file) => ({ name: file.name, dataBase64: await toBase64(file) })),
    )
    const data = await callTool<ScanState>('exam_scores', 'import_files', {
      files: payload,
      title: title.value.trim(),
    })
    apply(data)
    reportImport(data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

function toBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const text = String(reader.result ?? '')
      resolve(text.includes(',') ? text.slice(text.indexOf(',') + 1) : text)
    }
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

function reportImport(data: ScanState) {
  if (data.imported) {
    notify('success', t('examScores.upload.imported', { n: data.imported }))
  }
  for (const message of data.errors ?? []) notify('error', message)
}

async function startRecognize() {
  handled.value = ''
  if (!pages.value.length) {
    notify('info', t('examScores.upload.noPages'))
    return
  }
  try {
    await job.start('exam_scores', 'start_recognize', {})
  } catch (error) {
    notifyError(error)
  }
}

async function cancelJob() {
  try {
    await job.cancel()
  } catch (error) {
    notifyError(error)
  }
}

watch(
  () => job.snapshot.value?.status,
  async (status) => {
    const snapshot = job.snapshot.value
    if (!snapshot || status === 'running' || handled.value === snapshot.id) return
    handled.value = snapshot.id
    if (snapshot.status === 'failed') {
      notifyError({
        message: snapshot.error?.message || t('export.job.failed'),
        detail: snapshot.error?.detail,
      })
      return
    }
    if (snapshot.status === 'cancelled') {
      notify('info', t('export.job.cancelled'))
    }
    try {
      apply(await callTool<ScanState>('exam_scores', 'state'))
    } catch (error) {
      notifyError(error)
    }
    if (snapshot.status === 'done') {
      notify('success', t('examScores.upload.done'), t('examScores.upload.next'))
    }
  },
)

async function removeSelected() {
  if (!selected.value.length) return
  busy.value = true
  try {
    const data = await callTool<ScanState>('exam_scores', 'remove_pages', { ids: selected.value })
    selected.value = []
    apply(data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

async function clearBatch() {
  if (!confirmClear.value) {
    confirmClear.value = true
    return
  }
  confirmClear.value = false
  busy.value = true
  try {
    const data = await callTool<ScanState>('exam_scores', 'batch_clear')
    selected.value = []
    apply(data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

function toggleAll(event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  selected.value = checked ? pages.value.map((page) => page.id) : []
}

function scoreOf(page: ScanPage): string {
  const total = page.scores?.total
  if (!total || total.blank) return ''
  return String(total.value)
}

function statusText(page: ScanPage): string {
  return t(`examScores.status.${page.status}`)
}
</script>

<template>
  <div class="upload">
    <section class="panel form">
      <div class="panel-head">
        <span>{{ t('examScores.upload.title') }}</span>
        <span class="muted">{{ t('examScores.upload.imageMode') }}</span>
      </div>
      <div class="panel-body">
        <div class="field">
          <label class="field-label">{{ t('examScores.upload.titleLabel') }}</label>
          <div class="row">
            <input
              v-model="title"
              class="input"
              :placeholder="t('examScores.upload.titlePlaceholder')"
              @blur="saveTitle"
            />
          </div>
        </div>

        <div class="actions">
          <button class="btn primary" :disabled="busy || running" @click="pickFiles">
            {{ t('examScores.upload.pick') }}
          </button>
          <button class="btn" :disabled="busy || running" @click="fileInput?.click()">
            {{ t('examScores.upload.pickFallback') }}
          </button>
          <input
            ref="fileInput"
            class="sr-only"
            type="file"
            multiple
            accept=".png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp"
            @change="onFilesPicked"
          />
        </div>

        <p class="hint">{{ t('examScores.upload.hint') }}</p>

        <div class="key-block">
          <div class="section-title">
            <span>{{ t('examScores.upload.keyTitle') }}</span>
            <span class="muted">{{ keySummary }}</span>
          </div>
          <textarea
            v-model="keyText"
            class="input key-input"
            rows="3"
            :placeholder="t('examScores.upload.keyPlaceholder')"
          />
          <div class="actions">
            <label class="points">
              {{ t('examScores.upload.keyPoints') }}
              <input
                v-model.number="keyPoints"
                class="input points-input"
                type="number"
                min="1"
                max="40"
              />
            </label>
            <button
              class="btn primary sm"
              :disabled="keyBusy || !keyText.trim() || !props.state.batch.id"
              @click="saveKey"
            >
              {{ t('examScores.upload.keySave') }}
            </button>
            <button
              v-if="storedKey?.answers"
              class="btn danger sm"
              :disabled="keyBusy"
              @click="clearKey"
            >
              {{ t('examScores.upload.keyClear') }}
            </button>
          </div>
          <p class="hint warn" v-if="storedKey?.answers && !storedKey.complete">
            {{ t('examScores.upload.keyIncomplete') }}
          </p>
          <p class="hint warn" v-if="storedKey?.stray?.length">
            {{ t('examScores.upload.keyStray', { letters: storedKey.stray.join('、') }) }}
          </p>
        </div>

        <div class="actions">
          <button class="btn primary" :disabled="!pendingCount || running" @click="startRecognize">
            {{ t('examScores.upload.recognize') }}
          </button>
          <button
            v-if="running"
            class="btn danger"
            @click="cancelJob"
          >
            {{ t('examScores.upload.cancel') }}
          </button>
          <span class="spacer" />
          <button v-if="selected.length" class="btn danger sm" :disabled="busy" @click="removeSelected">
            {{ t('examScores.upload.remove') }} ({{ selected.length }})
          </button>
        </div>

        <div v-if="job.snapshot.value" class="job">
          <ProgressBar
            :progress="job.progress.value"
            :elapsed="job.snapshot.value.elapsed"
            :done="!running"
          />
          <LogConsole :logs="job.logs.value" :show-head="false" />
        </div>

        <div class="footer">
          <button
            v-if="pages.length"
            class="btn danger sm"
            :disabled="busy || running"
            @click="clearBatch"
          >
            {{ confirmClear ? t('examScores.upload.clearConfirm') : t('examScores.upload.clear') }}
          </button>
          <span class="spacer" />
          <button class="btn" :disabled="!pages.length" @click="emit('next')">
            {{ t('examScores.upload.next') }}
          </button>
        </div>
      </div>
    </section>

    <section class="panel list">
      <div class="panel-head">
        <span>{{ t('examScores.upload.listTitle') }}</span>
        <span class="muted">{{ t('examScores.export.pages') }} {{ pages.length }}</span>
      </div>
      <div class="panel-body">
        <div v-if="!pages.length" class="empty">{{ t('examScores.upload.empty') }}</div>

        <table v-else class="table">
          <thead>
            <tr>
              <th class="check">
                <input
                  type="checkbox"
                  :checked="selected.length === pages.length && pages.length > 0"
                  @change="toggleAll"
                />
              </th>
              <th class="num-col">{{ t('examScores.upload.colSeq') }}</th>
              <th>{{ t('examScores.upload.colFile') }}</th>
              <th>{{ t('examScores.upload.colSid') }}</th>
              <th>{{ t('examScores.upload.colStatus') }}</th>
              <th class="num-col">{{ t('examScores.upload.colScore') }}</th>
              <th>{{ t('examScores.upload.colIssues') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="page in pages" :key="page.id">
              <td class="check">
                <input v-model="selected" type="checkbox" :value="page.id" />
              </td>
              <td class="num-col mono">{{ page.seq }}</td>
              <td class="file-cell">{{ page.file }}</td>
              <td class="mono">{{ page.sid || '—' }}</td>
              <td>
                <span class="badge" :class="page.status">{{ statusText(page) }}</span>
              </td>
              <td class="num-col mono">{{ scoreOf(page) || '—' }}</td>
              <td>
                <span v-if="page.issues.length" class="badge danger">
                  {{ page.issues.length }}
                </span>
                <span v-else class="muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.upload {
  height: 100%;
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

.form .panel-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.key-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.input.key-input {
  height: auto;
  padding: 8px 10px;
  resize: vertical;
  font-family: var(--font-mono);
  font-size: 12px;
  letter-spacing: 0.08em;
  line-height: 1.6;
}

.points {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
  font-size: 12px;
}

.input.points-input {
  width: 64px;
  height: 28px;
  padding: 0 8px;
  text-align: center;
}

.job {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 4px;
  border-top: 1px solid var(--line);
}

.footer {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.table th,
.table td {
  padding: 7px 8px;
  border-bottom: 1px solid var(--line);
  text-align: left;
  vertical-align: middle;
}

.table th {
  color: var(--muted);
  font-weight: 500;
  font-size: 11px;
  letter-spacing: 0.04em;
}

.check {
  width: 32px;
}

.num-col {
  text-align: right;
  white-space: nowrap;
}

.file-cell {
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge.pending {
  background: rgba(242, 193, 78, 0.12);
  color: var(--warn);
}

.badge.recognized {
  background: rgba(62, 224, 196, 0.12);
  color: var(--brand);
}

.badge.confirmed {
  background: rgba(89, 212, 153, 0.14);
  color: var(--ok);
}

.badge.failed {
  background: rgba(255, 95, 109, 0.12);
  color: var(--danger);
}
</style>
