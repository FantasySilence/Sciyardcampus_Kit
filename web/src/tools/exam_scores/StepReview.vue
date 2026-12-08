<!--
  StepReview.vue —— 第②步：逐页复核

  版式：左侧栏放识别结果（学号/姓名、五个分数、20 个答案），右侧栏放扫描件原图；
  原图上按归一化坐标画出定位条、得分表、答题卡与每一格的框。
  点一个分数输入框，右侧原图会高亮对应格子 —— 老师不用在图上找。
  改完点「保存」或「确认并下一张」；确认的卷才参与统计与导出。
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { callTool } from '../../platform/bridge'
import { t } from '../../platform/i18n'
import { mediaUrl } from '../../platform/media'
import { notify, notifyError } from '../../platform/toast'
import type { ScanPage, ScanScoreKey, ScanState } from '../../platform/types'

const props = defineProps<{ state: ScanState }>()
const emit = defineEmits<{
  (e: 'updated', state: ScanState): void
  (e: 'back'): void
  (e: 'next'): void
}>()

const KEYS: ScanScoreKey[] = ['choice', 'drawing', 'analysis', 'calc', 'total']
const LIMITS: Record<ScanScoreKey, [number, number]> = {
  choice: [0, 40],
  drawing: [0, 18],
  analysis: [0, 10],
  calc: [0, 32],
  total: [0, 100],
}

const currentId = ref(props.state.batch.pages[0]?.id ?? '')
const busy = ref(false)
const showBoxes = ref(true)
const zoom = ref(0) // 0 = 适应宽度
const activeKey = ref<string>('')

// 本地草稿：和磁盘上的记录分开，点保存才提交
const draftScores = ref<Record<string, string>>({})
const draftAnswers = ref<string[]>([])
const draftSid = ref('')
const draftName = ref('')
const draftNote = ref('')

const pages = computed(() => props.state.batch.pages)
const index = computed(() => pages.value.findIndex((page) => page.id === currentId.value))
const page = computed<ScanPage | null>(() => pages.value[index.value] ?? null)
const imageSrc = computed(() => (page.value ? mediaUrl(page.value.image) : ''))

const hasAnswers = computed(() => !!page.value?.answers?.items?.length)

// 选择题标准答案（批次级）：有答案就实时判对错，并用答案分替代手写分
const answerKey = computed(() => props.state.batch.key?.answers ?? '')
const keyPoints = computed(() => props.state.batch.key?.points ?? 0)
const hasKey = computed(() => answerKey.value.length > 0)

/** 答案分：按当前草稿的答案逐题比对，实时更新。 */
const localGrade = computed(() => {
  if (!hasKey.value) return null
  const correct: number[] = []
  const wrong: number[] = []
  const blank: number[] = []
  const unsure: number[] = []
  let score = 0
  for (let index = 0; index < answerKey.value.length; index += 1) {
    const letter = (draftAnswers.value[index] ?? '').toUpperCase()
    const no = index + 1
    if (!letter) blank.push(no)
    else if (!'ABCD'.includes(letter)) unsure.push(no)
    else if (letter === answerKey.value[index]) {
      correct.push(no)
      score += keyPoints.value
    } else wrong.push(no)
  }
  return { correct, wrong, blank, unsure, score, max: answerKey.value.length * keyPoints.value }
})

/** 求和校验按草稿实时重算：有标准答案时单选用答案分，否则用手写分。 */
const localSum = computed(() => {
  const values = ['drawing', 'analysis', 'calc'].map((key) => Number(draftScores.value[key] || 0))
  const choice = localGrade.value ? localGrade.value.score : Number(draftScores.value.choice || 0)
  return [choice, ...values].reduce((sum, value) => sum + (Number.isFinite(value) ? value : 0), 0)
})
const localTotal = computed(() => {
  const text = draftScores.value.total
  return text === undefined || text === '' ? NaN : Number(text)
})
const sumOk = computed(() => Number.isFinite(localTotal.value) && localTotal.value === localSum.value)

