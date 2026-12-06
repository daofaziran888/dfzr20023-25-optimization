/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

/** 共享取数规则返回的规格状态：loaded / no_valid_batch / query_failed / zone_not_found */
export type SpecificationState = {
  state: string
  code: string
  ok: boolean
  zone: string | null
  prediction: Record<string, unknown> | null
  valid_batch_count: number
  message: string
  error?: string | null
}

export type SpecReceipt = {
  receipt_no?: string
  harvest_id?: number
  zone?: string
  source?: string
  source_label?: string
  spec?: string
  grams_per_fish?: number | null
  weight_kg?: number | null
  count?: number | null
  status?: string
  frozen?: boolean
  legacy?: boolean
  verification_conclusion?: string
  source_check?: {
    state: string
    can_close: boolean
    batch?: string | null
    message: string
    conclusion: string
  }
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
