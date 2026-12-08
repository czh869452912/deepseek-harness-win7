import { expect, it } from 'vitest'
import fixture from './compaction-pressure-boundary.json'
import { selectCompactableRange } from '../../reference/packages/compaction/compaction-basic/src/region.ts'

it('keeps the system head and retains whole messages at the Issue 19 boundary', () => {
  const nodes = fixture.nodes.map((tokens, seq) => ({ tokens, seq }))
  const events = nodes.map(({ seq }) => ({ seq, type: seq === 0 ? 'system/message' : 'user/message' }))
  const session = {
    surface: { nodes: nodes.map(({ seq }) => seq), replaceGeneration: 0 },
    eventAt: (seq: number) => events[seq],
  } as unknown as Parameters<typeof selectCompactableRange>[0]
  const measurement = { nodes } as Parameters<typeof selectCompactableRange>[1]
  for (const { retain, range } of fixture.cases) {
    expect(selectCompactableRange(session, measurement, retain), `retain ${retain}`).toEqual(range)
  }
})
