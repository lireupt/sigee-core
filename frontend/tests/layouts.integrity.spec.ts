import { describe, expect, it } from 'vitest'

const layoutModules = import.meta.glob('../src/layouts/**/*.vue')

describe('Integridade dos layouts', () => {
  for (const [path, loader] of Object.entries(layoutModules)) {
    it(`importa ${path}`, async () => {
      const mod = await loader()
      expect(mod).toHaveProperty('default')
      expect(mod.default).toBeTruthy()
    }, 15000)
  }
})
