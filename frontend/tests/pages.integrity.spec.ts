import { describe, expect, it } from 'vitest'

const pageModules = import.meta.glob('../src/pages/**/*.vue')

describe('Integridade das vistas', () => {
  for (const [path, loader] of Object.entries(pageModules)) {
    it(`importa ${path}`, async () => {
      const mod = await loader()
      expect(mod).toHaveProperty('default')
      expect(mod.default).toBeTruthy()
    }, 15000)
  }
})
