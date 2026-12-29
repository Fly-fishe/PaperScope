import { i18n } from './i18n'

const TREND_EN: Record<string, string> = {
  新兴: 'emerging',
  稳定: 'stable',
  衰减: 'declining',
  证据不足: 'insufficient evidence',
}

/**
 * Localize backend-generated template fragments (Wiki boilerplate, metadata
 * node descriptions, review draft scaffolding) for display. User-authored
 * content and paper excerpts are left untouched.
 */
export function localizeGeneratedContent(text: string | null | undefined): string {
  if (!text || i18n.locale !== 'en') return text || ''
  let out = text
  out = out.replace(/^原文第 (\d+) 页 · 抽取文本$/gm, 'Page $1 · extracted text')
  out = out.replace(/^文献标签形成的研究主题。$/gm, 'Research topic formed from paper tags.')
  out = out.replace(/^在这里整理研究知识、证据和相关文献。$/gm, 'Organize research knowledge, evidence, and related papers here.')
  out = out.replace(/^来自论文元数据标签：(.*)$/gm, 'From paper metadata tag: $1')
  out = out.replace(/^Wiki 内部链接：(\d+)$/gm, 'Wiki internal link: $1')
  out = out.replace(/^研究备注：(.*)$/gm, 'Research note: $1')
  out = out.replace(/^(.+?)（(新兴|稳定|衰减|证据不足)，(\d+) 篇）$/gm, (_m, label, trend, n) => `${label} (${TREND_EN[trend]}, ${n} papers)`)
  out = out.replace(/^关键词：(.*)$/gm, (_m, keywords) => 'Keywords: ' + keywords.split('、').join(', '))
  out = out.replace(/^- (.+?)（(\d{4})）：(.*)$/gm, (_m, title, year, body) => `- ${title} (${year}): ${body}`)
  out = out.replace(/^# 研究综述草稿$/gm, '# Research review draft')
  out = out.replace(
    /^> 由系统基于 (\d+) 篇文献（(\d{4})–(\d{4})）自动抽取生成，句子均为原文摘录并附出处，请编辑后使用。$/gm,
    '> Automatically generated from $1 papers ($2–$3). Sentences are source excerpts with citations; edit before use.',
  )
  out = out.replace(/^## (\d+)\. 研究背景$/gm, '## $1. Research background')
  out = out.replace(/^## (\d+)\. 研究主题$/gm, '## $1. Research topics')
  out = out.replace(/^## (\d+)\. 主要结论$/gm, '## $1. Key findings')
  out = out.replace(/^## (\d+)\. 局限$/gm, '## $1. Limitations')
  out = out.replace(/^## (\d+)\. 待研究问题$/gm, '## $1. Open questions')
  out = out.replace(/^## 参考来源$/gm, '## References')
  out = out.replace(/^## 原文摘录$/gm, '## Source excerpt')
  out = out.replace(/^## 关联知识$/gm, '## Related knowledge')
  out = out.replace(/^## 相关文献$/gm, '## Related papers')
  out = out.replace(/^## 研究笔记$/gm, '## Research notes')
  out = out.replace(/^## 检索证据（已审核）$/gm, '## Reviewed source evidence')
  out = out.replace(/^## 审核证据$/gm, '## Reviewed evidence')
  out = out.replace(/\(研究主题\)/g, '(research topic)')
  out = out.replace(/\(引用文献\)/g, '(cited paper)')
  out = out.replace(/（未在文献中找到相应表述，请人工补充。）/g, '(Not found in the literature; please add it manually.)')
  return out
}