/** 手写单选分与答案分不一致（只有两者都有意义时才算）。 */
const choiceConflict = computed(() => {
  if (!localGrade.value) return false
  const handwritten = Number(draftScores.value.choice || 0)
  return draftScores.value.choice !== '' && handwritten !== localGrade.value.score
})

/** 错误选择题：答错 + 格子空着（都算丢分）；认不准（E~Z）单独列出，不算错。 */
const wrongChoiceNumbers = computed(() => {
  const graded = localGrade.value
  if (!graded) return []
  return [...graded.wrong, ...graded.blank].sort((a, b) => a - b)
})

/** 显示用的错误题号，例如 “2，3，4，6，8，9”；没有错误时是空串。 */
const wrongChoiceText = computed(() => wrongChoiceNumbers.value.join('，'))

/** 认不准的题号（识别成 E~Z），需要老师按原图确认。 */
const unsureChoiceText = computed(() => {
  const graded = localGrade.value
  return graded && graded.unsure.length ? graded.unsure.join('，') : ''
})

/** 待确认提示：只列当前页还没被老师改过的识别问题。 */
const issueList = computed(() => page.value?.issues ?? [])

function answerMark(position: number): 'right' | 'wrong' | 'unsure' | '' {
  const graded = localGrade.value
  if (!graded) return ''
  const no = position + 1
  if (graded.correct.includes(no)) return 'right'
  if (graded.blank.includes(no)) return 'wrong'
  if (graded.wrong.includes(no)) return 'wrong'
  if (graded.unsure.includes(no)) return 'unsure'
  return ''
}

function keyLetter(position: number): string {
  return answerKey.value[position] ?? ''
}

function resetDraft() {
  const target = page.value
  if (!target) {
    draftScores.value = {}
    draftAnswers.value = []
    draftSid.value = ''
    draftName.value = ''
    draftNote.value = ''
    return
  }
  const scores: Record<string, string> = {}
  for (const key of KEYS) {
    const item = target.scores?.[key]
    scores[key] = item && !item.blank ? String(item.value) : ''
  }
  draftScores.value = scores
  draftAnswers.value = Array.from({ length: 20 }, (_, position) => {
    const letter = target.answers?.items?.[position]?.letter ?? ''
    return letter
  })
  draftSid.value = target.sid
  draftName.value = target.name
  draftNote.value = target.note
  activeKey.value = ''
}

watch(() => page.value?.id, resetDraft, { immediate: true })
watch(() => page.value?.updatedAt, resetDraft)

function cellBox(key: ScanScoreKey) {
  const indexOfKey = KEYS.indexOf(key)
  return page.value?.locate?.scoreCells?.[indexOfKey] ?? null
}

function answerBox(position: number) {
  return page.value?.locate?.answerCells?.[position] ?? null
}

function toStyle(rect: { x: number; y: number; w: number; h: number } | null | undefined) {
  if (!rect) return {}
  return {
    left: `${rect.x * 100}%`,
    top: `${rect.y * 100}%`,
    width: `${rect.w * 100}%`,
    height: `${rect.h * 100}%`,
  }
}

function levelOf(key: ScanScoreKey): string {
  const item = page.value?.scores?.[key]
  if (!item) return ''
  if (item.issues?.length) return 'bad'
  if (item.conf && item.conf < 0.9) return 'warn'
  return ''
}

function answerLevel(position: number): string {
  const item = page.value?.answers?.items?.[position]
  if (!item) return ''
  return item.issues?.length ? 'bad' : ''
}

function selectPage(id: string) {
  currentId.value = id
}

function move(step: number) {
  const next = index.value + step
  if (next >= 0 && next < pages.value.length) currentId.value = pages.value[next].id
}

function normalizeAnswer(value: string): string {
  return value.replace(/[^A-Za-z]/g, '').slice(-1).toUpperCase()
}

function onAnswerInput(position: number) {
  draftAnswers.value[position] = normalizeAnswer(draftAnswers.value[position] ?? '')
}

function setBlankAll() {
  draftAnswers.value = Array.from({ length: 20 }, () => '')
}

