import type { ActionResult, EntryRow, SpecReceipt, SpecificationState } from '@/data/types'

type SpecPanelState = 'idle' | 'loading' | 'ready' | 'failed'

type SpecPanel = {
  state: SpecPanelState
  status: string
  message: string
  prediction: SpecificationState['prediction']
  zone: string
}

type MeasurementDraft = {
  weight: string
  count: string
  savedAt: string
}

const DRAFT_KEY = 'harvest-measurement-drafts'
const SPEC_CACHE_KEY = 'harvest-spec-states'

type SpecCache = Record<string, { status: string; message: string; prediction: SpecificationState['prediction']; savedAt: string }>

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // 存储不可用时只是无法断线恢复，不应阻塞录入。
  }
}

export function emptyPanel(): SpecPanel {
  return { state: 'idle', status: '', message: '', prediction: null, zone: '' }
}

/**
 * 取数结果的说明必须区分三种情况：
 * - no_valid_batch：查询成功但暂无可用苗批 → 引导人工实测
 * - query_failed：接口失败，预测未加载 → 提示重试，绝不把默认值当实测
 * - loaded：预测就绪，可沿用或改实测
 */
export function describeSpecState(status: string, message = ''): { tone: string; text: string } {
  if (status === 'loaded') return { tone: 'ok', text: message || '预测数据已加载，可沿用预测或录入实测' }
  if (status === 'no_valid_batch') {
    return { tone: 'warn', text: message || '暂无可用苗批：请按出塘规格录入当天实测重量和尾数' }
  }
  if (status === 'query_failed') {
    return { tone: 'danger', text: message || '接口查询失败，预测数据未加载；请重试，不要把默认值当成实测' }
  }
  if (status === 'zone_not_found') return { tone: 'danger', text: message || '未找到养殖区，无法查询苗批' }
  return { tone: 'muted', text: message || '尚未查询苗批状态' }
}

export function loadDraft(id: number): MeasurementDraft | null {
  const drafts = readJson<Record<string, MeasurementDraft>>(DRAFT_KEY, {})
  return drafts[String(id)] ?? null
}

export function saveDraft(id: number, weight: string, count: string): void {
  if (!weight && !count) return
  const drafts = readJson<Record<string, MeasurementDraft>>(DRAFT_KEY, {})
  drafts[String(id)] = { weight, count, savedAt: new Date().toISOString() }
  writeJson(DRAFT_KEY, drafts)
}

export function clearDraft(id: number): void {
  const drafts = readJson<Record<string, MeasurementDraft>>(DRAFT_KEY, {})
  delete drafts[String(id)]
  writeJson(DRAFT_KEY, drafts)
}

/** 断线时保留上次成功加载的规格状态，恢复后仍可核对预测来源。 */
export function cacheSpecState(zone: string, info: SpecificationState): void {
  if (!zone) return
  const cache = readJson<SpecCache>(SPEC_CACHE_KEY, {})
  cache[zone] = {
    status: info.state,
    message: info.message,
    prediction: info.prediction,
    savedAt: new Date().toISOString(),
  }
  writeJson(SPEC_CACHE_KEY, cache)
}

export function cachedSpecState(zone: string): SpecPanel | null {
  if (!zone) return null
  const cache = readJson<SpecCache>(SPEC_CACHE_KEY, {})
  const hit = cache[zone]
  if (!hit) return null
  return {
    state: 'ready',
    status: hit.status,
    message: `${hit.message}（离线恢复，${new Date(hit.savedAt).toLocaleTimeString()} 缓存）`,
    prediction: hit.prediction,
    zone,
  }
}

/** 20kg / 50尾 → 400g/尾；尾数缺失或为 0 时返回 null，不生成 0g。 */
export function computeSpec(weight: string, count: string): { grams: number; spec: string } | null {
  const weightNumber = Number((weight.match(/[\d.]+/) ?? [''])[0])
  const countNumber = Number((count.match(/[\d.]+/) ?? [''])[0])
  if (!Number.isFinite(weightNumber) || weightNumber <= 0) return null
  if (!Number.isFinite(countNumber) || countNumber <= 0 || !Number.isInteger(countNumber)) return null
  const grams = (weightNumber * 1000) / countNumber
  return { grams, spec: `${Math.round(grams * 100) / 100}g/尾` }
}

export function receiptSource(receipt: SpecReceipt | null | undefined): string {
  if (!receipt) return '未核实'
  return receipt.source_label || '未核实'
}

export function receiptTone(receipt: SpecReceipt | null | undefined): string {
  if (!receipt) return 'muted'
  if (receipt.source === 'manual') return 'ok'
  if (receipt.source === 'prediction') return 'warn'
  return 'muted'
}

export type { ActionResult, EntryRow, SpecPanel, MeasurementDraft }
