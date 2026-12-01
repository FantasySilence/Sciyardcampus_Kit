<!--
  ProgressBar.vue —— 任务进度条

  total 为空表示总量未知（比如“一直抓到列表到底”），显示不确定进度动画；
  有 total 时按 current/total 计算宽度，并显示阶段与计数。
  done：任务已经结束（成功 / 失败 / 取消），此时一律显示确定态，
  不能再让“来回移动的亮条”继续动 —— 否则任务结束了进度条还在跑，看着像没结束。
-->
<script setup lang="ts">
import { computed } from 'vue'

import type { JobProgress } from '../platform/types'

const props = defineProps<{
  progress: JobProgress | null
  elapsed?: number
  done?: boolean
}>()

const percent = computed(() => {
  const value = props.progress
  if (!value || !value.total) return props.done ? 100 : 0
  return Math.max(0, Math.min(100, Math.round((value.current / value.total) * 100)))
})

// 结束态固定为确定进度：总量未知时收成满格，动画随之停下
const indeterminate = computed(() => !props.done && !props.progress?.total)

const text = computed(() => {
  const value = props.progress
  if (!value) return ''
  if (!value.total) {
    return props.done ? `共 ${value.current} 屏` : `${value.current} 屏…`
  }
  return `${value.current} / ${value.total}`
})
</script>

<template>
  <div class="progress" :class="{ done }">
    <div class="progress-head">
      <span class="label">{{ progress?.label || '' }}</span>
      <span class="muted mono">{{ text }}</span>
    </div>
    <div class="track" :class="{ indeterminate }">
      <div class="bar" :style="indeterminate ? {} : { width: `${percent}%` }" />
    </div>
  </div>
</template>

<style scoped>
.progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.progress-head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
}

.label {
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.track {
  height: 6px;
  border-radius: 999px;
  background: var(--surface-3);
  overflow: hidden;
}

.bar {
  height: 100%;
  width: 0;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--brand-dim), var(--brand));
  transition: width 0.3s ease;
}

/* 总量未知：一条来回移动的亮条 */
.track.indeterminate .bar {
  width: 32%;
  animation: slide 1.2s ease-in-out infinite;
}

/* 任务结束后不要再闪 */
.progress.done .track.indeterminate .bar {
  animation: none;
}

@keyframes slide {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(320%);
  }
}
</style>
