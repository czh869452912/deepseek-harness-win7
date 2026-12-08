import { defineConfig } from './official/node_modules/vitest/dist/config.js'
import base from './vitest.agent-lifecycle.config.mts'

export default defineConfig({ ...base, test: { ...base.test, include: [
  'reference/packages/compaction/*/tests/*.spec.ts',
  'scripts/oracles/compaction-pressure-boundary.spec.ts',
] } })
