<!--
  StepFetch.vue —— 第②步：抓取成绩管理界面 + 同步

  负责：
  - 连接模拟器、环境自检、开始抓取（后台任务，轮询日志与进度）；
  - 抓取结果落到“临时表格”：每行一个学生，每列一次作业（第N次作业），
    格子里勾着就是完成；学号/姓名/每个格子都能改，改完点「保存修改」；
  - 「同步到名单」把格子写回班级名单，只登记完成与否（分数一律不落库）。
-->
<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { callTool, invoke } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { useJob } from '../../platform/jobs'
import { getSettings, loadSettings } from '../../platform/settings'
import { notify, notifyError } from '../../platform/toast'
import type { EnvStatus, ScoreRow, ScoresState } from '../../platform/types'
import LogConsole from '../../ui/LogConsole.vue'
import ProgressBar from '../../ui/ProgressBar.vue'

const props = defineProps<{ state: ScoresState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScoresState): void
  (e: 'refresh'): void
  (e: 'next'): void
}>()

const job = useJob()
const env = ref<EnvStatus | null>(null)
const screens = ref(0) // 0 = 一直抓到列表到底
const connectAddress = ref('127.0.0.1:16384')
const onlyDone = ref(false)
const busy = ref(false)
const handled = ref('')
const confirmClear = ref(false)
const report = ref<ScoresState['report'] | null>(null)

// 本地的可编辑副本：改了不立刻写盘，点“保存修改”才提交
const draft = ref<ScoreRow[]>([])

const cfg = computed(() => getSettings('regular_scores'))
const warnings = computed(() => props.state.batch.warnings ?? [])
// 列名去重：旧数据里可能同一列存了两遍，界面上重复渲染会更难看懂
const columns = computed(() => Array.from(new Set(props.state.batch.columns ?? [])))
const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(props.state.batch.rows))

// 待确认：认不到学号、或分数没归到列上的行，必须让老师一眼看见
const reviewRows = computed(() => draft.value.filter((row) => row.review))
const reviewCount = computed(() => reviewRows.value.length)
const onlyReview = ref(false)
const visibleRows = computed(() =>
  onlyReview.value ? reviewRows.value : draft.value,
)

function resetDraft() {
  draft.value = props.state.batch.rows.map((row) => ({
    ...row,
    cells: { ...(row.cells ?? {}) },
  }))
}

watch(() => props.state.batch.rows, resetDraft, { immediate: true, deep: false })

function doneCount(row: ScoreRow): number {
  return Object.values(row.cells ?? {}).filter(Boolean).length
}

async function loadConfig() {
  try {
    if (!Object.keys(cfg.value).length) await loadSettings('regular_scores')
    screens.value = Number(cfg.value.capture?.screens ?? 0)
    connectAddress.value = String(cfg.value.device?.connectAddress ?? '127.0.0.1:16384')
  } catch (error) {
    notifyError(error)
  }
}

async function refreshEnv() {
  try {
    env.value = await invoke<EnvStatus>('env_check', 'regular_scores')
    if (!env.value.tesseract.ok) notify('error', t('env.ocrMissing'), env.value.tesseract.error)
  } catch (error) {
    notifyError(error)
  }
}

async function connectDevice() {
  try {
    const result = await invoke<{ devices: string[]; output: string }>(
      'device_connect',
      connectAddress.value,
      'regular_scores',
    )
    notify(
      result.devices.length ? 'success' : 'error',
      result.devices.length
        ? t('export.device.connected', { n: result.devices.length })
        : t('export.device.noDevice'),
      result.output || result.devices.join(', '),
    )
    await refreshEnv()
  } catch (error) {
    notifyError(error)
  }
}

async function startFetch() {
  handled.value = ''
  report.value = null
  try {
    // 0 = 一直抓到列表到底，这里不能用 `|| 1`：0 会被当成假值变成 1 屏
    const screensValue = Math.max(0, Math.floor(Number(screens.value) || 0))
    await job.start('regular_scores', 'start_fetch', { screens: screensValue })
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
  (status) => {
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
      return
    }
    if (snapshot.kind === 'score_fetch') {
      notify(
        'success',
        t('regularScores.fetch.batch'),
        `${snapshot.result?.rows ?? 0} 人 · ${snapshot.result?.screens ?? 0} 屏`,
      )
      emit('refresh')
    }
  },
)

