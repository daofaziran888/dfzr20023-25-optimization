<template>
  <section class="page harvest-page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">
          预测与实测共用一份取数规则：先看苗批状态，再按出塘规格录入实测重量和尾数。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <div class="harvest-grid">
      <article
        v-for="row in sortedRows"
        :key="String(row.id)"
        class="harvest-card"
        :data-testid="`harvest-${row.id}`"
        :data-status="String(row.status)"
      >
        <header class="harvest-card-head">
          <div>
            <strong>{{ row['收获日期'] || '—' }} · {{ row['养殖区'] || '—' }}</strong>
            <span class="harvest-status" :class="'status-' + row.status">{{ row.status }}</span>
          </div>
          <div class="harvest-actions">
            <button
              v-for="action in confirmActions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >{{ action }}</button>
            <button
              class="link danger"
              type="button"
              :data-testid="`action-${row.id}-撤回记录`"
              @click="runAction('撤回记录', row)"
            >撤回记录</button>
          </div>
        </header>

        <div class="harvest-facts">
          <span><label>出塘规格</label>{{ row['出塘规格'] || '待实测' }}</span>
          <span><label>总重量</label>{{ row['总重量'] || '—' }}</span>
          <span>
            <label>规格来源</label>
            <em :class="`source-${sourceTone(row)}`">{{ row['规格来源'] || sourceLabel(row) }}</em>
          </span>
          <span><label>收购商</label>{{ row['收购商'] || '—' }}</span>
        </div>

        <div class="spec-panel" :class="`tone-${panel(row).tone}`" :data-testid="`spec-${row.id}`">
          <div class="spec-panel-head">
            <span class="spec-badge">{{ panel(row).badge }}</span>
            <button
              class="link"
              type="button"
              :data-testid="`spec-refresh-${row.id}`"
              @click="refreshSpec({ id: Number(row.id), zone: String(row['养殖区'] || '') })"
            >{{ panel(row).loading ? '查询中…' : '查询苗批状态' }}</button>
          </div>
          <p class="spec-message" :data-testid="`spec-message-${row.id}`">{{ panel(row).text }}</p>
          <p v-if="panel(row).prediction" class="spec-prediction" :data-testid="`spec-prediction-${row.id}`">
            预测规格 {{ panel(row).prediction?.estimated_spec || '—' }}
            （存活率 {{ panel(row).prediction?.survival_rate || '—' }}，苗批
            {{ panel(row).prediction?.fry_batch || '—' }}）
          </p>
          <p v-if="panel(row).failed" class="spec-message danger">
            预测未加载，此时表单里的默认数值不是实测结果，请重试后再确认。
          </p>
        </div>

        <div class="measure-form" :class="{ disabled: isConfirmed(row) }">
          <label>
            <span>实测重量（kg）</span>
            <input
              v-model="draftFor(row).weight"
              :data-testid="`measure-weight-${row.id}`"
              :disabled="isConfirmed(row)"
              placeholder="如 20kg"
              @input="persistDraft(row)"
            />
          </label>
          <label>
            <span>实测尾数（尾）</span>
            <input
              v-model="draftFor(row).count"
              :data-testid="`measure-count-${row.id}`"
              :disabled="isConfirmed(row)"
              placeholder="如 50"
              @input="persistDraft(row)"
            />
          </label>
          <div class="measure-result" :data-testid="`measure-result-${row.id}`">
            <span>折算规格</span>
            <strong>{{ measurePreview(row) }}</strong>
          </div>
          <button
            class="btn primary"
            type="button"
            :data-testid="`confirm-measure-${row.id}`"
            :disabled="isConfirmed(row) || !canConfirm(row)"
            @click="confirmMeasurement(row)"
          >确认实测</button>
        </div>

        <p v-if="draftFor(row).restored" class="draft-restored" :data-testid="`draft-restored-${row.id}`">
          断线后已恢复 {{ draftFor(row).restoredAt }} 保存的测量草稿，请核对后再确认。
        </p>

        <div class="receipt" :data-testid="`receipt-${row.id}`">
          <div class="receipt-head">
            <span>人工规格回执</span>
            <span v-if="receiptOf(row)" class="receipt-no">{{ receiptOf(row)?.receipt_no }}</span>
            <span v-else class="receipt-empty">尚未出具</span>
          </div>
          <template v-if="receiptOf(row)">
            <div class="receipt-grid">
              <span><label>来源</label>
                <em :class="`source-${receiptTone(receiptOf(row))}`">{{ receiptSource(receiptOf(row)) }}</em>
              </span>
              <span><label>规格</label>{{ receiptOf(row)?.spec || '—' }}</span>
              <span><label>实测重量</label>{{ receiptOf(row)?.weight_kg ?? '—' }} kg</span>
              <span><label>实测尾数</label>{{ receiptOf(row)?.count ?? '—' }} 尾</span>
            </div>
            <p class="receipt-conclusion" :data-testid="`receipt-conclusion-${row.id}`">
              核对结论：{{ receiptOf(row)?.verification_conclusion || '待核对' }}
            </p>
            <p v-if="receiptOf(row)?.source_check" class="receipt-check">
              {{ receiptOf(row)?.source_check?.message }}
              <template v-if="receiptOf(row)?.source_check?.can_close">（可直接结案）</template>
              <template v-else-if="receiptOf(row)?.source_check?.state === 'pending_batch'">
                （仍待苗批核对）
              </template>
            </p>
            <p v-if="receiptOf(row)?.legacy" class="receipt-legacy">
              历史回执：按原出塘规格归档，来源与人工实测可区分；如需实测请重新录入。
            </p>
          </template>
        </div>

        <p v-if="rowMessage(row.id)" class="error-text" :data-testid="`row-message-${row.id}`">
          {{ rowMessage(row.id) }}
        </p>
      </article>
    </div>

    <p v-if="!sortedRows.length" class="empty-state">暂无收获批次数据，可先登记收获批次</p>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="['收获日期', '养殖区'].includes(field)"
          />
        </label>
        <div class="create-field">
          <span>苗批状态预检</span>
          <div class="spec-panel" :class="`tone-${createPanel.tone}`">
            <div class="spec-panel-head">
              <span class="spec-badge">{{ createPanel.badge }}</span>
              <button class="link" type="button" data-testid="create-spec-refresh" @click="refreshCreateSpec">
                查询苗批状态
              </button>
            </div>
            <p class="spec-message" data-testid="create-spec-message">{{ createPanel.text }}</p>
            <p v-if="createPanel.prediction" class="spec-prediction">
              预测规格 {{ createPanel.prediction?.estimated_spec || '—' }}，可直接沿用或录入实测。
            </p>
          </div>
        </div>
        <label class="create-field">
          <span>实测重量（kg，无苗批时填写）</span>
          <input v-model="createValues['实测重量']" data-testid="create-实测重量" placeholder="如 20kg" />
        </label>
        <label class="create-field">
          <span>实测尾数（尾）</span>
          <input v-model="createValues['实测尾数']" data-testid="create-实测尾数" placeholder="如 50" />
        </label>
        <p v-if="createPreview" class="measure-result">按实测折算：{{ createPreview }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'

import {
  confirmMeasurement as submitMeasurement,
  createEntry,
  downloadEntries,
  listEntries,
  loadSpecificationState,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import {
  cachedSpecState,
  cacheSpecState,
  clearDraft,
  computeSpec,
  describeSpecState,
  loadDraft,
  receiptSource,
  receiptTone,
  saveDraft,
} from '@/data/harvest-flow'
import type { EntryRow, SpecReceipt, SpecificationState } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createStatus = ref('idle')
const createSpec = ref<SpecificationState | null>(null)

type Draft = { weight: string; count: string; restored: boolean; restoredAt: string }
const drafts = reactive<Record<string, Draft>>({})
const rowMessages = reactive<Record<string, string>>({})
const specInfos = reactive<Record<string, SpecificationState>>({})
const specLoading = reactive<Record<string, boolean>>({})
const specFailed = reactive<Record<string, boolean>>({})

const confirmActions = computed(() => meta.actions.filter((action) => action !== '撤回记录'))
const dateField = '收获日期'

const sortedRows = computed(() =>
  [...rows.value].sort((a, b) =>
    String(b[dateField] || '').localeCompare(String(a[dateField] || ''))
  )
)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === '待确认').length },
  { label: meta.metrics[2], value: rows.value.filter((row) => row.status === '已确认').length },
])

