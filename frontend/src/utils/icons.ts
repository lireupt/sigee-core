import { defineAsyncComponent, markRaw, type Component } from 'vue'

const lucideModules: Record<
  string,
  () => Promise<{ default: Component }>
> = {
  'archive': () => import('lucide-vue-next/dist/esm/icons/archive.js'),
  'alert-triangle': () => import('lucide-vue-next/dist/esm/icons/triangle-alert.js'),
  'arrow-down-wide-narrow': () => import('lucide-vue-next/dist/esm/icons/arrow-down-wide-narrow.js'),
  'arrow-left': () => import('lucide-vue-next/dist/esm/icons/arrow-left.js'),
  'arrow-right': () => import('lucide-vue-next/dist/esm/icons/arrow-right.js'),
  'arrow-right-left': () => import('lucide-vue-next/dist/esm/icons/arrow-right-left.js'),
  'arrow-right-circle': () => import('lucide-vue-next/dist/esm/icons/circle-arrow-right.js'),
  'arrow-up-down': () => import('lucide-vue-next/dist/esm/icons/arrow-up-down.js'),
  'arrow-up-narrow-wide': () => import('lucide-vue-next/dist/esm/icons/arrow-up-narrow-wide.js'),
  'arrow-up-right': () => import('lucide-vue-next/dist/esm/icons/arrow-up-right.js'),
  'badge-check': () => import('lucide-vue-next/dist/esm/icons/badge-check.js'),
  'bell': () => import('lucide-vue-next/dist/esm/icons/bell.js'),
  'book-open': () => import('lucide-vue-next/dist/esm/icons/book-open.js'),
  'book-open-check': () => import('lucide-vue-next/dist/esm/icons/book-open-check.js'),
  'book-open-text': () => import('lucide-vue-next/dist/esm/icons/book-open-text.js'),
  'book-user': () => import('lucide-vue-next/dist/esm/icons/book-user.js'),
  'briefcase': () => import('lucide-vue-next/dist/esm/icons/briefcase.js'),
  'briefcase-business': () => import('lucide-vue-next/dist/esm/icons/briefcase-business.js'),
  'building-2': () => import('lucide-vue-next/dist/esm/icons/building-2.js'),
  'calendar': () => import('lucide-vue-next/dist/esm/icons/calendar.js'),
  'calendar-check': () => import('lucide-vue-next/dist/esm/icons/calendar-check.js'),
  'calendar-check-2': () => import('lucide-vue-next/dist/esm/icons/calendar-check-2.js'),
  'calendar-clock': () => import('lucide-vue-next/dist/esm/icons/calendar-clock.js'),
  'calendar-days': () => import('lucide-vue-next/dist/esm/icons/calendar-days.js'),
  'calendar-off': () => import('lucide-vue-next/dist/esm/icons/calendar-off.js'),
  'calendar-range': () => import('lucide-vue-next/dist/esm/icons/calendar-range.js'),
  'calendar-x-2': () => import('lucide-vue-next/dist/esm/icons/calendar-x-2.js'),
  'chart-column': () => import('lucide-vue-next/dist/esm/icons/chart-column.js'),
  'chart-pie': () => import('lucide-vue-next/dist/esm/icons/chart-pie.js'),
  'check': () => import('lucide-vue-next/dist/esm/icons/check.js'),
  'check-check': () => import('lucide-vue-next/dist/esm/icons/check-check.js'),
  'check-circle': () => import('lucide-vue-next/dist/esm/icons/circle-check.js'),
  'chevrons-left': () => import('lucide-vue-next/dist/esm/icons/chevrons-left.js'),
  'chevrons-right': () => import('lucide-vue-next/dist/esm/icons/chevrons-right.js'),
  'chevron-down': () => import('lucide-vue-next/dist/esm/icons/chevron-down.js'),
  'circle-alert': () => import('lucide-vue-next/dist/esm/icons/circle-alert.js'),
  'circle-check': () => import('lucide-vue-next/dist/esm/icons/circle-check.js'),
  'circle-dollar-sign': () => import('lucide-vue-next/dist/esm/icons/circle-dollar-sign.js'),
  'circle-pause': () => import('lucide-vue-next/dist/esm/icons/circle-pause.js'),
  'circle-play': () => import('lucide-vue-next/dist/esm/icons/circle-play.js'),
  'circle-stop': () => import('lucide-vue-next/dist/esm/icons/circle-stop.js'),
  'circle-x': () => import('lucide-vue-next/dist/esm/icons/circle-x.js'),
  'circle-check-big': () => import('lucide-vue-next/dist/esm/icons/circle-check-big.js'),
  'clipboard-check': () => import('lucide-vue-next/dist/esm/icons/clipboard-check.js'),
  'clipboard-list': () => import('lucide-vue-next/dist/esm/icons/clipboard-list.js'),
  'clipboard-plus': () => import('lucide-vue-next/dist/esm/icons/clipboard-plus.js'),
  'clock-3': () => import('lucide-vue-next/dist/esm/icons/clock-3.js'),
  'clock': () => import('lucide-vue-next/dist/esm/icons/clock.js'),
  'copy': () => import('lucide-vue-next/dist/esm/icons/copy.js'),
  'door-open': () => import('lucide-vue-next/dist/esm/icons/door-open.js'),
  'download': () => import('lucide-vue-next/dist/esm/icons/download.js'),
  'ellipsis': () => import('lucide-vue-next/dist/esm/icons/ellipsis.js'),
  'ellipsis-vertical': () => import('lucide-vue-next/dist/esm/icons/ellipsis-vertical.js'),
  'eye': () => import('lucide-vue-next/dist/esm/icons/eye.js'),
  'ban': () => import('lucide-vue-next/dist/esm/icons/ban.js'),
  'chevron-left': () => import('lucide-vue-next/dist/esm/icons/chevron-left.js'),
  'chevron-right': () => import('lucide-vue-next/dist/esm/icons/chevron-right.js'),
  'file-check': () => import('lucide-vue-next/dist/esm/icons/file-check.js'),
  'file-clock': () => import('lucide-vue-next/dist/esm/icons/file-clock.js'),
  'file-down': () => import('lucide-vue-next/dist/esm/icons/file-down.js'),
  'file-search': () => import('lucide-vue-next/dist/esm/icons/file-search.js'),
  'file-warning': () => import('lucide-vue-next/dist/esm/icons/file-exclamation-point.js'),
  'file-pen-line': () => import('lucide-vue-next/dist/esm/icons/file-pen-line.js'),
  'file-plus': () => import('lucide-vue-next/dist/esm/icons/file-plus.js'),
  'file-spreadsheet': () => import('lucide-vue-next/dist/esm/icons/file-spreadsheet.js'),
  'file-text': () => import('lucide-vue-next/dist/esm/icons/file-text.js'),
  'folder-open': () => import('lucide-vue-next/dist/esm/icons/folder-open.js'),
  'folder-clock': () => import('lucide-vue-next/dist/esm/icons/folder-clock.js'),
  'gauge': () => import('lucide-vue-next/dist/esm/icons/gauge.js'),
  'graduation-cap': () => import('lucide-vue-next/dist/esm/icons/graduation-cap.js'),
  'history': () => import('lucide-vue-next/dist/esm/icons/history.js'),
  'hourglass': () => import('lucide-vue-next/dist/esm/icons/hourglass.js'),
  'id-card': () => import('lucide-vue-next/dist/esm/icons/id-card.js'),
  'image': () => import('lucide-vue-next/dist/esm/icons/image.js'),
  'inbox': () => import('lucide-vue-next/dist/esm/icons/inbox.js'),
  'info': () => import('lucide-vue-next/dist/esm/icons/info.js'),
  'key-round': () => import('lucide-vue-next/dist/esm/icons/key-round.js'),
  'layout-dashboard': () => import('lucide-vue-next/dist/esm/icons/layout-dashboard.js'),
  'layout-list': () => import('lucide-vue-next/dist/esm/icons/layout-list.js'),
  'link': () => import('lucide-vue-next/dist/esm/icons/link.js'),
  'list': () => import('lucide-vue-next/dist/esm/icons/list.js'),
  'list-plus': () => import('lucide-vue-next/dist/esm/icons/list-plus.js'),
  'list-checks': () => import('lucide-vue-next/dist/esm/icons/list-checks.js'),
  'loader': () => import('lucide-vue-next/dist/esm/icons/loader.js'),
  'lock': () => import('lucide-vue-next/dist/esm/icons/lock.js'),
  'lock-open': () => import('lucide-vue-next/dist/esm/icons/lock-open.js'),
  'lock-keyhole': () => import('lucide-vue-next/dist/esm/icons/lock-keyhole.js'),
  'log-in': () => import('lucide-vue-next/dist/esm/icons/log-in.js'),
  'log-out': () => import('lucide-vue-next/dist/esm/icons/log-out.js'),
  'mail': () => import('lucide-vue-next/dist/esm/icons/mail.js'),
  'mail-check': () => import('lucide-vue-next/dist/esm/icons/mail-check.js'),
  'mail-plus': () => import('lucide-vue-next/dist/esm/icons/mail-plus.js'),
  'mail-question': () => import('lucide-vue-next/dist/esm/icons/mail-question-mark.js'),
  'map-pinned': () => import('lucide-vue-next/dist/esm/icons/map-pinned.js'),
  'menu': () => import('lucide-vue-next/dist/esm/icons/menu.js'),
  'message-square-text': () => import('lucide-vue-next/dist/esm/icons/message-square-text.js'),
  'moon': () => import('lucide-vue-next/dist/esm/icons/moon.js'),
  'network': () => import('lucide-vue-next/dist/esm/icons/network.js'),
  'octagon-x': () => import('lucide-vue-next/dist/esm/icons/octagon-x.js'),
  'palette': () => import('lucide-vue-next/dist/esm/icons/palette.js'),
  'paperclip': () => import('lucide-vue-next/dist/esm/icons/paperclip.js'),
  'panel-left-close': () => import('lucide-vue-next/dist/esm/icons/panel-left-close.js'),
  'panel-left-open': () => import('lucide-vue-next/dist/esm/icons/panel-left-open.js'),
  'pencil': () => import('lucide-vue-next/dist/esm/icons/pencil.js'),
  'phone': () => import('lucide-vue-next/dist/esm/icons/phone.js'),
  'plus': () => import('lucide-vue-next/dist/esm/icons/plus.js'),
  'refresh-ccw': () => import('lucide-vue-next/dist/esm/icons/refresh-ccw.js'),
  'refresh-cw': () => import('lucide-vue-next/dist/esm/icons/refresh-cw.js'),
  'reply': () => import('lucide-vue-next/dist/esm/icons/reply.js'),
  'rotate-ccw': () => import('lucide-vue-next/dist/esm/icons/rotate-ccw.js'),
  'save': () => import('lucide-vue-next/dist/esm/icons/save.js'),
  'search': () => import('lucide-vue-next/dist/esm/icons/search.js'),
  'search-check': () => import('lucide-vue-next/dist/esm/icons/search-check.js'),
  'send': () => import('lucide-vue-next/dist/esm/icons/send.js'),
  'settings-2': () => import('lucide-vue-next/dist/esm/icons/settings-2.js'),
  'shield': () => import('lucide-vue-next/dist/esm/icons/shield.js'),
  'shield-alert': () => import('lucide-vue-next/dist/esm/icons/shield-alert.js'),
  'shield-check': () => import('lucide-vue-next/dist/esm/icons/shield-check.js'),
  'shopping-cart': () => import('lucide-vue-next/dist/esm/icons/shopping-cart.js'),
  'sitemap': () => import('lucide-vue-next/dist/esm/icons/workflow.js'),
  'school': () => import('lucide-vue-next/dist/esm/icons/school.js'),
  'sliders-horizontal': () => import('lucide-vue-next/dist/esm/icons/sliders-horizontal.js'),
  'star': () => import('lucide-vue-next/dist/esm/icons/star.js'),
  'sun': () => import('lucide-vue-next/dist/esm/icons/sun.js'),
  'table-properties': () => import('lucide-vue-next/dist/esm/icons/table-properties.js'),
  'trash': () => import('lucide-vue-next/dist/esm/icons/trash.js'),
  'trash-2': () => import('lucide-vue-next/dist/esm/icons/trash-2.js'),
  'triangle-alert': () => import('lucide-vue-next/dist/esm/icons/triangle-alert.js'),
  'toggle-right': () => import('lucide-vue-next/dist/esm/icons/toggle-right.js'),
  'upload': () => import('lucide-vue-next/dist/esm/icons/upload.js'),
  'user': () => import('lucide-vue-next/dist/esm/icons/user.js'),
  'user-check': () => import('lucide-vue-next/dist/esm/icons/user-check.js'),
  'user-minus': () => import('lucide-vue-next/dist/esm/icons/user-minus.js'),
  'user-plus': () => import('lucide-vue-next/dist/esm/icons/user-plus.js'),
  'user-round': () => import('lucide-vue-next/dist/esm/icons/user-round.js'),
  'user-round-cog': () => import('lucide-vue-next/dist/esm/icons/user-round-cog.js'),
  'user-round-pen': () => import('lucide-vue-next/dist/esm/icons/user-round-pen.js'),
  'user-round-x': () => import('lucide-vue-next/dist/esm/icons/user-round-x.js'),
  'user-x': () => import('lucide-vue-next/dist/esm/icons/user-x.js'),
  'users': () => import('lucide-vue-next/dist/esm/icons/users.js'),
  'wallet': () => import('lucide-vue-next/dist/esm/icons/wallet.js'),
  'workflow': () => import('lucide-vue-next/dist/esm/icons/workflow.js'),
  'x': () => import('lucide-vue-next/dist/esm/icons/x.js')
}
const iconCache = new Map<string, Component>()

export function resolveLocalIcon(name: unknown): Component | null {
  if (!name) {
    return null
  }

  if (typeof name !== 'string') {
    return name as Component
  }

  if (!name.startsWith('i-lucide-')) {
    return null
  }

  const iconName = name.replace(/^i-lucide-/, '')
  const loader = lucideModules[iconName]

  if (!loader) {
    if (import.meta.env.DEV) {
      console.warn(`[icons] Missing local Lucide icon: ${name}`)
    }

    return null
  }

  const cached = iconCache.get(iconName)
  if (cached) {
    return cached
  }

  const component = markRaw(defineAsyncComponent(async () => {
    const mod = await loader()
    return mod.default
  }))

  iconCache.set(iconName, component)
  return component
}
