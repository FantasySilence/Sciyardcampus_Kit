<!--
  StepExport.vue —— 第③步：统计与导出

  负责：
  - 展示导出前的统计（份数/状态/平均/最高/最低/及格率/分数段/各题型均分）；
  - 文件名与覆盖选项，导出 Excel（后台任务）；
  - 导出后可直接打开文件或输出目录；
  - 明细预览表：序号 / 学号 / 姓名 / 总分 / 求和 / 状态。
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { callTool, invoke } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { useJob } from '../../platform/jobs'
import { notify, notifyError } from '../../platform/toast'
import type { ScanPage, ScanPreview, ScanState } from '../../platform/types'
import ProgressBar from '../../ui/ProgressBar.vue'

const props = defineProps<{ state: ScanState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScanState): void
  (e: 'back'): void
}>()

const job = useJob()
const preview = ref<ScanPreview | null>(null)
const filename = ref('')
const overwrite = ref(false)
const busy = ref(false)
const handled = ref('')
const output = ref<{ path: string; name: string } | null>(null)

const KEYS = ['choice', 'drawing', 'analysis', 'calc', 'total'] as const
const LABELS: Record<string, string> = {
  choice: 'examScores.field.choice',
  drawing: 'examScores.field.drawing',
  analysis: 'examScores.field.analysis',
  calc: 'examScores.field.calc',
  total: 'examScores.field.total',
}

const pages = computed(() => props.state.batch.pages)
const exportable = computed(() =>
  pages.value.filter((page) => page.status === 'confirmed' || page.status === 'recognized'),
)
const skipped = computed(() => pages.value.length - exportable.value.length)
const summary = computed(() => preview.value?.export ?? null)
const hasKey = computed(() => (props.state.batch.key?.answers ?? '').length > 0)

const bands = computed(() => {
  const value = summary.value
  if (!value) return []
  return Object.entries(value.bands ?? {})
})

const averages = computed(() => {
  const value = summary.value
  if (!value) return []
  return KEYS.map((key) => ({ key, value: value.averages?.[key] ?? null }))
})

async function loadPreview() {
  try {
    preview.value = await callTool<ScanPreview>('exam_scores', 'preview')
    if (!filename.value) filename.value = preview.value.filename
  } catch (error) {
    notifyError(error)
  }
}

function refreshPreview() {
  loadPreview()
}

async function startExport() {
  handled.value = ''
  busy.value = true
  try {
    await job.start('exam_scores', 'start_export', {
      filename: filename.value.trim(),
      overwrite: overwrite.value,
    })
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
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
    if (snapshot.status === 'cancelled') return
    const result = snapshot.result as { path?: string; name?: string } | null
    if (result?.path) {
      output.value = { path: result.path, name: result.name ?? '' }
      notify('success', t('examScores.export.done', { name: result.name ?? '' }))
    }
  },
)

async function openFile() {
  if (!output.value) return
  try {
    await invoke('open_path', output.value.path)
  } catch (error) {
    notifyError(error)
  }
}

async function openDir() {
  try {
    await invoke('open_path', 'resources/scan_output')
  } catch (error) {
    notifyError(error)
  }
}

function totalOf(page: ScanPage): string {
  const item = page.scores?.total
  if (!item || item.blank) return '—'
  return String(item.value)
}

function statusLabel(page: ScanPage): string {
  return t(`examScores.status.${page.status}`)
}

loadPreview()
</script>

