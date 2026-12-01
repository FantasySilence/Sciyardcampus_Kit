<!--
  View.vue（平时成绩登记）

  三步向导：
  ① 班级名单（StepRoster）→ ② 抓取成绩（StepFetch）→ ③ 预览导出（StepPreview）

  父组件只持有「全部状态」（ScoresState：班级 + 临时表格 + 合计）与当前步骤：
  - 上传名单、同步、勾选后，子组件把新状态回传，父组件统一刷新；
  - 抓取是后台任务，完成后重新取一次状态即可。
  只登记完成与否，不统计分数。
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { callTool } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { notifyError } from '../../platform/toast'
import type { ScoresState, ToolDef } from '../../platform/types'
import StepFetch from './StepFetch.vue'
import StepPreview from './StepPreview.vue'
import StepRoster from './StepRoster.vue'

defineProps<{ tool: ToolDef }>()

const step = ref<1 | 2 | 3>(1)
const state = ref<ScoresState | null>(null)
const loading = ref(true)

const hasClasses = computed(() => (state.value?.classes?.length ?? 0) > 0)
const hasBatch = computed(() => (state.value?.batch?.rows?.length ?? 0) > 0)

async function refresh() {
  try {
    state.value = await callTool<ScoresState>('regular_scores', 'classes_get')
  } catch (error) {
    notifyError(error)
  }
}

function onUpdated(next: ScoresState) {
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
          {{ t('regularScores.step.roster') }}
        </button>
        <span class="arrow">→</span>
        <button
          class="step"
          :class="{ active: step === 2 }"
          :disabled="!hasClasses"
          @click="goto(2)"
        >
          <span class="num">2</span>
          {{ t('regularScores.step.fetch') }}
        </button>
        <span class="arrow">→</span>
        <button
          class="step"
          :class="{ active: step === 3 }"
          :disabled="!hasClasses"
          @click="goto(3)"
        >
          <span class="num">3</span>
          {{ t('regularScores.step.preview') }}
        </button>
      </div>

      <div class="row-wrap summary">
        <span class="badge brand">
          {{ t('regularScores.roster.colStudents') }} {{ state?.totals.total ?? 0 }}
        </span>
        <span class="badge">
          {{ t('regularScores.preview.done') }} {{ state?.totals.done ?? 0 }}
        </span>
        <span class="badge warn" v-if="state?.batch.rows.length">
          {{ t('regularScores.fetch.batch') }} {{ state.batch.rows.length }}
        </span>
      </div>
    </header>

    <div v-if="loading" class="panel loading">
      <div class="empty">{{ t('app.loading') }}</div>
    </div>

    <div v-else class="body">
      <StepRoster
        v-if="step === 1 && state"
        :state="state"
        @updated="onUpdated"
        @next="goto(2)"
      />
      <StepFetch
        v-else-if="step === 2 && state"
        :state="state"
        @updated="onUpdated"
        @refresh="refresh"
        @next="goto(3)"
      />
      <StepPreview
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
