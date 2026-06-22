import { defineComponent, h } from 'vue'
import { resolveLocalIcon } from '../utils/icons'

function normalizeIconName(icon: unknown) {
  if (typeof icon !== 'string') {
    return icon
  }

  if (icon.startsWith('i-lucide-')) {
    return icon
  }

  if (icon.startsWith('lucide-')) {
    return `i-${icon}`
  }

  return icon
}

export const Icon = defineComponent({
  name: 'IconifyIconStub',
  inheritAttrs: false,
  props: {
    icon: {
      type: [String, Object],
      required: true
    }
  },
  setup(props, { attrs }) {
    return () => {
      const component = resolveLocalIcon(normalizeIconName(props.icon))
      return component ? h(component, attrs) : null
    }
  }
})
