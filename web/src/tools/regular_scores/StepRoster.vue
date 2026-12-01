<!--
  StepRoster.vue —— 第①步：班级名单

  负责：
  - 上传名单（原生文件选择框，可多选；也支持从 <input type=file> 走 base64）；
  - 显示已导入的班级、人数、已完成、完成率，可单个删除或整体清空；
  - 「统一班级名」只影响本次上传，留空则用文件名或表格里的班级列。
-->
<script setup lang="ts">
import { computed, ref } from 'vue'

import { callTool } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { notify, notifyError } from '../../platform/toast'
import type { ScoreClass, ScoresState } from '../../platform/types'

const props = defineProps<{ state: ScoresState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScoresState): void
  (e: 'next'): void
}>()

const busy = ref(false)
const className = ref('')
const replace = ref(false)
const confirmClear = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const classes = computed<ScoreClass[]>(() => props.state.classes)
const summary = computed(() =>
  t('regularScores.roster.summary', {
    n: classes.value.length,
    total: props.state.totals.total,
  }),
)

function apply(data: ScoresState, imported?: { name: string; students: number }[]) {
  emit('updated', data)
  if (imported?.length) {
    notify(
      'success',
      t('regularScores.roster.imported', { n: imported.length }),
      imported.map((item) => `${item.name} · ${item.students}`).join('，'),
    )
  }
  for (const message of data.errors ?? []) notify('error', message)
}

async function pickRoster() {
  busy.value = true
  try {
    const data = await callTool<ScoresState & { cancelled?: boolean }>(
      'regular_scores',
      'pick_roster',
      { className: className.value.trim(), replace: replace.value },
    )
    if (data.cancelled) return
    apply(data, data.imported)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

/** 原生对话框不可用时的兜底：读成本地 base64 再交给后端解析。 */
async function onFilesPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length) return

  busy.value = true
  try {
    const payload = await Promise.all(
      files.map(async (file) => ({
        name: file.name,
        dataBase64: await toBase64(file),
      })),
    )
    const data = await callTool<ScoresState>('regular_scores', 'import_roster', {
      files: payload,
      className: className.value.trim(),
      replace: replace.value,
    })
    apply(data, data.imported)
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

async function removeClass(item: ScoreClass) {
  busy.value = true
  try {
    const data = await callTool<ScoresState>('regular_scores', 'remove_class', {
      classId: item.id,
    })
    emit('updated', data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

async function clearClasses() {
  if (!confirmClear.value) {
    confirmClear.value = true
    return
  }
  confirmClear.value = false
  busy.value = true
  try {
    const data = await callTool<ScoresState>('regular_scores', 'clear_classes')
    emit('updated', data)
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="roster">
    <section class="panel form">
      <div class="panel-head">
        <span>{{ t('regularScores.roster.title') }}</span>
        <span class="muted">{{ summary }}</span>
      </div>
      <div class="panel-body">
        <div class="field">
          <label class="field-label">{{ t('regularScores.roster.className') }}</label>
          <input
            v-model="className"
            class="input"
            :placeholder="t('regularScores.roster.classNamePh')"
          />
        </div>

        <label class="switch">
          <input v-model="replace" type="checkbox" />
          <span>{{ t('regularScores.roster.replace') }}</span>
        </label>

        <div class="actions">
          <button class="btn primary" :disabled="busy" @click="pickRoster">
            {{ t('regularScores.roster.import') }}
          </button>
          <button class="btn" :disabled="busy" @click="fileInput?.click()">
            {{ t('regularScores.roster.pickFiles') }}
          </button>
          <input
            ref="fileInput"
            class="sr-only"
            type="file"
            multiple
            accept=".xlsx,.xlsm,.csv,.txt"
            @change="onFilesPicked"
          />
        </div>

        <p class="hint">{{ t('regularScores.roster.hint') }}</p>

        <div class="footer">
          <button v-if="classes.length" class="btn danger sm" :disabled="busy" @click="clearClasses">
            {{ confirmClear ? t('regularScores.roster.clearConfirm') : t('regularScores.roster.clear') }}
          </button>
          <span class="spacer" />
          <button class="btn" :disabled="!classes.length" @click="emit('next')">
            {{ t('regularScores.roster.next') }}
          </button>
        </div>
      </div>
    </section>

    <section class="panel list">
      <div class="panel-head">
        <span>{{ t('regularScores.roster.colName') }}</span>
        <span class="muted">{{ summary }}</span>
      </div>
      <div class="panel-body">
        <div v-if="!classes.length" class="empty">{{ t('regularScores.roster.empty') }}</div>

        <table v-else class="table">
          <thead>
            <tr>
              <th>{{ t('regularScores.roster.colName') }}</th>
              <th class="num-col">{{ t('regularScores.roster.colStudents') }}</th>
              <th class="num-col">{{ t('regularScores.roster.colDone') }}</th>
              <th class="num-col">{{ t('regularScores.roster.colRate') }}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in classes" :key="item.id">
              <td>
                <div class="class-name">{{ item.name }}</div>
                <div class="hint" v-if="item.source">
                  {{ t('regularScores.roster.source', { name: item.source }) }}
                </div>
              </td>
              <td class="num-col mono">{{ item.stats.total }}</td>
              <td class="num-col mono">{{ item.stats.done }}</td>
              <td class="num-col mono">{{ Math.round(item.stats.rate * 100) }}%</td>
              <td class="num-col">
                <button class="btn ghost sm" :disabled="busy" @click="removeClass(item)">
                  {{ t('regularScores.roster.remove') }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.roster {
  height: 100%;
  display: grid;
  grid-template-columns: 360px minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

.form .panel-body,
.list .panel-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.switch {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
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
  padding: 8px 10px;
  border-bottom: 1px solid var(--line);
  text-align: left;
  vertical-align: top;
}

.table th {
  color: var(--muted);
  font-weight: 500;
  font-size: 11px;
  letter-spacing: 0.04em;
}

.num-col {
  text-align: right;
  white-space: nowrap;
}

.class-name {
  font-weight: 600;
}
</style>
