/**
 * Tyre-set inventory and legality (W3 stream 2; FIA B6.2.4, B6.3.4, B6.3.6). Mirror of src/parc/world/tyre_legality.py:
 * the two are checked against one fixture (contracts/fixtures/tyre_legality_cases_v0.json).
 * Legality is computed after the race and never repaired; a plan is refused with the code. Wet tyres are unsupported.
 */
export type DrySpec = 'hard' | 'medium' | 'soft';
export interface TyreRules {
  hard: number;
  medium: number;
  soft: number;
  max_dry_sets_used: number;
  min_distinct_dry_specs: number;
}
export type Severity = 'violation' | 'info';
export type Finding = [code: string, severity: Severity];

const PREFIX: Record<string, DrySpec> = { H: 'hard', M: 'medium', S: 'soft' };
const WET = /^(?:[IW]\d+|intermediate|wet)$/i;

export function inventory(rules: TyreRules): Map<string, DrySpec> {
  const out = new Map<string, DrySpec>();
  for (const [p, n] of [['H', rules.hard], ['M', rules.medium], ['S', rules.soft]] as const) {
    for (let i = 1; i <= n; i++) out.set(`${p}${i}`, PREFIX[p]);
  }
  return out;
}

export function checkUsage(rules: TyreRules, used: string[], finished = true): Finding[] {
  const inv = inventory(rules);
  const out: Finding[] = [];
  const seen = new Set<string>();
  const specs = new Set<DrySpec>();
  if (used.length === 0) out.push(['no_tyres_used', 'violation']);
  for (const id of used) {
    if (WET.test(id)) out.push(['wet_tyres_unsupported', 'violation']);
    else if (!inv.has(id)) out.push(['unknown_set', 'violation']);
    else if (seen.has(id)) out.push(['set_reused', 'violation']);
    else specs.add(inv.get(id) as DrySpec);
    seen.add(id);
  }
  let dry = 0;
  for (const id of seen) if (inv.has(id)) dry++;
  if (dry > rules.max_dry_sets_used) out.push(['too_many_dry_sets', 'violation']);
  if (used.length > 0 && specs.size < rules.min_distinct_dry_specs) {
    out.push(finished ? ['one_spec_only', 'violation'] : ['exempt_dnf_one_spec', 'info']);
  }
  return out;
}

export function tyreRulesFromDefaults(d: Record<string, number>): TyreRules {
  return { hard: d.hard_sets, medium: d.medium_sets, soft: d.soft_sets, max_dry_sets_used: d.max_dry_sets_used, min_distinct_dry_specs: d.min_distinct_dry_specs };
}