function validateScores(): boolean {
  for (const key of KEYS) {
    const text = String(draftScores.value[key] ?? '').trim()
    if (!text) continue
    if (!/^\d+$/.test(text)) {
      notify('error', t(`examScores.field.${key}`), text)
      return false
    }
    const [low, high] = LIMITS[key]
    const value = Number(text)
    if (value < low || value > high) {
      notify('error', t(`examScores.field.${key}`), `${low} ~ ${high}`)
      return false
    }
  }
  return true
}

async function submit(status?: 'confirmed') {
  const target = page.value
  if (!target || busy.value) return
  if (!validateScores()) return
  if (status === 'confirmed' && !draftSid.value.trim()) {
    notify('error', t('examScores.review.needsSid'))
    return
  }
  busy.value = true
  try {
    const scores: Record<string, string> = {}
    for (const key of KEYS) scores[key] = String(draftScores.value[key] ?? '').trim()
    // 空白答案位必须写 '-'，不能直接 join('')：否则中间空一格会让后面的答案整体前移
    const answers = draftAnswers.value.map((letter) => letter || '-').join('')
    // 确认后要不要跳转，按点击前的列表位置判断（emit 之后父组件会刷新 state）
    const isLast = index.value >= pages.value.length - 1
    const data = await callTool<ScanState>('exam_scores', 'page_update', {
      id: target.id,
      sid: draftSid.value.trim(),
      name: draftName.value.trim(),
      note: draftNote.value,
      scores,
      answers,
      // 手工改过的卷至少是“已识别”；点确认才升成“已确认”
      status: status ?? 'recognized',
    })
    emit('updated', data)
    if (status === 'confirmed') {
      notify('success', isLast ? t('examScores.review.confirmedLast') : t('examScores.review.confirmed'))
      if (isLast) {
        // 最后一张确认完直接去统计导出
        emit('next')
      } else {
        move(1)
      }
    } else {
      notify('success', t('examScores.review.saved'))
    }
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

async function recognizeAgain() {
  const target = page.value
  if (!target || busy.value) return
  busy.value = true
  try {
    const data = await callTool<ScanState>('exam_scores', 'recognize_page', { id: target.id })
    emit('updated', data)
    notify('success', t('examScores.upload.done'))
  } catch (error) {
    notifyError(error)
  } finally {
    busy.value = false
  }
}

function statusLabel(item: ScanPage): string {
  return t(`examScores.status.${item.status}`)
}

function issueText(code: string): string {
  const key = `examScores.issue.${code}`
  const text = t(key)
  return text === key ? code : text
}
</script>

<template>
  <div class="review">
    <!-- 左：扫描件清单 -->
    <section class="panel raillist">
      <div class="panel-head">
        <span>{{ t('examScores.review.listTitle') }}</span>
        <span class="muted">{{ pages.length }}</span>
      </div>
      <div class="panel-body rail-body">
        <div v-if="!pages.length" class="empty">{{ t('examScores.review.empty') }}</div>
        <button
          v-for="item in pages"
          :key="item.id"
          class="rail-item"
          :class="{ active: item.id === currentId, [item.status]: true }"
          @click="selectPage(item.id)"
        >
          <span class="rail-seq mono">{{ item.seq }}</span>
          <span class="rail-text">
            <span class="rail-sid mono">{{ item.sid || item.file }}</span>
            <span class="rail-sub">{{ statusLabel(item) }}</span>
          </span>
          <span v-if="item.issues.length" class="rail-dot" />
        </button>
      </div>
    </section>

    <!-- 中：识别结果（可编辑） -->
    <section class="panel editor">
      <div class="panel-head">
        <span>{{ t('examScores.review.title') }}</span>
        <span class="muted" v-if="page">
          {{ t('examScores.review.page', { seq: page.seq }) }} · {{ page.file }}
        </span>
      </div>

      <div class="panel-body" v-if="page">
        <div class="field-row">
          <div class="field">
            <label class="field-label">{{ t('examScores.review.sid') }}</label>
            <input v-model="draftSid" class="input mono" />
          </div>
          <div class="field">
            <label class="field-label">{{ t('examScores.review.name') }}</label>
            <input v-model="draftName" class="input" />
          </div>
        </div>

        <div class="section-title">
          <span>{{ t('examScores.review.scoreTitle') }}</span>
          <span class="row">
            <span v-if="localGrade" class="badge brand">
              {{ t('examScores.review.choiceScore', { score: localGrade.score, max: localGrade.max }) }}
            </span>
            <span class="badge" :class="sumOk ? 'ok' : 'danger'">
              {{ sumOk ? t('examScores.review.sumOk') : t('examScores.review.sumBad', { sum: localSum }) }}
            </span>
          </span>
        </div>

        <div class="cells">
          <div
            v-for="key in KEYS"
            :key="key"
            class="cell"
            :class="[levelOf(key), { active: activeKey === key }]"
          >
            <label class="cell-label">{{ t(`examScores.field.${key}`) }}</label>
            <input
              v-if="key === 'choice' && localGrade"
              class="input score mono"
              readonly
              :value="localGrade.score"
              :title="t('examScores.review.choiceConflict', { handwritten: draftScores.choice || 0, score: localGrade.score })"
            />
            <input
              v-else
              v-model="draftScores[key]"
              class="input score mono"
              inputmode="numeric"
              :maxlength="3"
              @focus="activeKey = key"
              @blur="activeKey = ''"
            />
            <span class="cell-conf mono" v-if="key === 'choice' && localGrade">
              {{ localGrade.score }} / {{ localGrade.max }}
            </span>
            <span class="cell-conf mono" v-else>
              {{ page.scores[key] ? Math.round((page.scores[key]!.conf || 0) * 100) + '%' : '' }}
            </span>
          </div>
        </div>

        <p class="hint warn" v-if="choiceConflict && localGrade">
          {{ t('examScores.review.choiceConflict', { handwritten: draftScores.choice || 0, score: localGrade.score }) }}
        </p>
        <p class="hint" v-else-if="hasAnswers && !hasKey">
          {{ t('examScores.review.noKey') }}
          <button class="btn ghost sm" @click="emit('back')">{{ t('examScores.review.goKey') }}</button>
        </p>

        <div class="section-title" v-if="hasAnswers">
          <span>{{ t('examScores.review.answerTitle') }}</span>
          <button class="btn ghost sm" @click="setBlankAll">{{ t('examScores.review.blank') }}</button>
        </div>

        <div class="answers" v-if="hasAnswers">
          <div
            v-for="position in 20"
            :key="position"
            class="answer"
            :class="[answerLevel(position - 1), answerMark(position - 1), { active: activeKey === `a${position}` }]"
            :title="hasKey ? t('examScores.review.keyAnswer', { letter: keyLetter(position - 1) || '—' }) : ''"
          >
            <span class="answer-no mono">{{ position }}</span>
            <input
              v-model="draftAnswers[position - 1]"
              class="input answer-input"
              maxlength="1"
              @input="onAnswerInput(position - 1)"
              @focus="activeKey = `a${position}`"
              @blur="activeKey = ''"
            />
            <span class="answer-mark" v-if="hasKey">{{ keyLetter(position - 1) }}</span>
          </div>
        </div>

        <!-- 错误选择题：一眼看到这份卷丢分的题号（格式：错误选择题：2，3，4） -->
        <div class="wrong-box" v-if="localGrade && hasAnswers">
          <div class="wrong-line">
            <span class="wrong-text mono" :class="{ empty: !wrongChoiceNumbers.length }">
              <span class="wrong-label">{{ t('examScores.review.wrongPrefix') }}</span>{{ wrongChoiceNumbers.length ? wrongChoiceText : t('examScores.review.wrongNone') }}
            </span>
            <span class="wrong-count" v-if="wrongChoiceNumbers.length">
              {{ t('examScores.review.wrongCount', { n: wrongChoiceNumbers.length }) }}
            </span>
          </div>
          <div class="hint" v-if="unsureChoiceText">
            {{ t('examScores.review.unsureTitle') }}{{ unsureChoiceText }}
          </div>
        </div>

        <div class="field">
          <label class="field-label">{{ t('examScores.review.note') }}</label>
          <input v-model="draftNote" class="input" />
        </div>

        <div class="issues">
          <div class="section-title">
            <span>{{ t('examScores.review.issueTitle') }}</span>
          </div>
          <div v-if="!issueList.length" class="hint">{{ t('examScores.review.noIssue') }}</div>
          <div v-else class="row-wrap">
            <span v-for="code in issueList" :key="code" class="badge danger">{{ issueText(code) }}</span>
          </div>
          <div class="hint meta" v-if="page.angle || page.elapsedMs">
            <span v-if="page.angle">{{ t('examScores.review.angle', { angle: page.angle }) }}</span>
            <span v-if="page.elapsedMs">{{ t('examScores.review.elapsed', { ms: page.elapsedMs }) }}</span>
          </div>
        </div>

        <div class="footer">
          <button class="btn ghost" @click="move(-1)" :disabled="index <= 0">
            {{ t('examScores.review.prev') }}
          </button>
          <button class="btn ghost" @click="move(1)" :disabled="index >= pages.length - 1">
            {{ t('examScores.review.next') }}
          </button>
          <span class="spacer" />
          <button class="btn" :disabled="busy" @click="recognizeAgain">
            {{ t('examScores.review.recognize') }}
          </button>
          <button class="btn" :disabled="busy" @click="submit()">
            {{ t('examScores.review.save') }}
          </button>
          <button class="btn primary" :disabled="busy" @click="submit('confirmed')">
            {{ t('examScores.review.confirm') }}
          </button>
        </div>
      </div>
      <div class="panel-body" v-else>
        <div class="empty">{{ t('examScores.review.empty') }}</div>
      </div>
    </section>

    <!-- 右：扫描件原图 + 定位框 -->
    <section class="panel viewer">
      <div class="panel-head">
        <span>{{ t('examScores.review.page', { seq: page?.seq ?? 0 }) }}</span>
        <div class="row">
          <label class="toggle">
            <input v-model="showBoxes" type="checkbox" />
            {{ t('examScores.review.showBoxes') }}
          </label>
          <select v-model.number="zoom" class="input small">
            <option :value="0">{{ t('examScores.review.fit') }}</option>
            <option :value="100">{{ t('examScores.review.actual') }}</option>
            <option :value="150">150%</option>
            <option :value="200">200%</option>
          </select>
        </div>
      </div>
      <div class="panel-body viewer-body">
        <div v-if="!page" class="empty">{{ t('examScores.review.empty') }}</div>
        <div v-else class="stage" :style="zoom ? { width: `${zoom}%` } : undefined">
          <img :src="imageSrc" class="page-img" alt="" />
          <template v-if="showBoxes">
            <div class="box bar" v-for="(bar, i) in page.locate.bars || []" :key="`bar-${i}`" :style="toStyle(bar)" />
            <div class="box region" :style="toStyle(page.locate.score)" v-if="page.locate.score" />
            <div class="box region answer" :style="toStyle(page.locate.answers)" v-if="page.locate.answers" />
            <div
              class="box cell"
              v-for="key in KEYS"
              :key="`cell-${key}`"
              :class="{ active: activeKey === key }"
              :style="toStyle(cellBox(key))"
            />
            <div
              class="box cell answer"
              v-for="position in 20"
              :key="`ans-${position}`"
              :class="{ active: activeKey === `a${position}` }"
              :style="toStyle(answerBox(position - 1))"
            />
          </template>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.review {
  height: 100%;
  display: grid;
  grid-template-columns: 190px minmax(360px, 460px) minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
}

/* 左轨 */
.rail-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
}

.rail-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  text-align: left;
  cursor: pointer;
}

