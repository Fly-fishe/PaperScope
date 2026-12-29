import { t } from './i18n'

export const STATUS: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' | 'primary' }> = {
  queued: { get text() { return t('排队中', 'Queued') }, type: 'info' },
  running: { get text() { return t('解析中', 'Parsing') }, type: 'warning' },
  indexed: { get text() { return t('已索引', 'Indexed') }, type: 'success' },
  failed: { get text() { return t('失败', 'Failed') }, type: 'danger' },
  completed: { get text() { return t('完成', 'Completed') }, type: 'success' },
}

export const QTYPE: Record<string, string> = {
  get factual() { return t('事实型', 'Factual') },
  get comparative() { return t('对比型', 'Comparative') },
  get survey() { return t('综述型', 'Survey') },
  get controversial() { return t('争议型', 'Controversial') },
}

export const METHOD: Record<string, string> = {
  get bm25() { return t('BM25 全文', 'BM25 full-text') },
  get dense() { return t('潜语义向量', 'Latent semantic vectors') },
  get fixed() { return t('固定权重融合', 'Fixed-weight fusion') },
  get dynamic() { return t('动态融合（改进）', 'Dynamic fusion (improved)') },
  get dense_lsa() { return t('潜语义向量', 'Latent semantic vectors') },
  get fixed_fusion() { return t('固定权重融合', 'Fixed-weight fusion') },
  get dynamic_default() { return t('动态融合（默认权重）', 'Dynamic fusion (default weights)') },
  get dynamic_tuned() { return t('动态融合（开发集调参）', 'Dynamic fusion (dev-tuned)') },
  get dynamic_no_expansion() { return t('消融：去掉查询扩展', 'Ablation: no query expansion') },
  get dynamic_no_metadata() { return t('消融：去掉元数据分', 'Ablation: no metadata score') },
  get dynamic_with_references() { return t('消融：保留参考文献块', 'Ablation: keep reference chunks') },
}

export const STANCE: Record<string, { text: string; color: string }> = {
  support: { get text() { return t('支持', 'Support') }, color: '#1f9d55' },
  partial_support: { get text() { return t('部分支持', 'Partial support') }, color: '#7cbf5a' },
  neutral: { get text() { return t('中立', 'Neutral') }, color: '#8a94a6' },
  conditional_refute: { get text() { return t('条件性反驳', 'Conditional refute') }, color: '#e08a1e' },
  refute: { get text() { return t('明确反驳', 'Refute') }, color: '#d64545' },
  insufficient: { get text() { return t('证据不足', 'Insufficient evidence') }, color: '#c4cad6' },
}

export const CONFLICT: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' }> = {
  none: { get text() { return t('无明显争议', 'No notable conflict') }, type: 'success' },
  mild: { get text() { return t('轻度争议', 'Mild conflict') }, type: 'info' },
  moderate: { get text() { return t('中度争议', 'Moderate conflict') }, type: 'warning' },
  high: { get text() { return t('高度争议', 'High conflict') }, type: 'danger' },
  insufficient: { get text() { return t('证据不足', 'Insufficient evidence') }, type: 'info' },
}

export const TREND: Record<string, { text: string; type: 'success' | 'warning' | 'danger' | 'info' }> = {
  emerging: { get text() { return t('新兴', 'Emerging') }, type: 'success' },
  stable: { get text() { return t('稳定', 'Stable') }, type: 'info' },
  declining: { get text() { return t('衰减', 'Declining') }, type: 'warning' },
  insufficient: { get text() { return t('证据不足', 'Insufficient evidence') }, type: 'info' },
}

export const COMPONENT: Record<string, string> = {
  get relevance() { return t('证据相关度', 'Evidence relevance') },
  get agreement() { return t('跨文献一致性', 'Cross-document agreement') },
  get diversity() { return t('独立来源', 'Independent sources') },
  get quality() { return t('来源质量', 'Source quality') },
  get coverage() { return t('引用覆盖', 'Citation coverage') },
}

export const SECTION: Record<string, string> = {
  get abstract() { return t('摘要', 'Abstract') },
  get introduction() { return t('引言', 'Introduction') },
  get method() { return t('方法', 'Method') },
  get results() { return t('实验/结果', 'Results') },
  get related() { return t('相关工作', 'Related work') },
  get conclusion() { return t('结论', 'Conclusion') },
  get limitations() { return t('局限', 'Limitations') },
  get appendix() { return t('附录', 'Appendix') },
  get references() { return t('参考文献', 'References') },
  get body() { return t('正文', 'Body') },
}

export const UNIT: Record<string, string> = {
  get pdf_page() { return t('页', 'page') },
  get slide() { return t('幻灯片', 'slide') },
  get section() { return t('节', 'section') },
}

export function pct(value: number | null | undefined, digits = 1) {
  return value === null || value === undefined ? '—' : `${(value * 100).toFixed(digits)}%`
}

export function fmt(value: number | null | undefined, digits = 3) {
  return value === null || value === undefined ? '—' : value.toFixed(digits)
}

export function bytes(size: number) {
  return size > 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(size / 1024)} KB`
}
