<!--
  View.vue（测试成绩登记）

  三步向导：
  ① 上传扫描件（StepUpload）→ ② 逐页复核（StepReview）→ ③ 统计导出（StepExport）

  父组件只持有「全部状态」（ScanState：批次 + 合计 + 设置）与当前步骤：
  - 上传、识别、复核、确认后都会回传新状态，父组件统一刷新；
  - 识别/导出是后台任务，完成后重新取一次状态即可。
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { callTool } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { notifyError } from '../../platform/toast'
import type { ScanState, ToolDef } from '../../platform/types'
import StepExport from './StepExport.vue'
import StepReview from './StepReview.vue'
import StepUpload from './StepUpload.vue'

defineProps<{ tool: ToolDef }>()

const step = ref<1 | 2 | 3>(1)
const state = ref<ScanState | null>(null)
const loading = ref(true)

const hasPages = computed(() => (state.value?.batch?.pages?.length ?? 0) > 0)
const hasRecognized = computed(() => {
  const pages = state.value?.batch?.pages ?? []
  return pages.some((page) => page.status !== 'pending')
})

async function refresh() {
  try {
    state.value = await callTool<ScanState>('exam_scores', 'state')
  } catch (error) {
    notifyError(error)
  }
}

function onUpdated(next: ScanState) {
  state.value = next
}

function goto(next: 1 | 2 | 3) {
  step.value = next
}

onMounted(async () => {
  await refresh()
  loading.value = false
})
</script>

<template>
  <div class="tool">
    <header class="tool-head">
      <div class="steps">
        <button class="step" :class="{ active: step === 1 }" @click="goto(1)">
          <span class="num">1</span>
          {{ t('examScores.step.upload') }}
        </button>
        <span class="arrow">→</span>
        <button
          class="step"
          :class="{ active: step === 2 }"
          :disabled="!hasPages"
          @click="goto(2)"
        >
          <span class="num">2</span>
          {{ t('examScores.step.review') }}
        </button>
        <span class="arrow">→</span>
        <button
          class="step"
          :class="{ active: step === 3 }"
          :disabled="!hasRecognized"
          @click="goto(3)"
        >
          <span class="num">3</span>
          {{ t('examScores.step.export') }}
        </button>
      </div>

      <div class="row-wrap summary">
        <span class="badge brand">{{ state?.batch.title || t('examScores.title') }}</span>
        <span class="badge">{{ t('examScores.export.pages') }} {{ state?.totals.pages ?? 0 }}</span>
        <span class="badge">
          {{ t('examScores.export.confirmed') }} {{ state?.totals.confirmed ?? 0 }}
        </span>
        <span class="badge warn" v-if="state?.totals.pending">
          {{ t('examScores.export.pending') }} {{ state.totals.pending }}
        </span>
        <span class="badge danger" v-if="state?.totals.failed">
          {{ t('examScores.export.failed') }} {{ state.totals.failed }}
        </span>
      </div>
    </header>

    <div v-if="loading" class="panel loading">
      <div class="empty">{{ t('app.loading') }}</div>
    </div>

    <div v-else class="body">
      <StepUpload
        v-if="step === 1 && state"
        :state="state"
        @updated="onUpdated"
        @next="goto(2)"
      />
      <StepReview
        v-else-if="step === 2 && state"
        :state="state"
        @updated="onUpdated"
        @back="goto(1)"
        @next="goto(3)"
      />
      <StepExport
        v-else-if="step === 3 && state"
        :state="state"
        @updated="onUpdated"
        @back="goto(2)"
      />
      <div v-else class="panel">
        <div class="empty">{{ t('app.loading') }}</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tool {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}

.tool-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.steps {
  display: flex;
  align-items: center;
  gap: 6px;
}

.step {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface);
  color: var(--muted);
  cursor: pointer;
}

.step:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.step.active {
  border-color: var(--brand-dim);
  background: var(--brand-soft);
  color: var(--brand);
}

.num {
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--surface-3);
  font-size: 11px;
}

.step.active .num {
  background: var(--brand);
  color: #04241f;
}

.arrow {
  color: var(--muted);
}

.summary {
  gap: 6px;
}

.body {
  flex: 1;
  min-height: 0;
}

.loading {
  flex: 1;
}
</style>
