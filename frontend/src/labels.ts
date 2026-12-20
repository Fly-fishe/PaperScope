export const STATUS: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' | 'primary' }> = {
  queued: { text: '排队中', type: 'info' },
  running: { text: '解析中', type: 'warning' },
  indexed: { text: '已索引', type: 'success' },
  failed: { text: '失败', type: 'danger' },
  completed: { text: '完成', type: 'success' },
}

export const QTYPE: Record<string, string> = {
  factual: '事实型', comparative: '对比型', survey: '综述型', controversial: '争议型',
}

export const METHOD: Record<string, string> = {
  bm25: 'BM25 全文', dense: '潜语义向量', fixed: '固定权重融合', dynamic: '动态融合（改进）',
  dense_lsa: '潜语义向量', fixed_fusion: '固定权重融合', dynamic_default: '动态融合（默认权重）',
  dynamic_tuned: '动态融合（开发集调参）', dynamic_no_expansion: '消融：去掉查询扩展',
  dynamic_no_metadata: '消融：去掉元数据分', dynamic_with_references: '消融：保留参考文献块',
}

export const STANCE: Record<string, { text: string; color: string }> = {
  support: { text: '支持', color: '#1f9d55' },
  partial_support: { text: '部分支持', color: '#7cbf5a' },
  neutral: { text: '中立', color: '#8a94a6' },
  conditional_refute: { text: '条件性反驳', color: '#e08a1e' },
  refute: { text: '明确反驳', color: '#d64545' },
  insufficient: { text: '证据不足', color: '#c4cad6' },
}

export const CONFLICT: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' }> = {
  none: { text: '无明显争议', type: 'success' },
  mild: { text: '轻度争议', type: 'info' },
  moderate: { text: '中度争议', type: 'warning' },
  high: { text: '高度争议', type: 'danger' },
  insufficient: { text: '证据不足', type: 'info' },
}

export const TREND: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' }> = {
  emerging: { text: '新兴', type: 'success' },
  stable: { text: '稳定', type: 'info' },
  declining: { text: '衰减', type: 'warning' },
  insufficient: { text: '证据不足', type: 'info' },
}

export const COMPONENT: Record<string, string> = {
  relevance: '证据相关度', agreement: '跨文献一致性', diversity: '独立来源', quality: '来源质量', coverage: '引用覆盖',
}

export const SECTION: Record<string, string> = {
  abstract: '摘要', introduction: '引言', method: '方法', results: '实验/结果', related: '相关工作',
  conclusion: '结论', limitations: '局限', appendix: '附录', references: '参考文献', body: '正文',
}

export const UNIT: Record<string, string> = { pdf_page: '页', slide: '幻灯片', section: '节' }

export function pct(value: number | null | undefined, digits = 1) {
  return value === null || value === undefined ? '—' : `${(value * 100).toFixed(digits)}%`
}

export function fmt(value: number | null | undefined, digits = 3) {
  return value === null || value === undefined ? '—' : value.toFixed(digits)
}

export function bytes(size: number) {
  return size > 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(size / 1024)} KB`
}
