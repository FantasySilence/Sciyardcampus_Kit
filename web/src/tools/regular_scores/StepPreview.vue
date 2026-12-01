<!--
  StepPreview.vue —— 第③步：预览每人每次作业的完成矩阵并导出 Excel

  负责：
  - 选择要导出的班级（默认全选）；
  - 表格按班分组：行=学生，列=第一次作业/第二次作业…，格子勾着=完成，可直接点改；
  - 文件名列、覆盖开关、导出后台任务、生成后打开文件或目录。
-->
<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { callTool, invoke } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { useJob } from '../../platform/jobs'
import { notify, notifyError } from '../../platform/toast'
import type { ScoreClass, ScorePreview, ScoreStudent, ScoresState } from '../../platform/types'
import ProgressBar from '../../ui/ProgressBar.vue'

const props = defineProps<{ state: ScoresState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScoresState): void
  (e: 'back'): void
}>()

const job = useJob()
const selected = ref<string[]>(props.state.classes.map((item) => item.id))
// 默认文件名由后端 preview 给出，避免前后端各写一份命名规则
const filename = ref('平时成绩登记.xlsx')
const overwrite = ref(false)
const busy = ref(false)
const exported = ref<{ name: string; path: string } | null>(null)
const handled = ref('')

// 列名去重：任何来源的列都只显示一次
const columns = computed(() => Array.from(new Set(props.state.totals.columns ?? [])))

// 预览按学号去重：同一个学号（跨班重复导入等）只显示第一次出现的那一行
const firstClassOfSid = computed(() => {
  const map = new Map<string, string>()
  for (const item of props.state.classes) {
    if (!selected.value.includes(item.id)) continue
    for (const student of item.students) {
      if (student.sid && !map.has(student.sid)) map.set(student.sid, item.id)
    }
  }
  return map
})

const classes = computed<ScoreClass[]>(() =>
  props.state.classes
    .filter((item) => selected.value.includes(item.id))
    .map((item) => {
      const students = item.students.filter(
        (student) => !student.sid || firstClassOfSid.value.get(student.sid) === item.id,
      )
      const done = students.filter((student) => student.done).length
      return {
        ...item,
        students,
        stats: {
          total: students.length,
          done,
          undone: students.length - done,
          rate: students.length ? done / students.length : 0,
        },
      }
    }),
)

const dedupSkipped = computed(() => {
  const total = props.state.classes
    .filter((item) => selected.value.includes(item.id))
    .reduce((sum, item) => sum + item.students.length, 0)
  const shown = classes.value.reduce((sum, item) => sum + item.students.length, 0)
  return Math.max(0, total - shown)
})

const totalsSize = computed(() =>
  classes.value.reduce((sum, item) => sum + item.students.length, 0),
)

// 每次作业的完成人数（分母是所选班级总人数；空格子算没交）
const columnStats = computed(() =>
  columns.value.map((label) => {
    const students = classes.value.flatMap((item) => item.students)
    const done = students.filter((student) => student.cells?.[label]).length
    return { label, done, total: students.length }
  }),
)

function toggleAll(value: boolean) {
  selected.value = value ? props.state.classes.map((item) => item.id) : []
}

