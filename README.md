# SMEC 边缘调度实验

本仓库研究边缘服务器如何结合可用核数、排队压力和任务类别，决定是否提前丢弃请求。最新实验采用 ns-3.47 模拟 Wi-Fi 802.11ax 收发和动态多核 CPU 调度。早期实验通过 C++ 接口调用 SMEC 的历史统计和丢弃函数。两者的适用范围不同，均未复现完整 5G 测试床。

## 最新实验 · 按任务类别调整计算余量

[分类调度判据](experiments/class_margin/decision.h)在边缘派发时为短任务设置 12% 余量上限，为长任务设置 12% 起点。预热后，积压和近期同类任务的计算耗时波动共同决定实际余量。无线选档和加速逻辑保持相同。五组包括零余量、固定 12%、上一版自适应、固定分类 6% / 18% 和分类自适应。

### 从仓库复跑分类实验

在 Linux 上从仓库根目录执行。需要 Python 3.11+、GNU patch、支持 C++23 的 g++ 和已构建的 ns-3.47 默认配置。构建脚本从 `NS3_HOME/build/include` 和 `NS3_HOME/build/lib` 读取头文件与动态库，未设置时使用相邻的 `../ns-3.47`。绘图需要 matplotlib 及中文字体。

```bash
python3 -m unittest discover -s tests -v
mkdir -p build
g++ -std=c++17 experiments/class_margin/test_decision.cc -o build/test-class
./build/test-class
bash experiments/class_margin/build.sh build/class-margin
python3 -m experiments.class_margin.check fixtures/radio build/class-margin results/class-repeat fixtures/adaptive --parity
```

最后一条命令只回放三组基线。完整实验需使用新的输出目录，可按机器资源调整并发数。

```bash
OUT=results/class-repeat
python3 -m experiments.class_margin.run --source fixtures/radio --binary build/class-margin --output "$OUT" --workers 4
python3 -m experiments.class_margin.check fixtures/radio build/class-margin "$OUT" fixtures/adaptive
python3 -m experiments.class_margin.stats "$OUT" fixtures/radio
python3 -m experiments.class_margin.plot "$OUT"
```

[实验配置](experiments/class_margin/run.py)包含固定负载 450 次、动态切换 240 次。达标率分母为全部生成请求。查看 `targets.csv`、`means.csv`、`paired.csv`、`seeds.csv` 和 `class-margin.png`。固定负载下分类自适应达标率为 78.043%，动态切换下为 73.259%。相对固定 12%，短任务达标率分别提高 0.471 和 0.516 个百分点，长任务分别下降 0.193 和 0.465 个百分点。动态实验有 7/8 个种子的总体达标率超过固定 12%，未达到每个种子都超过的目标。

### 代码与输入

- [移动链路](experiments/mobility)和[无线选档](experiments/rate)生成探测轨迹。[车辆回放](smecsim/vehicle.py)研究相同无线输入下的边缘策略差异。
- [闭环模拟器](experiments/closed/loop.cc)按请求模拟上传、边缘派发、执行和返回。[概率调度](experiments/probability)、[自适应余量](experiments/adaptive)及[分类余量](experiments/class_margin)各自在构建时将补丁应用于临时文件。
- [无线输入](fixtures/radio)保留宝安六条仿真路线、三种速度的 SUMO / Sionna 派生信道序列和原始校验清单。分类实验只用原速。可以直接复跑该实验，无需重新生成道路、射线或探测轨迹。
- [回归样本](fixtures/adaptive/tasks)包含上一版种子 170、路线 R1、负载 0.55 的三份压缩日志，每份 1,885 条请求，用于核对三组保留策略。其他批量日志在本地生成。

## 早期合成网络五组实验

| 组别 | 计算耗时估计 | 丢弃时的下行估计 |
|---|---|---|
| A | 同类请求历史中位数 | 点估计 |
| B | 当前可用核数 | 点估计 |
| C | 同类请求历史中位数 | 随积压调整 |
| D | 当前可用核数 | 低估计 |
| E | 当前可用核数 | 随积压调整 |

[仿真入口](smecsim/joint.py)使用开发种子 70–79 选择积压阈值，随后固定参数并使用 80–99 做独立测试。主场景为动态 2～4 核、同类计算量变异系数 30%。[统计脚本](smecsim/joint_stats.py)使用全部生成请求作为达标率分母，按种子做配对重采样。

## 复验早期合成网络实验