const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  }))
)

const createPanel = computed(() => panelFromState(createStatus.value, createSpec.value))
const createPreview = computed(() => {
  const result = computeSpec(createValues.value['实测重量'] || '', createValues.value['实测尾数'] || '')
  return result ? result.spec : ''
})

function panelFromState(status: string, info: SpecificationState | null) {
  const described = describeSpecState(status, info?.message || '')
  const badges: Record<string, string> = {
    loading: '查询中',
    loaded: '苗批已就绪',
    no_valid_batch: '暂无可用苗批',
    query_failed: '接口查询失败',
    zone_not_found: '养殖区未找到',
    idle: '待查询',
  }
  return {
    state: status,
    status,
    tone: described.tone,
    text: described.text,
    badge: badges[status] || '待查询',
    prediction: info?.prediction ?? null,
    loading: false,
    error: info?.error ?? null,
  }
}

function specInfo(row: EntryRow): SpecificationState | null {
  return specInfos[String(row.id)] ?? null
}

function panel(row: EntryRow) {
  const key = String(row.id)
  const loading = Boolean(specLoading[key])
  const status = loading ? 'loading' : errKey(row)
  const base = panelFromState(status, specInfo(row))
  return {
    ...base,
    // 模板判断用原始状态（query_failed），不要和展示用的 tone 混淆。
    failed: specFailed[key] || base.state === 'query_failed',
    loading,
    text: loading ? '正在查询苗批状态…' : base.text,
  }
}

