import { pt } from '@nuxt/ui/locale'

export const dashboardSearchLabel = 'Pesquisar...'
export const dashboardSearchPlaceholder = 'Escreva um comando ou pesquise...'

export const ptPTLocale = {
  ...pt,
  messages: {
    ...pt.messages,
    colorMode: {
      ...pt.messages.colorMode,
      system: 'Sistema',
      light: 'Claro',
      dark: 'Escuro'
    },
    commandPalette: {
      ...pt.messages.commandPalette,
      placeholder: dashboardSearchPlaceholder
    },
    dashboardSearch: {
      ...pt.messages.dashboardSearch,
      theme: 'Tema'
    },
    dashboardSearchButton: {
      ...pt.messages.dashboardSearchButton,
      label: dashboardSearchLabel
    }
  }
}