.rail-item:hover {
  background: var(--surface-2);
}

.rail-item.active {
  border-color: var(--brand-dim);
  background: var(--brand-soft);
}

.rail-seq {
  width: 24px;
  color: var(--muted);
  font-size: 11px;
  text-align: right;
}

.rail-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.rail-sid {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}

.rail-sub {
  color: var(--muted);
  font-size: 11px;
}

.rail-item.confirmed .rail-sub {
  color: var(--ok);
}

.rail-item.failed .rail-sub {
  color: var(--danger);
}

.rail-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--danger);
}

/* 中栏 */
.editor .panel-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 4px;
  color: var(--muted);
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.badge.ok {
  background: rgba(89, 212, 153, 0.14);
  color: var(--ok);
}

.cells {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
}

.cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
  transition: border-color 0.15s ease, background 0.15s ease;
}

.cell.active {
  border-color: var(--brand);
  background: var(--brand-soft);
}

.cell.bad {
  border-color: rgba(255, 95, 109, 0.5);
}

.cell.warn {
  border-color: rgba(242, 193, 78, 0.5);
}

.cell-label {
  color: var(--muted);
  font-size: 11px;
  text-align: center;
}

.input.score {
  height: 38px;
  padding: 0 4px;
  text-align: center;
  font-size: 18px;
}