function errKey(row: EntryRow): string {
  const key = String(row.id)
  if (specFailed[key]) return 'query_failed'
  const info = specInfos[key]
  if (info) return info.state
  const cached = cachedSpecState(String(row['养殖区'] || ''))
  if (cached) return cached.status
  return 'idle'
}

function draftFor(row: EntryRow): Draft {
  const key = String(row.id)
  if (!drafts[key]) {
    const saved = loadDraft(Number(row.id))
    const weight = saved?.weight || (String(row['实测重量kg'] ?? '') ? String(row['实测重量kg']) : '')
    const count = saved?.count || (String(row['实测尾数'] ?? '') ? String(row['实测尾数']) : '')
    drafts[key] = {
      weight,
      count,
      restored: Boolean(saved && (saved.weight || saved.count)),
      restoredAt: saved ? new Date(saved.savedAt).toLocaleTimeString() : '',
    }
  }
  return drafts[key]
}

function persistDraft(row: EntryRow): void {
  const draft = draftFor(row)
  draft.restored = false
  saveDraft(Number(row.id), draft.weight, draft.count)
}

function measurePreview(row: EntryRow): string {
  const result = computeSpec(draftFor(row).weight, draftFor(row).count)
  return result ? result.spec : '待录入完整实测'
}

function canConfirm(row: EntryRow): boolean {
  if (isConfirmed(row)) return false
  return Boolean(computeSpec(draftFor(row).weight, draftFor(row).count))
}

function isConfirmed(row: EntryRow): boolean {
  return String(row.status) === '已确认'
}

function sourceLabel(row: EntryRow): string {
  return String(row['规格来源'] || '未核实')
}

function sourceTone(row: EntryRow): string {
  const label = sourceLabel(row)
  if (label.includes('实测')) return 'ok'
  if (label.includes('预测')) return 'warn'
  return 'muted'
}

function receiptOf(row: EntryRow): SpecReceipt | null {
  const receipt = (row as Record<string, unknown>)['人工规格回执']
  return receipt && typeof receipt === 'object' ? (receipt as SpecReceipt) : null
}

function rowMessage(id: number): string {
  return rowMessages[String(id)] || ''
}