基础单元测试可直接执行 `python3 -m unittest discover -s tests -v`。完整实验使用 Linux、Python 3.11+、g++、Git 和 Python venv。请从项目根目录运行。下面的克隆命令用于首次获取 [SMEC edge-manager](https://github.com/smec-project/edge-manager/tree/09237685f2f350a5f06832aac4812b93b76235cb)，已有同一版本时跳过克隆。

```bash
mkdir -p ../smec-reproduction
git clone https://github.com/smec-project/edge-manager.git ../smec-reproduction/edge-manager-main
git -C ../smec-reproduction/edge-manager-main checkout --detach 09237685f2f350a5f06832aac4812b93b76235cb
python3 -m venv .venv
.venv/bin/python -m pip install numpy matplotlib
bash experiments/compute/build.sh .venv/smec-history.so
.venv/bin/python -m experiments.compute.check .venv/smec-history.so
.venv/bin/python -m experiments.compute.check_robust .venv/smec-history.so
.venv/bin/python -m experiments.compute.check_joint .venv/smec-history.so
.venv/bin/python -m smecsim.joint --library .venv/smec-history.so --output results/joint-repeat --workers 4
.venv/bin/python -m smecsim.joint_stats results/joint-repeat
.venv/bin/python experiments/compute/plot_joint.py results/joint-repeat
```

完整实验含 360 次开发运行和 10,800 次测试。重复执行请换用空的新路径。查看输出目录下的 `frozen.json`、`averages.csv`、`paired.csv` 与 `joint.png`。中文图表建议安装 Noto Sans CJK 字体。这一阶段跟踪两份回归测试依赖的合成数据，分别位于 `results/compute-us/runs.csv` 和 `results/compute-robust/runs.csv`。

## 早期实验

v0.2 独立评价与分支回放的入口是 `python3 -m smecsim.study`。以下章节记录早期 v0.1 的模型与运行方式，其固定工作量假设仅适用于这一版本。

课程研究原型 v0.1。Python 3.10+，仅使用标准库，无须 5G 设备、GPU、SimPy 或第三方包。

研究假设：同一份有误差的网络预测，用于加速与丢弃时，可能适合不同的风险偏好。我们检验这种分离是否改善全部到达任务的按时完成率，以及付出多少计算代价。**不预设方案优胜；不宣称提出了全新的不确定性调度大方向。**

## 快速运行

在本项目目录执行：

```bash
python3 -m unittest discover -s tests -v
python3 -m smecsim --output results/pilot
```

默认实验：4 种网络场景 × 3 个负载 × 5 个 seed × 7 个策略，共 420 次运行。任务生成持续 10 秒，之后排空全部任务。不覆盖已有结果目录。

```bash
# 极小的功能检查
python3 -m smecsim --duration 2 --seeds 0 1 --loads 0.85 --scenarios spike --output results/smoke

# 扩大独立测试集；应预先固定参数，不能据这些结果反复调参
python3 -m smecsim --duration 60 --seeds 20 21 22 23 24 25 26 27 28 29 --output results/holdout

# 改变反馈延迟、误差窗口或分位数，使用新目录保存
python3 -m smecsim --feedback-delay 50 --window 20 --quantiles 0.05 0.95 --output results/sensitivity
```

## 当前模型的范围

模拟链路为：客户端生成 → 上传后到达边缘 → EDF 队列 → 共享 CPU → 下行响应。任务的绝对截止时间从客户端生成时刻计算。

- 4 核服务器。普通模式占 1 核、速度为 1；加速模式占 2 核、速度为 1.6。因此加速缩短运行时间，却增加 25% 的核心总用量。
- 两类请求：短任务 100 ms SLO、36 core-ms 工作量、响应倍率 1；长任务 150 ms SLO、64 core-ms 工作量、响应倍率 1.4。类别概率为 60%/40%。
- 上传为正值高斯扰动；不模拟共享无线队列。**边缘在本模型中知道绝对截止时间、已耗上传时间和处理需求**，用于隔离未来下行预测问题。这比真实 SMEC 的可观测性更理想。
- 执行不抢占，执行开始时才选择普通/加速模式；不在运行中动态加核。没有 GPU 或真实 RAN 调度。
- stable 为稳定基线；spike 为短暂高时延窗口；congestion 为逐步持续恶化；switch 为有持续性的好/坏两态切换。这些是合成测试环境，不是商用轨迹。
- 网络轨迹由时间和 seed 决定，不受策略或随机数调用次数影响。所有策略共享同一轨迹和输入任务。

## 预测器与因果性

独立探测每 50 ms 生成一个归一化下行时延观测，默认延迟 20 ms 才反馈。它是一个抽象计时信道，不是 SMEC 完整的 probe/ACK 实现。任务开始前有 2 秒网络探测预热。

点预测为最近 10 个已收到观测的中位数。每个探测记录**发送当时的预测值**；收到反馈后，才把“观测减当时预测”的误差加入最近 40 个残差的窗口。低/高估计为当前点预测加历史残差的 10%/90% 分位数。

策略查询只返回 `available_ms <= now` 的快照。没有反馈的未来样本不可使用。探测独立于任务是否完成，避免因不同丢弃策略产生不同的完成者样本。

这些是经验估计，不是严格上下界。它们针对探测的当前网络状态，任务真正下载还发生在计算完成之后，因此突变下可能失准，必须报告覆盖率。

## 对照策略

| 名称 | 加速判断所用网络估计 | 提前丢弃所用估计 |
|---|---|---|
| EDF | 不加速 | 不提前丢弃，仅清理已过期任务 |
| Point-Point | 点预测 | 点预测 |
| High-Point | 高分位估计 | 点预测 |
| Point-Low | 点预测 | 低分位估计 |
| High-High | 高分位估计 | 高分位估计 |
| High-Low | 高分位估计 | 低分位估计（待验证方案） |
| High-NoDrop | 高分位估计 | 不提前丢弃 |

共同规则：任务排队和执行顺序均为 EDF；有两个空闲核心且普通模式松弛量低于该任务 SLO 的 10% 时才加速。松弛量＝绝对截止时间－当前时刻－预计下行－普通处理时间。

提前丢弃只在已有任务执行或存在排队竞争时启用：当前时刻＋最快处理估计＋丢弃依据的网络估计 > 截止时间，则丢弃。所有可丢弃策略都使用相同的最快处理估计，避免把算力模型的修改冒充不确定性策略收益。该估计假定可获得两个核心、忽略等待，**不是不可完成的证明**。

Point-Point 是受 SMEC 启发的简化基线，**不是原版 SMEC**。高分位和低分位可能都受偏差影响，也不必把点预测夹在中间。

## 输出

- `manifest.json`：配置、seed、Python 版本、源码 SHA-256，供复现。
- `runs.csv`：每次运行的完整指标。
- `summary.csv`：跨 seed 的均值和达标率 bootstrap 区间。
- `paired_comparisons.csv`：High-Low 相对各基线的同 seed 配对差值。
- `probe_history.csv`：首个 seed 在所有网络场景中的探测预测及反馈时序。
- `task_trace.csv`：首个场景/负载/seed 的各策略逐任务日志，包含决策预算与最终结果。
- `REPORT.md`：中文结果报告，自动同时显示最好和最差的观测差值。

所有 CSV 为带 BOM 的 UTF-8，可直接在常见表格软件中打开。

## 评价口径

主指标 `on_time_rate = 按时收到响应数 / 全部生成任务数`。上传中、队列中或提前丢弃的任务不会从分母移除；本实现最终排空全部任务。

`wasted_core_fraction` 是执行后仍超时的任务消耗核心时间 / 全部已执行任务核心时间。丢弃为零计算，不应把这一个指标单独作为优胜依据。

`locally_rescuable_drop` 是评估器使用真实未来网络做的局部反事实：若该任务在丢弃时用当时空闲的 1 或 2 核立即执行，是否可按时完成。真实时延只用于诊断，不回馈策略。挽救它可能影响其他任务，因此不能把它解释为全局“误杀”数量。

分别报告短/长任务达标率，防止策略牺牲某类任务掩盖在总平均中。区间覆盖率仅针对已执行任务，存在选择偏差。跨 seed 的配对区间属于探索性统计，不是通过大量参数比较筛选后的显著性证明。

## 建议的研究推进

1. 先检查机制：High-High 是否比 High-Point 多丢弃、是否牺牲达标率；High-Low 能否改善且不付出过大失败计算代价。
2. 看消融：High-Point、Point-Low 是否已经达到同样效果；与 High-NoDrop 比，丢弃是否真的必要。
3. 固定规则后扩展种子、时长，逐项扫网络突变强度、反馈滞后、负载、分位数与窗口长度；保留稳定与持续过载的负结果。
4. 使用独立调参集与最终评估集；后续优先引入真实网络轨迹，再讨论车辆移动仿真。不要在第一版同时引入 GPU、任务卸载位置选择和 RAN 调度。

课程贡献建议表述：**在受控的边缘请求模型中，分析统一风险估计用于加速与丢弃的冲突，提出分离规则，并通过消融实验识别其收益与失效边界。**

## 资料

- [SMEC，NSDI 2026 定稿](https://arxiv.org/html/2601.19162v2)：§5.2 剩余预算、§5.3 调度与早丢弃、§7.6 组件实验、§8 局限。
- [SMEC 官方代码](https://github.com/smec-project)：本项目独立实现简化模型，未复制其系统实现。
- [Uncertainty-aware online deadline-constrained scheduling, 2024](https://www.sciencedirect.com/science/article/pii/S0360835224005710)：不确定性调度与丢弃机制已有研究，创新范围需进一步查新。