.cell-conf {
  color: var(--muted);
  font-size: 10px;
  text-align: center;
}

.answers {
  display: grid;
  grid-template-columns: repeat(10, minmax(0, 1fr));
  gap: 4px;
}

.answer {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border: 1px solid transparent;
  border-radius: 6px;
}

.answer.active {
  border-color: var(--brand);
  background: var(--brand-soft);
}

.answer.bad .answer-input {
  border-color: rgba(255, 95, 109, 0.6);
}

.answer.right .answer-input {
  border-color: rgba(89, 212, 153, 0.7);
  background: rgba(89, 212, 153, 0.1);
}

.answer.wrong .answer-input {
  border-color: rgba(255, 95, 109, 0.7);
  background: rgba(255, 95, 109, 0.1);
}

.answer.unsure .answer-input {
  border-color: rgba(242, 193, 78, 0.8);
  background: rgba(242, 193, 78, 0.1);
}

.answer-mark {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 1;
}

.answer.right .answer-mark {
  color: var(--ok);
}

.answer.wrong .answer-mark {
  color: var(--danger);
}

.answer-no {
  color: var(--muted);
  font-size: 10px;
}

.input.answer-input {
  height: 28px;
  padding: 0;
  text-align: center;
  text-transform: uppercase;
}

/* 错误选择题框：答错与空格一眼可见 */
.wrong-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-left: 3px solid var(--danger);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.wrong-box:has(.wrong-text.empty) {
  border-left-color: var(--ok);
}

