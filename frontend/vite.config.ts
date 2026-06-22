import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import ui from '@nuxt/ui/vite'

// https://vitejs.dev/config/
export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) {
            return
          }

          if (id.includes('@internationalized/date')) {
            return 'date-utils'
          }
        }
      }
    }
  },
  resolve: {
    alias: {
      '@iconify/vue': fileURLToPath(new URL('./src/vendor/iconify-vue-stub.ts', import.meta.url)),
      '@nuxt/ui/dist/runtime/vue/components/Icon.vue': fileURLToPath(new URL('./src/components/LocalIcon.vue', import.meta.url))
    }
  },
  plugins: [
    vue(),
    ui({
      ui: {
        colors: {
          primary: 'green',
          neutral: 'zinc'
        },
        input: {
          slots: {
            root: 'w-full min-w-0'
          }
        },
        textarea: {
          slots: {
            root: 'w-full min-w-0'
          }
        },
        select: {
          slots: {
            base: 'w-full min-w-0 justify-between',
            content: 'w-max min-w-(--reka-select-trigger-width) max-w-[min(32rem,calc(100vw-2rem))]',
            itemWrapper: 'min-w-0',
            itemLabel: 'whitespace-normal overflow-visible text-clip',
            itemDescription: 'whitespace-normal overflow-visible text-clip'
          }
        },
        selectMenu: {
          slots: {
            base: 'w-full min-w-0 justify-between',
            content: 'w-max min-w-(--reka-select-trigger-width) max-w-[min(32rem,calc(100vw-2rem))]',
            itemWrapper: 'min-w-0',
            itemLabel: 'whitespace-normal overflow-visible text-clip',
            itemDescription: 'whitespace-normal overflow-visible text-clip'
          }
        }
      }
    })
  ]
})
