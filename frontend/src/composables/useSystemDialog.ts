import { computed, reactive } from 'vue'

type DialogColor = 'primary' | 'success' | 'warning' | 'error' | 'neutral'

type ConfirmOptions = {
  title: string
  description?: string
  confirmLabel?: string
  cancelLabel?: string
  color?: DialogColor
  icon?: string
  requireInput?: boolean
  inputLabel?: string
  inputPlaceholder?: string
  inputRequiredMessage?: string
}

type PendingDialog = ConfirmOptions & {
  open: boolean
  inputValue: string
  inputError: string
  resolve: (value: boolean | string) => void
}

const dialog = reactive<PendingDialog>({
  open: false,
  title: '',
  description: '',
  confirmLabel: 'Confirmar',
  cancelLabel: 'Cancelar',
  color: 'primary',
  icon: 'i-lucide-circle-alert',
  requireInput: false,
  inputLabel: '',
  inputPlaceholder: '',
  inputRequiredMessage: 'Preencha este campo para continuar.',
  inputValue: '',
  inputError: '',
  resolve: () => {}
})

const confirmDisabled = computed(() => dialog.requireInput && !dialog.inputValue.trim())

function openDialog(options: ConfirmOptions) {
  return new Promise<boolean | string>((resolve) => {
    Object.assign(dialog, {
      open: true,
      title: options.title,
      description: options.description || '',
      confirmLabel: options.confirmLabel || 'Confirmar',
      cancelLabel: options.cancelLabel || 'Cancelar',
      color: options.color || 'primary',
      icon: options.icon || (options.color === 'error' ? 'i-lucide-triangle-alert' : 'i-lucide-circle-alert'),
      requireInput: options.requireInput || false,
      inputLabel: options.inputLabel || '',
      inputPlaceholder: options.inputPlaceholder || '',
      inputRequiredMessage: options.inputRequiredMessage || 'Preencha este campo para continuar.',
      inputValue: '',
      inputError: '',
      resolve
    })
  })
}

function closeWith(value: boolean | string) {
  const resolve = dialog.resolve
  dialog.open = false
  dialog.inputValue = ''
  dialog.inputError = ''
  dialog.resolve = () => {}
  resolve(value)
}

function cancelDialog() {
  closeWith(false)
}

function submitDialog() {
  if (dialog.requireInput && !dialog.inputValue.trim()) {
    dialog.inputError = dialog.inputRequiredMessage || 'Preencha este campo para continuar.'
    return
  }

  closeWith(dialog.requireInput ? dialog.inputValue.trim() : true)
}

export function useSystemDialog() {
  async function confirmAction(options: ConfirmOptions) {
    return (await openDialog(options)) === true
  }

  async function promptAction(options: ConfirmOptions) {
    const result = await openDialog({ ...options, requireInput: true })
    return typeof result === 'string' ? result : ''
  }

  return {
    dialog,
    confirmDisabled,
    confirmAction,
    promptAction,
    cancelDialog,
    submitDialog
  }
}
