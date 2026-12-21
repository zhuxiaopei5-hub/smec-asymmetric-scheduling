import argparse
from collections import defaultdict
from dataclasses import asdict
import csv
import hashlib
import json
from pathlib import Path
import platform
import random
from statistics import mean
from datetime import datetime, timezone

from .model import Config, Network, POLICIES, Predictor, Simulator, generate_tasks, quantile


def write_csv(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def bootstrap_ci(values, seed=914, repetitions=1_000):
    if len(values) < 2:
        return None, None
    rng = random.Random(seed)
    distribution = [mean(rng.choices(values, k=len(values))) for _ in range(repetitions)]
    return quantile(distribution, 0.025), quantile(distribution, 0.975)


def summarize(raw):
    groups = defaultdict(list)
    for row in raw:
        groups[(row['scenario'], row['load'], row['policy'])].append(row)
    summaries = []
    for (scenario, load, policy), runs in sorted(groups.items()):
        rates = [r['on_time_rate'] for r in runs]
        lo, hi = bootstrap_ci(rates)
        result = dict(scenario=scenario, load=load, policy=policy, seeds=len(runs),
                      on_time_mean=mean(rates), on_time_ci_low=lo, on_time_ci_high=hi)
        for field in ['drop_rate', 'locally_rescuable_drop_rate', 'wasted_core_fraction',
                      'core_utilization', 'executed_interval_coverage',
                      'short_on_time_rate', 'long_on_time_rate']:
            result[field + '_mean'] = mean(r[field] for r in runs)
        summaries.append(result)
    return summaries


def comparisons(raw):
    indexed = {(r['scenario'], r['load'], r['seed'], r['policy']): r for r in raw}
    cells = sorted({(r['scenario'], r['load']) for r in raw})
    seeds = sorted({r['seed'] for r in raw})
    output = []
    for scenario, load in cells:
        for baseline in [p.name for p in POLICIES if p.name != 'High-Low']:
            pairs = [(indexed.get((scenario, load, seed, 'High-Low')),
                      indexed.get((scenario, load, seed, baseline))) for seed in seeds]
            pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
            if not pairs:
                continue
            delta = [(a['on_time_rate'] - b['on_time_rate']) * 100 for a, b in pairs]
            lo, hi = bootstrap_ci(delta)
            output.append(dict(scenario=scenario, load=load, baseline=baseline,
                paired_seeds=len(pairs), on_time_delta_pp=mean(delta),
                delta_ci_low_pp=lo, delta_ci_high_pp=hi,
                wasted_core_fraction_delta_pp=mean((a['wasted_core_fraction'] - b['wasted_core_fraction']) * 100 for a, b in pairs)))
    return output


def report(output, cfg, raw, summary, paired):
    lines = [
        '# SMEC 风格调度：仿真初步结果', '',
        '> 这是课程研究的受控简化模型，不是 SMEC 论文结果复现，也不代表真实 5G 性能。', '',
        '## 本次实验', '',
        f'- {len(raw)} 次策略运行；每次任务生成持续 {cfg.duration_ms / 1000:g} 秒，之后排空系统。',
        f'- {cfg.cores} 个核心；普通执行占 1 核，加速占 2 核但仅提速 {cfg.boost_speed:g} 倍。',
        '- 策略共享任务输入、网络轨迹、已到达的探测反馈和 EDF 排序。',
        '- 所有到达任务都进入达标率分母；提前丢弃、过期丢弃和执行后超时都算失败。',
        '- 处理需求在本模型中已知，上传耗时已知；仅研究未来下行预测的不确定性。',
        '- 不模拟共享无线带宽、RAN 控制信令、GPU、跨小区切换或运行中抢占。', '',
        '## 达标率与资源代价', '',
        '各百分比先在每个 seed 内计算，再跨 seed 取算术平均。', '',
        '| 场景 | 负载 | 策略 | 达标率 | 丢弃率 | 失败计算占比 | 已执行任务区间覆盖率 |',
        '|---|---:|---|---:|---:|---:|---:|',
    ]
    for r in summary:
        lines.append(f"| {r['scenario']} | {r['load']:.2f} | {r['policy']} | {r['on_time_mean']:.2%} | {r['drop_rate_mean']:.2%} | {r['wasted_core_fraction_mean']:.2%} | {r['executed_interval_coverage_mean']:.2%} |")
    lines.extend(['', '## 分离决策相对基线：同 seed 配对差值', '',
        '达标率差值以百分点表示，正值有利于 High-Low。区间为跨 seed 的配对 percentile bootstrap 95% 区间（1000 次重采样）；少量 seed 的区间仅作探索，不支持最终显著性结论。', '',
        '| 场景 | 负载 | 对照 | 达标率差值 / pp | 95% 配对区间 / pp |',
        '|---|---:|---|---:|---|'])
    for r in paired:
        interval = 'seed 不足' if r['delta_ci_low_pp'] is None else f"[{r['delta_ci_low_pp']:+.2f}, {r['delta_ci_high_pp']:+.2f}]"
        lines.append(f"| {r['scenario']} | {r['load']:.2f} | {r['baseline']} | {r['on_time_delta_pp']:+.2f} | {interval} |")
    primary = [r for r in paired if r['baseline'] == 'Point-Point']
    if primary:
        best = max(primary, key=lambda r:r['on_time_delta_pp'])
        worst = min(primary, key=lambda r:r['on_time_delta_pp'])
        lines.extend(['', '## 如实读数', '',
            f"- 相对 Point-Point，最大观测差值是 {best['scenario']} / load={best['load']:.2f}：{best['on_time_delta_pp']:+.2f} pp。",
            f"- 最小观测差值是 {worst['scenario']} / load={worst['load']:.2f}：{worst['on_time_delta_pp']:+.2f} pp。",
            '- 不预设分离决策必然优胜。持续拥塞时，保留更多任务可能挤占其他任务，必须同时看失败计算代价。'])
    lines.extend(['', '## 读指标时注意', '',
        '- load 是任务按普通档执行的期望 CPU 工作量 / 核心容量，并不是实际利用率。加速会提高核心总消耗。',
        '- 区间由历史探测残差分位数得到，不是严格上下界，也不保证未来覆盖率。',
        '- 区间覆盖率仅对已执行任务计量，存在调度选择效应；独立探测历史另见 probe_history.csv。',
        '- locally_rescuable_drop 是事后局部诊断：若当时用空闲核心立即执行该任务，真实网络下可否达标。它不证明挽救后全局会更好。',
        '- High-NoDrop 对照很重要：如果不早丢弃更好，则当前负载尚不能证明复杂丢弃机制有必要。', '',
        '## 下一步的判定标准', '',
        '1. 检查 High-Low 相对 High-Point、Point-Low 的差值，区分加速改动与丢弃改动的贡献。',
        '2. 在不改策略定义的前提下增加 seed、仿真时长；分别扫负载、网络尖峰长度、反馈延迟、窗口大小和分位数。',
        '3. 参数选择与最终评估使用不同 seed；报告负结果和每类任务结果。',
        '4. 若收益只出现在极窄或刻意设置的条件，收窄主张或放弃该方案，不通过调整场景隐藏失败。', '',
        '来源：[SMEC 论文](https://arxiv.org/html/2601.19162v2)，尤其 §5.2、§5.3、§7.6、§8。'])
    (output / 'REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description='Causal deadline-scheduling simulation; no third-party packages required.')
    parser.add_argument('--duration', type=float, default=10, help='Task generation duration in seconds')
    parser.add_argument('--seeds', type=int, nargs='+', default=list(range(5)))
    parser.add_argument('--loads', type=float, nargs='+', default=[0.55, 0.85, 1.1])
    parser.add_argument('--scenarios', choices=Network.SCENARIOS, nargs='+', default=list(Network.SCENARIOS))
    parser.add_argument('--policies', choices=[p.name for p in POLICIES], nargs='+', default=[p.name for p in POLICIES])
    parser.add_argument('--cores', type=int, default=4)
    parser.add_argument('--boost-speed', type=float, default=1.6)
    parser.add_argument('--feedback-delay', type=float, default=20, help='Probe feedback lag in ms')
    parser.add_argument('--window', type=int, default=40, help='Residual history window')
    parser.add_argument('--quantiles', type=float, nargs=2, default=[0.1, 0.9], metavar=('LOW', 'HIGH'))
    parser.add_argument('--output', type=Path, default=Path('results/pilot'))
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error('Duplicate seeds would invalidate across-seed summaries')
    if any(x <= 0 for x in args.loads) or len(set(args.loads)) != len(args.loads):
        parser.error('Loads must be distinct and positive')
    cfg = Config(duration_ms=args.duration * 1000, cores=args.cores,
                 boost_speed=args.boost_speed, feedback_delay_ms=args.feedback_delay,
                 error_window=args.window, low_quantile=args.quantiles[0], high_quantile=args.quantiles[1])
    if args.output.exists() and any(args.output.iterdir()):
        parser.error('Output directory is nonempty; choose another --output to preserve previous runs')
    args.output.mkdir(parents=True, exist_ok=True)
    raw, probes, details = [], [], []
    policies = [p for p in POLICIES if p.name in args.policies]
    for scenario in args.scenarios:
        for seed in args.seeds:
            network = Network(scenario, seed, cfg.duration_ms)
            predictor = Predictor(network, cfg)
            if seed == args.seeds[0]:
                probes.extend(dict(scenario=scenario, seed=seed, **row) for row in predictor.probe_log)
            for load in args.loads:
                tasks = generate_tasks(cfg, load, seed)
                for policy in policies:
                    metrics, records = Simulator(cfg, tasks, network, predictor, policy).run()
                    raw.append(dict(scenario=scenario, load=load, seed=seed, **metrics))
                    # A bounded detailed trace for inspecting decisions in one
                    # scenario/load/seed, rather than gigabytes of repeated logs.
                    if scenario == args.scenarios[0] and load == args.loads[0] and seed == args.seeds[0]:
                        details.extend(dict(scenario=scenario, load=load, seed=seed,
                                            policy=policy.name, **r) for r in records)
            print(f'finished scenario={scenario} seed={seed}', flush=True)
    summary, paired = summarize(raw), comparisons(raw)
    write_csv(args.output / 'runs.csv', raw)
    write_csv(args.output / 'summary.csv', summary)
    write_csv(args.output / 'paired_comparisons.csv', paired)
    write_csv(args.output / 'probe_history.csv', probes)
    write_csv(args.output / 'task_trace.csv', details)
    sources = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
    manifest = dict(created_utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                    config=asdict(cfg), seeds=args.seeds, loads=args.loads,
                    scenarios=args.scenarios, policies=args.policies, source_sha256=sources)
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    report(args.output, cfg, raw, summary, paired)
    print(f'Results: {args.output.resolve()}')


if __name__ == '__main__':
    main()
