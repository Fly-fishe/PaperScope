<template>
  <div class="locale-switch" role="group" :aria-label="t('切换语言', 'Switch language')">
    <button
      type="button"
      :class="{ active: i18n.locale === 'zh' }"
      :aria-pressed="i18n.locale === 'zh'"
      :title="t('切换为中文', 'Switch to Chinese')"
      @click="setLocale('zh')"
    >
      {{ t('中文', 'Chinese') }}
    </button>
    <button
      type="button"
      :class="{ active: i18n.locale === 'en' }"
      :aria-pressed="i18n.locale === 'en'"
      :title="t('切换为英文', 'Switch to English')"
      @click="setLocale('en')"
    >
      {{ t('英文', 'English') }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { i18n, setLocale, t } from '../i18n'
</script>

<style scoped>
.locale-switch {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-soft, #f3f5f9);
  flex: none;
}
.locale-switch button {
  border: 0;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  padding: 6px 8px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}
.locale-switch button:hover { color: var(--ink); }
.locale-switch button.active {
  background: var(--panel, #fff);
  color: var(--accent);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.12);
}
.locale-switch button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
</style>