.wrong-line {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
}

.wrong-label {
  color: var(--muted);
  font-size: 12px;
  margin-right: 2px;
}

.wrong-count {
  margin-left: auto;
  padding: 1px 8px;
  border-radius: 999px;
  background: rgba(255, 95, 109, 0.12);
  color: var(--danger);
  font-size: 11px;
}

.wrong-text {
  color: var(--danger);
  font-size: 15px;
  letter-spacing: 0.02em;
  word-break: break-all;
  line-height: 1.5;
}

.wrong-text.empty {
  color: var(--ok);
  font-size: 13px;
}

.issues {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.meta {
  display: flex;
  gap: 12px;
}

.footer {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

/* 右栏：原图 */
.viewer-body {
  display: flex;
  justify-content: center;
  padding: 12px;
  background: var(--bg);
}

.stage {
  position: relative;
  align-self: flex-start;
  max-width: 100%;
}

.page-img {
  display: block;
  width: 100%;
  height: auto;
}

.box {
  position: absolute;
  box-sizing: border-box;
  pointer-events: none;
}

.box.bar {
  background: rgba(62, 224, 196, 0.35);
  border: 1px solid var(--brand);
}

.box.region {
  border: 2px solid var(--accent);
}

.box.region.answer {
  border-color: var(--warn);
}

.box.cell {
  border: 1px dashed rgba(62, 224, 196, 0.7);
}

.box.cell.answer {
  border-color: rgba(242, 193, 78, 0.8);
}

.box.cell.active {
  border: 2px solid var(--brand);
  background: rgba(62, 224, 196, 0.18);
}

.toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  text-transform: none;
  letter-spacing: 0;
}

.input.small {
  width: 110px;
  height: 26px;
  font-size: 12px;
}
</style>