async function saveEdits() {
  busy.value = true
  try {
    const rows = draft.value.map((row) => ({
      id: row.id,
      sid: row.sid,
      name: row.name,
      cells: row.cells,
    }))
    const data = await callTool<{ batch: ScoresState['batch'] }>(
      'regular_scores',
      'batch_update',
      { rows },
    )
    emit('refresh')
    draft.value = data.batch.rows.map((row) => ({
      ...row,
      cells: { ...(row.cells ?? {}) },
    }))
    notify('success', t('regularScores.fetch.saved'))
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

function toggleCell(row: ScoreRow, label: string) {
  row.cells = { ...(row.cells ?? {}), [label]: !row.cells?.[label] }
}

async function removeRow(row: ScoreRow) {
  busy.value = true
  try {
    await callTool('regular_scores', 'batch_update', { remove: [row.id] })
    emit('refresh')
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
    await callTool('regular_scores', 'batch_clear')
    report.value = null
    emit('refresh')
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

async function syncToRoster() {
  busy.value = true
  try {
    if (dirty.value) await saveEdits()
    const data = await callTool<ScoresState>('regular_scores', 'sync', {
      onlyDone: onlyDone.value,
    })
    report.value = data.report ?? null
    emit('updated', data)
    const summary = data.report
      ? t('regularScores.fetch.reportSummary', {
          matched: data.report.matched,
          applied: data.report.applied,
          cells: data.report.cells,
        })
      : ''
    notify('success', t('regularScores.fetch.report'), summary)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  await loadConfig()
  await refreshEnv()
})
</script>

<template>
  <div class="fetch">
    <section class="panel left">
      <div class="panel-head">
        <span>{{ t('regularScores.fetch.title') }}</span>
        <span v-if="job.running.value" class="badge warn">{{ t('regularScores.job.running') }}</span>
      </div>
      <div class="panel-body">
        <p class="hint">{{ t('regularScores.fetch.hint') }}</p>

        <div class="field-row">
          <div class="field">
            <label class="field-label">{{ t('regularScores.fetch.screens') }}</label>
            <input v-model.number="screens" class="input mono" type="number" min="0" max="50" />
            <div class="hint">{{ t('regularScores.hint.screens') }}</div>
          </div>
          <div class="field">
            <label class="field-label">{{ t('export.capture.connectAddress') }}</label>
            <div class="path-field">
              <input v-model="connectAddress" class="input mono" />
              <button class="btn sm" :disabled="job.running.value" @click="connectDevice">
                {{ t('regularScores.fetch.connect') }}
              </button>
            </div>
          </div>
        </div>

        <div class="actions">
          <button class="btn" :disabled="job.running.value" @click="refreshEnv">
            {{ t('regularScores.fetch.env') }}
          </button>
          <button class="btn primary" :disabled="job.running.value" @click="startFetch">
            {{ t('regularScores.fetch.start') }}
          </button>
          <button v-if="job.running.value" class="btn danger" @click="cancelJob">
            {{ t('action.cancel') }}
          </button>
        </div>

        <div class="env">
          <span class="badge" :class="env?.adb?.devices?.length ? 'brand' : 'warn'">
            adb {{ env?.adb?.devices?.length ?? 0 }}
          </span>
          <span class="badge" :class="env?.tesseract?.ok ? 'brand' : 'danger'">
            OCR {{ env?.tesseract?.ok ? 'OK' : '!' }}
          </span>
          <span class="badge" v-if="state.batch.screens.length">
            {{ t('regularScores.fetch.shots') }} {{ state.batch.screens.length }}
          </span>
          <span class="badge brand" v-if="columns.length">
            {{ t('regularScores.fetch.columns', { n: columns.length }) }}
          </span>
        </div>

        <ProgressBar
          v-if="job.running.value || job.terminal.value"
          :progress="job.progress.value"
          :done="job.terminal.value"
        />
        <LogConsole class="log" :logs="job.logs.value" :show-head="false" />

        <div v-if="warnings.length" class="notes">
          <div class="notes-title">{{ t('regularScores.fetch.warnings') }}</div>
          <div v-for="(item, index) in warnings" :key="index" class="hint warn">· {{ item }}</div>
        </div>

        <div class="sync-box">
          <label class="switch">
            <input v-model="onlyDone" type="checkbox" />
            <span>{{ t('regularScores.fetch.onlyDone') }}</span>
          </label>
          <p class="hint">{{ t('regularScores.fetch.onlyDoneHint') }}</p>
          <button
            class="btn primary block"
            :disabled="busy || !state.batch.rows.length || !state.classes.length"
            @click="syncToRoster"
          >
            {{ t('regularScores.fetch.sync') }}
          </button>
        </div>

        <div v-if="report" class="report">
          <div class="notes-title">{{ t('regularScores.fetch.report') }}</div>
          <div class="hint">
            {{
              t('regularScores.fetch.reportSummary', {
                matched: report.matched,
                applied: report.applied,
                cells: report.cells,
              })
            }}
          </div>
          <div v-if="report.unmatched.length" class="hint warn">
            {{ t('regularScores.fetch.unmatched', { n: report.unmatched.length }) }}
            <div v-for="item in report.unmatched.slice(0, 8)" :key="`${item.sid}-${item.name}`">
              · {{ item.sid || '—' }} {{ item.name || '—' }}
            </div>
          </div>
          <div v-if="report.conflicts.length" class="hint warn">
            {{ t('regularScores.fetch.conflicts', { n: report.conflicts.length }) }}
            <div v-for="(item, index) in report.conflicts.slice(0, 8)" :key="index">
              · {{ item.name || item.sid }} — {{ item.reason }}
            </div>
          </div>
        </div>

        <div class="footer">
          <button class="btn" :disabled="!state.classes.length" @click="emit('next')">
            {{ t('regularScores.fetch.next') }}
          </button>
        </div>
      </div>
    </section>

    <section class="panel right">
      <div class="panel-head">
        <span>{{ t('regularScores.fetch.batch') }}</span>
        <span class="muted">{{ t('regularScores.fetch.rows', { n: draft.length }) }}</span>
      </div>

      <div v-if="draft.length" class="review-bar" :class="{ active: reviewCount > 0 }">
        <span class="review-count">
          <template v-if="reviewCount">
            ⚠ {{ t('regularScores.fetch.reviewCount', { n: reviewCount }) }}
          </template>
          <template v-else>{{ t('regularScores.fetch.noReview') }}</template>
        </span>
        <span class="spacer" />
        <button
          v-if="reviewCount"
          class="btn sm"
          :class="{ primary: onlyReview }"
          @click="onlyReview = !onlyReview"
        >
          {{ onlyReview ? t('regularScores.fetch.showAll') : t('regularScores.fetch.onlyReview') }}
        </button>
      </div>

      <div class="table-wrap">
        <div v-if="!draft.length" class="empty">{{ t('regularScores.fetch.batchEmpty') }}</div>
        <div v-else-if="!visibleRows.length" class="empty">
          {{ t('regularScores.fetch.noReviewRows') }}
        </div>
        <table v-else class="table">
          <thead>
            <tr>
              <th class="mark-col" />
              <th class="sid-col">{{ t('regularScores.fetch.colSid') }}</th>
              <th class="name-col">{{ t('regularScores.fetch.colName') }}</th>
              <th
                v-for="label in columns"
                :key="label"
                class="cell-col"
                :title="label"
              >
                {{ label }}
              </th>
              <th class="count-col">{{ t('regularScores.fetch.colCount') }}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in visibleRows"
              :key="row.id"
              :class="{ review: row.review }"
              :title="row.review ? row.raw : ''"
            >
              <td class="mark-col">
                <span v-if="row.review" class="review-flag">⚠</span>
              </td>
              <td class="sid-col">
                <input
                  v-model="row.sid"
                  class="input cell mono"
                  :class="{ invalid: !row.sid }"
                  :placeholder="t('regularScores.fetch.sidPh')"
                  @input="row.review = !row.sid"
                />
              </td>
              <td class="name-col">
                <span v-if="row.name" class="name-text">{{ row.name }}</span>
                <span v-else class="name-missing">{{ t('regularScores.fetch.nameMissing') }}</span>
              </td>
              <td v-for="label in columns" :key="label" class="cell-col">
                <button
                  class="cell-btn"
                  :class="{ on: row.cells?.[label] }"
                  :title="label"
                  @click="toggleCell(row, label)"
                >
                  {{ row.cells?.[label] ? '✓' : '' }}
                </button>
              </td>
              <td class="count-col mono">{{ doneCount(row) }}/{{ columns.length }}</td>
              <td class="del-col">
                <button class="btn ghost sm" :title="t('regularScores.fetch.removeRow')" @click="removeRow(row)">
                  ✕
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="table-foot">
        <button class="btn sm" :disabled="busy || !dirty" @click="saveEdits">
          {{ t('regularScores.fetch.save') }}
        </button>
        <span class="hint" v-if="dirty">{{ t('regularScores.fetch.unsaved') }}</span>
        <span class="spacer" />
        <button v-if="draft.length" class="btn danger sm" :disabled="busy" @click="clearBatch">
          {{ confirmClear ? t('regularScores.fetch.clearConfirm') : t('regularScores.fetch.clear') }}
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.fetch {
  height: 100%;
  display: grid;
  grid-template-columns: 360px minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

.left .panel-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: auto;
}

.path-field {
  display: flex;
  gap: 8px;
}

.path-field .input {
  flex: 1;
  min-width: 0;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.env {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.log {
  flex: 1;
  min-height: 120px;
  max-height: 200px;
}

.notes,
.report,
.sync-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.notes-title {
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--muted);
  text-transform: uppercase;
}

.switch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.footer {
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.right {
  min-height: 0;
}

.table-wrap {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.table th,
.table td {
  padding: 5px 6px;
  border-bottom: 1px solid var(--line);
  text-align: left;
  white-space: nowrap;
}

.table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--surface);
  color: var(--muted);
  font-weight: 500;
  font-size: 11px;
}

.table tr.review td {
  background: rgba(242, 193, 78, 0.16);
  border-top: 1px solid rgba(242, 193, 78, 0.45);
  border-bottom: 1px solid rgba(242, 193, 78, 0.45);
}

.table tr.review td.mark-col {
  box-shadow: inset 4px 0 0 var(--warn);
}

.review-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  color: var(--muted);
}

.review-bar.active {
  background: rgba(242, 193, 78, 0.14);
  border-bottom-color: rgba(242, 193, 78, 0.5);
}

.review-bar.active .review-count {
  color: var(--warn);
  font-weight: 600;
}

.review-flag {
  color: var(--warn);
  font-size: 15px;
  line-height: 1;
}

.mark-col {
  width: 26px;
  text-align: center;
}

.name-text {
  color: var(--text);
}

.name-missing {
  color: var(--warn);
  font-size: 11px;
}

.input.invalid {
  border-color: var(--warn);
  background: rgba(242, 193, 78, 0.1);
}

.sid-col {
  min-width: 96px;
}

.name-col {
  min-width: 96px;
}

.cell-col {
  width: 74px;
  text-align: center;
  font-size: 11px;
}

.count-col {
  width: 56px;
  text-align: center;
  color: var(--muted);
}

.del-col {
  width: 40px;
}

.cell {
  height: 26px;
  padding: 0 6px;
  min-width: 80px;
}

.cell-btn {
  width: 26px;
  height: 26px;
  border: 1px solid var(--line-strong);
  border-radius: 6px;
  background: transparent;
  color: var(--brand);
  cursor: pointer;
  font-size: 13px;
  line-height: 1;
}

.cell-btn.on {
  border-color: rgba(62, 224, 196, 0.45);
  background: var(--brand-soft);
}

.table-foot {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-top: 1px solid var(--line);
}
</style>