async function refreshSpec(target: { id: number; zone: string }): Promise<void> {
  const key = String(target.id)
  const zone = String(target.zone || '').trim()
  if (!zone) {
    specInfos[key] = {
      state: 'zone_not_found', code: 'zone_not_found', ok: false, zone: null,
      prediction: null, valid_batch_count: 0, message: '该记录未填写养殖区，无法查询苗批',
    }
    return
  }
  specLoading[key] = true
  specFailed[key] = false
  try {
    const info = await loadSpecificationState(zone)
    specInfos[key] = info
    cacheSpecState(zone, info)
  } catch (error) {
    specFailed[key] = true
    rowMessages[key] = `接口查询失败，预测数据未加载：${error instanceof Error ? error.message : '未知错误'}`
  } finally {
    specLoading[key] = false
  }
}

async function refreshSpecs(): Promise<void> {
  await Promise.all(
    sortedRows.value.map((row) => refreshSpec({ id: Number(row.id), zone: String(row['养殖区'] || '') }))
  )
}

async function refreshCreateSpec(): Promise<void> {
  const zone = (createValues.value['养殖区'] || '').trim()
  if (!zone) {
    createStatus.value = 'zone_not_found'
    createSpec.value = null
    return
  }
  createStatus.value = 'loading'
  try {
    const info = await loadSpecificationState(zone)
    createSpec.value = info
    createStatus.value = info.state
    cacheSpecState(zone, info)
  } catch (error) {
    createStatus.value = 'query_failed'
    createSpec.value = null
    errorMessage.value = `接口查询失败，预测未加载：${error instanceof Error ? error.message : '未知错误'}`
  }
}

async function confirmMeasurement(row: EntryRow): Promise<void> {
  const key = String(row.id)
  rowMessages[key] = ''
  const draft = draftFor(row)
  const preview = computeSpec(draft.weight, draft.count)
  if (!preview) {
    rowMessages[key] = '实测重量和尾数需为正数；尾数未填或为 0 不能确认出塘'
    return
  }
  try {
    const result = await submitMeasurement(Number(row.id), {
      实测重量: draft.weight,
      实测尾数: draft.count,
    })
    if (!result.ok) throw new Error(result.message)
    clearDraft(Number(row.id))
    delete drafts[key]
    await reload()
  } catch (error) {
    rowMessages[key] = error instanceof Error ? error.message : '实测确认失败'
  }
}

async function runAction(action: string, row: EntryRow): Promise<void> {
  const key = String(row.id)
  rowMessages[key] = ''
  try {
    const values: Record<string, string> = action === '确认实测'
      ? { 实测重量: draftFor(row).weight, 实测尾数: draftFor(row).count }
      : {}
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    rowMessages[key] = error instanceof Error ? error.message : '操作失败'
  }
}

async function openCreate(): Promise<void> {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  createStatus.value = 'idle'
  createSpec.value = null
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate(): Promise<void> {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function exportRows(): Promise<void> {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, {})
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

watch(() => createValues.value['养殖区'], () => {
  createStatus.value = 'idle'
  createSpec.value = null
})

const ROWS_CACHE_KEY = 'harvest-rows-cache'

let reqNo = 0
async function reload(): Promise<void> {
  const current = ++reqNo
  errorMessage.value = ''
  try {
    const result = await listEntries(meta.key)
    if (current !== reqNo) return
    rows.value = result.items
    total.value = result.total
    try {
      localStorage.setItem(ROWS_CACHE_KEY, JSON.stringify(result.items))
    } catch {
      // 忽略存储不可用
    }
    await refreshSpecs()
  } catch (error) {
    if (current === reqNo) {
      errorMessage.value = error instanceof Error ? error.message : '读取失败'
      // 断线恢复：先恢复上次列表与已保存的测量草稿，再恢复缓存的苗批状态。
      try {
        const cachedRows = JSON.parse(localStorage.getItem(ROWS_CACHE_KEY) || '[]')
        if (Array.isArray(cachedRows) && cachedRows.length) {
          rows.value = cachedRows
          total.value = cachedRows.length
        }
      } catch {
        // 缓存损坏则保持空列表
      }
      for (const row of rows.value) {
        const cached = cachedSpecState(String(row['养殖区'] || ''))
        if (cached) specInfos[String(row.id)] = {
          state: cached.status, code: cached.status, ok: cached.status === 'loaded',
          zone: String(row['养殖区'] || ''), prediction: cached.prediction,
          valid_batch_count: 0, message: cached.message,
        }
        draftFor(row)
      }
    }
  }
}

onMounted(reload)
</script>
