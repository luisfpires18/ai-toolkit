// Run: node --experimental-strip-types tests/fable.check.ts
import { route } from '../hooks/policy.ts'
const cfg = { tiers: { fast: 'claude-haiku-5-5', balanced: 'claude-sonnet-5-5', deep: 'claude-opus-5-5' }, minUpgradeConfidence: 0.3, minDowngradeConfidence: 0.6 }
const d = (tier: any, risky = 0) => ({ tier, confidence: 0.9, effort: null, effortConfidence: null, risky } as any)
const eq = (a: any, b: any, m: string) => { if (a !== b) throw new Error(`${m}: ${a} != ${b}`) }
eq(route(d('deep'), { model: 'fable' }, cfg).model, null, 'fable alias kept')
eq(route(d('fast'), { model: 'claude-fable-5-2' }, cfg).model, null, 'fable id kept')
eq(route(d('deep', 0.9), { model: 'fable' }, cfg).model, null, 'fable kept under risk')
eq(route(d('fast'), { model: 'claude-opus-5-5' }, cfg).model, 'claude-haiku-5-5', 'opus still routed')
console.log('ok')
