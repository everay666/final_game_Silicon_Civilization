"""Reproducible Week2 engineering checks, not formal experiments or model evaluation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT.parent / 'silicon-civilization-backend'
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(BACKEND))

from backend.app.engine.full_runner import RunConfig
from silicon_agent.contracts.week2 import Week2Config
from silicon_agent.integration.week2 import run_week2


def verify_case(seed: int, drought: bool, *, end_tick: int = 12000) -> dict:
    events = Counter()
    deaths = Counter()
    shortfalls = Counter()
    event_digest = hashlib.sha256()

    def record(tick, rows):
        for event in rows:
            events[event['kind']] += 1
            if event['kind'] == 'death' and event.get('agent_id') is not None:
                deaths[event['reason']] += 1
            if event['kind'] == 'shortfall' and event.get('active'):
                shortfalls[event['resource']] += 1
            event_digest.update(json.dumps(event, sort_keys=True, ensure_ascii=False).encode('utf-8'))

    result = run_week2(RunConfig(seed=seed, quota_mode='none', drought=drought,
                                predator=False, reference_groups=False),
                       end_tick=end_tick, recorder=record)
    final = result.snapshot
    diagnostics = result.diagnostics
    # These checks assert system/strategy correctness, NEVER require all residents survive.
    checks = {
        'twelve_residents': len(final['agents']) == 12,
        'every_resident_decided': len(diagnostics['agents']) == 12,
        'finished': final['finished'],
        'duration_or_all_dead': final['tick_id'] == end_tick or not any(a['alive'] for a in final['agents']),
        'only_expected_rejections': set(diagnostics['rejections']) <= {
            'no_path', 'blocked_target', 'busy_or_cooldown', 'agent_busy',
            'insufficient_stamina', 'invalid_target', 'target_dead', 'out_of_reach',
            'resource_empty', 'inventory_full', 'quota_exhausted', 'no_action'}, 
        'positive_food_and_water_collected': all(diagnostics['harvested'].get(r, 0) > 0 for r in ('food', 'water')),
        'no_social_commands': not final['alliances'],
        'backend_animals_present': bool(final['animals']),
        'ledger_balanced': all(abs(v['balance_error']) < 1e-7 for v in final['ledger'].values()),
    }
    return dict(seed=seed, drought=drought, end_tick=end_tick, final_tick=final['tick_id'],
                sim_time=final['sim_time'], survivors=sum(a['alive'] for a in final['agents']),
                reached_duration=final['tick_id'] == end_tick,
                end_reason='duration' if final['tick_id'] == end_tick else 'all_dead',
                death_reasons=dict(deaths), shortfall_starts=dict(shortfalls),
                checks=checks, passed=all(checks.values()),
                decisions=diagnostics['decisions'], decisions_per_agent=diagnostics['agents'],
                reasons=diagnostics['reasons'], rejections=diagnostics['rejections'],
                failures=diagnostics['failures'], harvested=diagnostics['harvested'],
                backend_event_counts=dict(events), event_sha256=event_digest.hexdigest(),
                snapshot_sha256=hashlib.sha256(json.dumps(final, sort_keys=True).encode()).hexdigest(),
                animal_count=len(final['animals']),
                balance_errors={k: v['balance_error'] for k, v in final['ledger'].items()})


def verify_suite() -> dict:
    cases = []
    for drought in (False, True):
        for seed in (0, 1, 2):
            case = verify_case(seed, drought)
            cases.append(case)
            print(f"seed={seed} drought={drought} tick={case['final_tick']} "
                  f"survivors={case['survivors']} passed={case['passed']}", flush=True)
    return dict(kind='week2-engineering-regression-not-formal-experiment',
                config=Week2Config().model_dump(), auto_agents=False,
                reference_groups=False, quota_mode='none', predator=False,
                cases=cases, passed=all(c['passed'] for c in cases))


def save_report(report: dict, path: Path | None = None) -> Path:
    target = path or ROOT / '.artifacts' / 'week2-report.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    report = verify_suite()
    print(save_report(report, args.out))
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