<template>
  <div class="export">
    <section class="panel form">
      <div class="panel-head">
        <span>{{ t('examScores.export.summary') }}</span>
        <span class="muted">{{ t('examScores.export.pages') }} {{ pages.length }}</span>
      </div>
      <div class="panel-body">
        <div class="stats" v-if="summary">
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.pages') }}</span>
            <span class="stat-value mono">{{ summary.pages }}</span>
          </div>
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.confirmed') }}</span>
            <span class="stat-value mono">{{ summary.confirmed }}</span>
          </div>
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.average') }}</span>
            <span class="stat-value mono">{{ summary.average }}</span>
          </div>
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.high') }}</span>
            <span class="stat-value mono">{{ summary.high }}</span>
          </div>
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.low') }}</span>
            <span class="stat-value mono">{{ summary.low }}</span>
          </div>
          <div class="stat">
            <span class="stat-label">{{ t('examScores.export.passRate') }}</span>
            <span class="stat-value mono">{{ Math.round(summary.passRate * 100) }}%</span>
          </div>
          <template v-if="hasKey">
            <div class="stat">
              <span class="stat-label">
                {{ t('examScores.export.choiceAverage') }} · {{ summary.choiceMax }}
              </span>
              <span class="stat-value mono">{{ summary.choiceAverage ?? '—' }}</span>
            </div>
            <div class="stat">
              <span class="stat-label">{{ t('examScores.export.choiceWrong') }}</span>
              <span class="stat-value mono">{{ summary.choiceWrong }}</span>
            </div>
            <div class="stat">
              <span class="stat-label">{{ t('examScores.export.choiceConflict') }}</span>
              <span class="stat-value mono">{{ summary.choiceConflict }}</span>
            </div>
          </template>
        </div>

        <p class="hint warn" v-if="!hasKey">{{ t('examScores.export.noKey') }}</p>

        <div class="sub" v-if="bands.length">
          <div class="section-title">{{ t('examScores.export.bands') }}</div>
          <div class="row-wrap">
            <span class="badge" v-for="[label, count] in bands" :key="label">
              {{ label }} · {{ count }}
            </span>
          </div>
        </div>

        <div class="sub" v-if="averages.length">
          <div class="section-title">{{ t('examScores.export.byKind') }}</div>
          <div class="row-wrap">
            <span class="badge" v-for="item in averages" :key="item.key">
              {{ t(LABELS[item.key]) }} {{ item.value ?? '—' }}
            </span>
          </div>
        </div>

        <p class="hint" v-if="skipped">{{ t('examScores.export.skipped', { n: skipped }) }}</p>

        <div class="field">
          <label class="field-label">{{ t('examScores.export.filename') }}</label>
          <input v-model="filename" class="input" @change="refreshPreview" />
        </div>

        <label class="switch">
          <input v-model="overwrite" type="checkbox" />
          <span>{{ t('examScores.export.overwrite') }}</span>
        </label>

        <div v-if="job.snapshot.value" class="job">
          <ProgressBar
            :progress="job.progress.value"
            :elapsed="job.snapshot.value.elapsed"
            :done="!job.running.value"
          />
        </div>

        <div class="row-wrap">
          <button class="btn primary" :disabled="busy || job.running.value" @click="startExport">
            {{ t('examScores.export.start') }}
          </button>
          <button v-if="output" class="btn" @click="openFile">
            {{ t('examScores.export.open') }}
          </button>
          <button class="btn" @click="openDir">{{ t('examScores.export.openDir') }}</button>
        </div>

        <p class="hint">{{ t('examScores.export.hint') }}</p>

        <div class="footer">
          <button class="btn ghost" @click="emit('back')">
            {{ t('examScores.export.back') }}
          </button>
        </div>
      </div>
    </section>

    <section class="panel list">
      <div class="panel-head">
        <span>{{ t('examScores.export.listTitle') }}</span>
        <span class="muted">{{ exportable.length }}</span>
      </div>
      <div class="panel-body">
        <div v-if="!pages.length" class="empty">{{ t('examScores.export.empty') }}</div>
        <table v-else class="table">
          <thead>
            <tr>
              <th class="num-col">#</th>
              <th>{{ t('examScores.review.sid') }}</th>
              <th>{{ t('examScores.review.name') }}</th>
              <th class="num-col">{{ t('examScores.field.choice') }}</th>
              <th class="num-col">{{ t('examScores.field.drawing') }}</th>
              <th class="num-col">{{ t('examScores.field.analysis') }}</th>
              <th class="num-col">{{ t('examScores.field.calc') }}</th>
              <th class="num-col">{{ t('examScores.field.total') }}</th>
              <th class="num-col">{{ t('examScores.review.sumCheck') }}</th>
              <th>{{ t('examScores.upload.colStatus') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="page in pages" :key="page.id" :class="page.status">
              <td class="num-col mono">{{ page.seq }}</td>
              <td class="mono">{{ page.sid || '—' }}</td>
              <td>{{ page.name || '—' }}</td>
              <td class="num-col mono">{{ page.scores.choice?.blank ? '—' : page.scores.choice?.value ?? '—' }}</td>
              <td class="num-col mono">{{ page.scores.drawing?.blank ? '—' : page.scores.drawing?.value ?? '—' }}</td>
              <td class="num-col mono">{{ page.scores.analysis?.blank ? '—' : page.scores.analysis?.value ?? '—' }}</td>
              <td class="num-col mono">{{ page.scores.calc?.blank ? '—' : page.scores.calc?.value ?? '—' }}</td>
              <td class="num-col mono">{{ totalOf(page) }}</td>
              <td class="num-col">
                <span v-if="page.check?.sumOk" class="badge ok">✓</span>
                <span v-else-if="page.check?.issues?.length" class="badge danger">✗</span>
                <span v-else class="muted">—</span>
              </td>
              <td>
                <span class="badge" :class="page.status">{{ statusLabel(page) }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.export {
  height: 100%;
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

.form .panel-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.stat-label {
  color: var(--muted);
  font-size: 11px;
}

.stat-value {
  font-size: 16px;
}

.sub {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.section-title {
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.switch {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
}

.job {
  padding-top: 4px;
  border-top: 1px solid var(--line);
}

.footer {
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
}

.table th {
  color: var(--muted);
  font-weight: 500;
  font-size: 11px;
}

.num-col {
  text-align: right;
  white-space: nowrap;
}

.badge.ok {
  background: rgba(89, 212, 153, 0.14);
  color: var(--ok);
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
