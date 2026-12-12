"""30 bounded engineering runs, not formal experiments or paid-model evaluation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT.parent / 'silicon-civilization-backend'))

from backend.app.engine.full_runner import RunConfig
from silicon_agent.integration.week34 import run_week34
from verify_week2 import verify_case as week2_case


def verify_case(seed, drought, mode, *, end_tick=12000):
    counts, deaths, rejections, failures = Counter(), Counter(), Counter(), Counter()
    digest = hashlib.sha256()

    def record(tick, events):
        for event in events:
            kind = event['kind']
            counts[kind] += 1
            if kind == 'death' and event.get('agent_id'):
                deaths[event.get('reason')] += 1
            if kind == 'decision_rejected':
                rejections[f"{event.get('channel')}:{event.get('reason')}"] += 1
            if kind in ('action_failed', 'governance_action_failed'):
                failures[f"{kind}:{event.get('reason')}"] += 1
            digest.update(json.dumps(event, sort_keys=True, ensure_ascii=False).encode('utf-8'))

    started = time.monotonic()
    result = run_week34(RunConfig(seed=seed, drought=drought, quota_mode=mode,
                                 predator=False, reference_groups=False),
                        end_tick=end_tick, recorder=record)
    final, diag = result.snapshot, result.diagnostics
    checks = dict(twelve_residents=len(final['agents']) == 12,
                  all_observed=len(diag['agents']) == 12,
                  finished=bool(final['finished']),
                  duration_or_all_dead=final['tick_id'] == end_tick or not any(a['alive'] for a in final['agents']),
                  positive_food_and_water_collected=all(diag['harvested'].get(r, 0) > 0 for r in ('food', 'water')),
                  ledger_balanced=all(abs(v['balance_error']) < 1e-7 for v in final['ledger'].values()),
                  backend_animals_present=bool(final['animals']),
                  no_quota_violation_events=not counts['quota_violation'],
                  no_hostile_commands=not any(diag['decisions'].get(k, 0) for k in ('ROB', 'ATTACK', 'HUNT')),
                  inventories_nonnegative=all(a['food'] >= 0 and a['water'] >= 0 for a in final['agents']))
    return dict(seed=seed, drought=drought, quota_mode=mode, end_tick=end_tick,
                final_tick=final['tick_id'], sim_time=final['sim_time'],
                reached_duration=final['tick_id'] == end_tick,
                end_reason='duration' if final['tick_id'] == end_tick else 'all_dead',
                survivors=sum(a['alive'] for a in final['agents']), death_reasons=dict(deaths),
                wall_seconds=round(time.monotonic() - started, 3), checks=checks,
                passed=all(checks.values()), decisions=diag['decisions'], reasons=diag['reasons'],
                physical_rejections=diag['rejections'], rejections=dict(rejections), failures=dict(failures),
                harvested=diag['harvested'], backend_event_counts=dict(counts),
                event_sha256=digest.hexdigest(),
                snapshot_sha256=hashlib.sha256(json.dumps(final, sort_keys=True).encode()).hexdigest(),
                balance_errors={key: item['balance_error'] for key, item in final['ledger'].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / '.artifacts/week03_06/engineering-30.json')
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    report = dict(kind='week03-06-engineering-not-formal-experiment', residents=12,
                  end_tick=12000, intended_sim_seconds=600, auto_agents=False,
                  reference_groups=False, predator=False, model_calls=0,
                  week34_cases=[], week2_cases=[], complete=False, passed=False)

    def save():
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    save()
    for drought in (False, True):
        for seed in (0, 1, 2):
            for mode in ('none', 'fixed', 'threshold', 'negotiated'):
                case = verify_case(seed, drought, mode)
                report['week34_cases'].append(case)
                save()
                print(f"W34 seed={seed} drought={drought} mode={mode} tick={case['final_tick']} "
                      f"survivors={case['survivors']} passed={case['passed']}", flush=True)
    for drought in (False, True):
        for seed in (0, 1, 2):
            case = week2_case(seed, drought)
            report['week2_cases'].append(case)
            save()
            print(f"W2 seed={seed} drought={drought} tick={case['final_tick']} "
                  f"survivors={case['survivors']} passed={case['passed']}", flush=True)
    report['complete'] = True
    report['passed'] = all(case['passed'] for case in report['week34_cases'] + report['week2_cases'])
    save()
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
