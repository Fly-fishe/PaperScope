import { reactive } from 'vue'

export type Locale = 'zh' | 'en'

const STORAGE_KEY = 'ps.locale'

function readLocale(): Locale {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'en' ? 'en' : 'zh'
  } catch {
    return 'zh'
  }
}

export const i18n = reactive<{ locale: Locale }>({ locale: readLocale() })

function applyDocumentLang() {
  if (typeof document === 'undefined') return
  document.documentElement.lang = i18n.locale === 'en' ? 'en' : 'zh-CN'
  document.title = t('科研文献证据问答', 'PaperScope · Research Evidence Workbench')
}

applyDocumentLang()

export function setLocale(locale: Locale) {
  i18n.locale = locale
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    /* storage unavailable */
  }
  applyDocumentLang()
}

export function toggleLocale() {
  setLocale(i18n.locale === 'zh' ? 'en' : 'zh')
}

type Param = string | number

/**
 * Translate a UI string. The Chinese source text is the canonical key and the
 * English translation is provided alongside it.
 */
export function t(zh: string, en?: string, params?: Record<string, Param>): string {
  let text = i18n.locale === 'en' ? (en ?? zh) : zh
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      text = text.split(`{${key}}`).join(String(value))
    }
  }
  return text
}

export function localizedProjectName(project: { name?: string | null; name_en?: string | null } | null | undefined): string {
  if (!project) return ''
  return i18n.locale === 'en' && project.name_en ? project.name_en : project.name || ''
}

export function localizedProjectDescription(
  project: { description?: string | null; description_en?: string | null } | null | undefined,
): string {
  if (!project) return ''
  return i18n.locale === 'en' && project.description_en ? project.description_en : project.description || ''
}