async function toggleCell(item: ScoreClass, student: ScoreStudent, label: string) {
  busy.value = true
  try {
    const data = await callTool<ScoresState>('regular_scores', 'set_done', {
      classId: item.id,
      sid: student.sid,
      name: student.name,
      label,
      done: !student.cells?.[label],
    })
    emit('updated', data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

async function exportExcel() {
  if (!selected.value.length) {
    notify('error', t('regularScores.preview.noSelection'))
    return
  }
  handled.value = ''
  try {
    await job.start('regular_scores', 'start_export', {
      filename: filename.value.trim(),
      classIds: selected.value,
      overwrite: overwrite.value,
    })
  } catch (error) {
    notifyError(error)
  }
}

async function openResult(kind: 'file' | 'folder') {
  if (!exported.value) return
  try {
    const target =
      kind === 'file'
        ? exported.value.path
        : exported.value.path.split('/').slice(0, -1).join('/')
    await invoke('open_path', target)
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

// 导出完成后提示结果（列表本身由父组件刷新）
watch(
  () => job.snapshot.value?.status,
  (status) => {
    const snapshot = job.snapshot.value
    if (!snapshot || status === 'running' || handled.value === snapshot.id) return
    handled.value = snapshot.id

    if (snapshot.status === 'failed') {
      const code = snapshot.error?.code
      if (code === 'FILE_EXISTS') {
        notifyError({
          message: t('regularScores.preview.fileExists'),
          detail: t('regularScores.preview.fileExistsHint'),
        })
        return
      }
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
    if (snapshot.kind === 'score_export' && snapshot.result) {
      exported.value = {
        name: String(snapshot.result.name ?? ''),
        path: String(snapshot.result.path ?? ''),
      }
      notify(
        'success',
        t('regularScores.preview.exported'),
        t('regularScores.preview.summary', {
          classes: snapshot.result.classes ?? 0,
          total: snapshot.result.total ?? 0,
          columns: (snapshot.result.columns ?? []).length,
        }),
      )
    }
  },
)

onMounted(async () => {
  try {
    const data = await callTool<ScorePreview>('regular_scores', 'preview', {})
    if (data.filename) filename.value = data.filename
  } catch {
    // 拿不到默认文件名也不影响导出：后端会用同样的规则兜底
  }
})
</script>

<template>
  <div class="preview">
    <section class="panel left">
      <div class="panel-head">
        <span>{{ t('regularScores.preview.title') }}</span>
        <span class="muted">{{ t('regularScores.preview.people', { n: totalsSize }) }}</span>
      </div>
      <div class="panel-body">
        <div class="row-wrap">
          <button class="btn sm" @click="toggleAll(true)">
            {{ t('regularScores.preview.selectAll') }}
          </button>
          <button class="btn sm" @click="toggleAll(false)">
            {{ t('regularScores.preview.selectNone') }}
          </button>
        </div>

        <div class="classes">
          <label v-for="item in state.classes" :key="item.id" class="class-row">
            <input v-model="selected" type="checkbox" :value="item.id" />
            <span class="class-name">{{ item.name }}</span>
            <span class="hint mono">{{ item.stats.done }}/{{ item.stats.total }}</span>
          </label>
        </div>

        <p class="hint">{{ t('regularScores.preview.manualHint') }}</p>
        <p v-if="dedupSkipped" class="hint warn">
          {{ t('regularScores.preview.dedupNote', { n: dedupSkipped }) }}
        </p>

        <div class="field">
          <label class="field-label">{{ t('regularScores.preview.filename') }}</label>
          <input v-model="filename" class="input mono" />
          <div class="hint">{{ t('regularScores.preview.filenameHint') }}</div>
        </div>

        <label class="switch">
          <input v-model="overwrite" type="checkbox" />
          <span>{{ t('regularScores.preview.overwrite') }}</span>
        </label>

        <div class="actions">
          <button
            class="btn primary"
            :disabled="job.running.value || !selected.length"
            @click="exportExcel"
          >
            {{ t('regularScores.preview.export') }}
          </button>
          <button v-if="job.running.value" class="btn danger" @click="cancelJob">
            {{ t('action.cancel') }}
          </button>
          <button class="btn" @click="emit('back')">
            {{ t('regularScores.preview.back') }}
          </button>
        </div>

        <ProgressBar
          v-if="job.running.value || job.terminal.value"
          :progress="job.progress.value"
          :done="job.terminal.value"
        />

        <div v-if="exported" class="result">
          <div class="result-name mono">{{ exported.name }}</div>
          <div class="row-wrap">
            <button class="btn sm" @click="openResult('file')">
              {{ t('regularScores.preview.openFile') }}
            </button>
            <button class="btn sm" @click="openResult('folder')">
              {{ t('regularScores.preview.openFolder') }}
            </button>
          </div>
        </div>

        <div v-if="columnStats.length" class="stats">
          <div class="notes-title">{{ t('regularScores.preview.columnStats') }}</div>
          <div v-for="item in columnStats" :key="item.label" class="stat-row">
            <span>{{ item.label }}</span>
            <span class="mono">{{ item.done }}/{{ item.total }}</span>
          </div>
        </div>
      </div>
    </section>

    <section class="panel right">
      <div class="panel-head">
        <span>{{ t('regularScores.preview.matrix') }}</span>
        <span class="muted">{{ t('regularScores.preview.people', { n: totalsSize }) }}</span>
      </div>

      <div class="table-wrap">
        <div v-if="!classes.length" class="empty">{{ t('regularScores.preview.empty') }}</div>
        <table v-else class="table">
          <thead>
            <tr>
              <th class="num-col">{{ t('regularScores.preview.colIndex') }}</th>
              <th>{{ t('regularScores.preview.colSid') }}</th>
              <th>{{ t('regularScores.preview.colName') }}</th>
              <th v-for="label in columns" :key="label" class="cell-col">{{ label }}</th>
              <th class="cell-col total-col">{{ t('regularScores.preview.colTotal') }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="item in classes" :key="item.id">
              <tr class="class-head">
                <td :colspan="columns.length + 4">
                  {{ item.name }}
                  <span class="hint mono">{{ item.stats.done }}/{{ item.stats.total }}</span>
                </td>
              </tr>
              <tr
                v-for="(student, index) in item.students"
                :key="`${item.id}-${student.sid}-${index}`"
              >
                <td class="num-col mono">{{ index + 1 }}</td>
                <td class="mono">{{ student.sid }}</td>
                <td>{{ student.name }}</td>
                <td v-for="label in columns" :key="label" class="cell-col">
                  <button
                    class="cell-btn"
                    :class="{ on: student.cells?.[label] }"
                    :disabled="busy"
                    :title="label"
                    @click="toggleCell(item, student, label)"
                  >
                    {{ student.cells?.[label] ? '✓' : '' }}
                  </button>
                </td>
                <td class="cell-col total-col" />
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.preview {
  height: 100%;
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

.left .panel-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: auto;
}

.classes {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 160px;
  overflow: auto;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
}

.class-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.class-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.switch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.result {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--brand-soft);
}

.result-name {
  font-size: 12px;
  color: var(--brand);
  word-break: break-all;
}

.stats {
  display: flex;
  flex-direction: column;
  gap: 4px;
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

.stat-row {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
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
  padding: 5px 8px;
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

.class-head td {
  background: var(--surface-2);
  color: var(--brand);
  font-weight: 600;
}

.num-col {
  width: 48px;
  text-align: right;
}

.cell-col {
  width: 74px;
  text-align: center;
  font-size: 11px;
}

.total-col {
  background: var(--surface-2);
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
</style>
