# GitHub 上的 Jev 类开源决策模型清单

核对日期：2026-10-06。目标是寻找可获得源码和模型文件的 Jev 类决策模型，供当前中文 Android 意图识别方案选择。本文是资料调查，不是模型安装、转换或性能实验。

## 1. 已找到公开模型文件的项目

下表每个 GitHub 链接都是作者仓库，不使用聚合站作为能力依据。权重入口来自作者说明，并通过公开仓库元数据或 Release 资产列表核对存在；没有下载和执行权重。参数量按作者命名或说明记录，不等于磁盘体积和设备内存。

| 项目与源码 | 模型规模 / 结构 | 权重入口 | 本地使用及当前项目判断 |
|---|---|---|---|
| [Kev — jaredpalmer/kev](https://github.com/jaredpalmer/kev) | 当前 0.8B、4B、9B、27B；Qwen 系列骨干加决策机制 | [Kev-0.8B](https://huggingface.co/jaredpalmer/kev-0.8b)，其他规模见仓库 | 有训练、评测和 Jev 兼容服务端；0.8B 是小模型候选，中文和 Android 仍须验证 |
| [NanoJev — TianyuCodings/NanoJev](https://github.com/TianyuCodings/NanoJev) | Qwen3-0.6B 加 Choice/Boolean/Score 决策头 | [C-Tianyu/NanoJev](https://huggingface.co/C-Tianyu/NanoJev) | 发布模型、数据和训练管线；当前公开模型主要覆盖 Maze、Snake、ViZDoom，不能当已训练好的中文团购分类器 |
| [Laya — NandhaKishorM/laya](https://github.com/NandhaKishorM/laya) | 多语言 322M，英文 421M；编码器加决策头 | [Laya Multilingual](https://huggingface.co/convaiinnovations/laya-multilingual) | 有本地推理、ONNX 路径和 Jev 兼容服务；中文优先考虑多语言版本 |
| [decider — Mapika/decider](https://github.com/Mapika/decider) | 0.8B、2B、4B 等，基于 Qwen3.5 的单次前向决策 | [decider-0.8b](https://huggingface.co/Mapika/decider-0.8b)，其他版本见源码 | 有训练与推理实现、结构化服务和部分 GGUF 产物；小版本可作为对照 |
| [OpenDecider — manjunathshiva/opendecider](https://github.com/manjunathshiva/opendecider) | nano 约 400M 编码器；small 4B 等 | [opendecider-nano](https://huggingface.co/manjunathshiva/opendecider-nano) | 有 CPU/GPU 本地推理和 Jev 兼容服务，部分较大版本支持 GGUF；中文能力和移动部署未在本项目验证 |
| [jevos — feder-cr/jev](https://github.com/feder-cr/jev) | 当前发布 jevos-v4；参数规模不在此推断 | [jevos-v4 Release](https://github.com/feder-cr/jev/releases/tag/jevos-v4) | 提供 Windows/Linux/macOS 桌面运行包、OpenVINO INT8 模型及 GGUF；适合电脑端先验证，桌面产物不等于 Android 产物 |
| [OpenJev-4B — ejhshen/OpenJev](https://github.com/ejhshen/OpenJev) | Qwen3.5-4B 文本骨干，加选项交互器和决策头 | [shenjunhao/OpenJev-4B](https://huggingface.co/shenjunhao/OpenJev-4B) | 发布权重、训练和专用推理运行时；作为较大模型对照，不优先作为手机基线 |
| [Jeff 1 — Gestalt-Lab/jeff](https://github.com/Gestalt-Lab/jeff) | Qwen3-4B-Instruct-2507 的 LoRA 适配器，加候选标签概率读取 | [GestaltLabs/Jeff-1](https://huggingface.co/GestaltLabs/Jeff-1) | 有本地客户端、HTTP 服务及训练教程；需基础模型，适配器文件大小不代表整体模型大小 |

以上均为第三方独立项目，不是 TypeSafe 官方 Jev 权重。Jev 兼容接口只说明请求/响应形态的目标，不保证判断、概率、置信度和阈值可以互换。

## 2. 对当前中文意图识别的选择建议

这是针对当前任务的判断，不是已测排名：

1. **Laya Multilingual**：先作为中文专用决策模型候选，与当前 TypeSafe 第二层和 Qwen3-0.6B 用相同数据比较。
2. **Kev-0.8B、decider-0.8b**：作为小型 Qwen 决策路线对照，检查中文业务边界、复合意图和误接率；不能仅凭基础模型的中文能力认定决策微调后仍然达标。
3. **NanoJev**：优先用于学习小骨干加决策头、动态候选和训练管线；若选它做业务分类，需要实际验证或领域训练，游戏结果不作为团购任务证据。
4. **OpenDecider nano、jevos**：用于本地部署和协议适配对照，先确认中文质量；jevos 有现成 Windows 运行包，比较适合 D 盘电脑端试验。
5. **OpenJev-4B、Jeff 1**：设备资源充足时加入质量对照，先在电脑验证。

Laya 主模型卡明确说明基础模型零样本能力、英文版本的语言边界和过度自信限制；中文选多语言版本，概率也需在自己的数据上检查。[Laya 模型卡限制](https://huggingface.co/convaiinnovations/laya#honest-limits)。本轮不采用作者跨硬件、跨数据集的公开指标对项目进行排名。

Kev 作者将 0.6B 的旧 Qwen3 系列保留为历史版本，当前系列优先列出 0.8B/4B/9B/27B。第三方列表中的“0.6B ONNX”等描述不能直接当作当前 Kev 主线已经支持该部署方式；实际核对的 README 没有以 ONNX 作为该主线安装路线。依据：[Kev 作者说明](https://github.com/jaredpalmer/kev)。

## 3. 同名项目和接口包装：不能当成发布了新模型

| 仓库 | 核对结论 |
|---|---|
| [lookski/openjev](https://github.com/lookski/openjev) | 可把现有开放 LLM 的答案位置 logits 转成 Jev 风格概率，属于推理机制/接口实现，不是另有已训练 Jev 权重；原始 softmax 不自动等于领域校准概率 |
| [overfit-lab/OpenJev](https://github.com/overfit-lab/OpenJev) | 本轮 README 明确说正式训练的 OpenJev 模型尚未发布；有计划、数据管线和实现，不能列入已发布模型清单 |
| [qualixar/jev-decision-layer](https://github.com/qualixar/jev-decision-layer) | 开源集成层，调用官方 Jev 或本地 Laya；README 明确不包含 Jev/Laya 权重 |

注意 `ejhshen/OpenJev`、`overfit-lab/OpenJev`、`lookski/openjev` 是不同作者的不同项目，不能因为名字相同合并它们的权重、成熟度和能力。本文 Jeff 指 `Gestalt-Lab/jeff`，也不能与榜单上其他作者同名项目混用。

## 4. 公开模型文件与许可的实际核对

本轮调用 Hugging Face 公开元数据 API，取得文件名、固定 revision 和模型卡许可，没有下载文件内容：

| 模型 | 实际看到的权重文件示例 | 模型 revision | 模型卡许可元数据 |
|---|---|---|---|
| jaredpalmer/kev-0.8b | adapter_model.safetensors、head.pt | `bf75a6a8848ea6960ff2ed108d9ed44c2941174f` | Apache-2.0 |
| C-Tianyu/NanoJev | best.safetensors 及历史/变体目录 | `047b927b30882a1138fc504821b82ac145a4b81a` | 未提供 license 字段；说明写源码 MIT，基础模型保留上游许可 |
| convaiinnovations/laya-multilingual | model.safetensors | `1720e3e3357cfe1e281542e223f8273b0890ca34` | Apache-2.0 |
| Mapika/decider-0.8b | model.safetensors | `a0a01d6f8135298f400a8c856b355793012ae971` | Apache-2.0 |
| manjunathshiva/opendecider-nano | model.safetensors、head.safetensors | `10c4b349f63d28186a46eacb6478cfce29c488e8` | Apache-2.0 |
| shenjunhao/OpenJev-4B | backbone 分片、decision_head.safetensors | `7236cd173fd47019511336bd0491d575d2ae1ac3` | MIT |
| GestaltLabs/Jeff-1 | adapter_model.safetensors | `6071dda782e1e45873f9f1ac001d7d7d47582ed3` | Apache-2.0 |

NanoJev 当前模型卡将根目录描述为统一游戏版本，并提供 `unified-games-v1`；本轮不沿用旧示例里“根目录总是初始化模型”的假设。其模型文件、源码和基座许可按实际模型包分别核对，不能从 GitHub 代码 MIT 推断整个权重包都只适用 MIT。依据：[NanoJev 当前模型卡](https://huggingface.co/C-Tianyu/NanoJev)。

jevos 的 `jevos-v4` Release 资产实际包含 `jevos-v4-openvino-int8.zip`、`jevos-v4-q4_k_m.gguf`、`jevos-v4-q8_0.gguf` 和 `SHA256SUMS.txt`，以及三个桌面平台运行包。本轮没有下载这些资产，不能给出文件完整性和运行通过结论。依据：[对应 Release](https://github.com/feder-cr/jev/releases/tag/jevos-v4)。

代码许可证方面，Kev、Laya、decider、Jeff 为 Apache-2.0，NanoJev、jevos、ejhshen/OpenJev 为 MIT；OpenDecider 的 GitHub API 返回 NOASSERTION，本轮进一步读取固定版本 LICENSE 正文，确认为 Apache License 2.0。模型、基座及数据许可仍按各自产物记录，不把代码许可替代所有依赖许可。

## 5. Android / MNN 部署判断

这些项目的电脑端 Python、CUDA、MLX 或 OpenVINO 路线不自动成为 Android 实现。当前核对的资料不足以将上表任一项目写成“本项目 MNN Android 已接入、已验收”。

采用有自定义决策头的模型时，需完整迁移：分词与模板 → 输入张量和候选项编码 → 骨干及决策头 → softmax/温度等后处理 → 业务枚举。不能只转换 Qwen 骨干，再丢掉决策头，却仍称为部署了原决策模型。

建议先做原生参考实现与固定 12 类数据的对照，再验证 ONNX/其他导出与原生的标签、概率一致性，最后在固定真机测加载、总延迟、内存和持续负载。MNN 通用模型转换与 MNN-LLM 的生成接口是不同接入面，不能直接套 [Qwen 使用指南](2026-10-06-mnn-qwen-android-guide.md)中的生成式导出命令。

项目正式路由、精确规则和阈值保持现状。后续实验实际运行后记录在 `docs/experiments/intent-routing-experiments.md`；本轮只是来源调查，没有在线测量结果。

## 6. 来源固定与交付检查

前置提交：`a24b75e0e25dbcde3ba323e091cc844bced79a52`。本任务仅新增本文及使用指南中的链接；保留已有 AGENTS、UI 规格、Chroma 数据库改动和未跟踪资料。未安装依赖、未调用收费推理、未下载权重、未改变设备或服务。

以下提交是本轮实际读取 README 的固定源码版本，区别于随时变化的默认分支：

源码与模型元数据分别固定；这不证明它们已经配套运行，后续实施必须选择匹配版本并实际核对。

| 仓库 | commit |
|---|---|
| jaredpalmer/kev | `5e42a7a03f28134853dd3ff77461457e921e5ec1` |
| TianyuCodings/NanoJev | `76fdfc9ecdca45a9bcef17991a07d3041a87685a` |
| NandhaKishorM/laya | `a4a8921afebfd852bba0000475cfb6ab737a124c` |
| Mapika/decider | `45024082b7d4bb667bf9140b7a7c073d3b483f6b` |
| manjunathshiva/opendecider | `b830ea46961105da8c30e30a5f11ccce211bbf43` |
| feder-cr/jev | `4b34eebf31c03709e13964f1d4c0d43ff30ed88e` |
| ejhshen/OpenJev | `e279c44829370cbdc5c48784a912f38ffd73df60` |
| Gestalt-Lab/jeff | `14ee67e2814a19ebd0a67f508ac1b0f424ba1ebc` |
| lookski/openjev | `49eb1382c88024e0f2550005264c13847d6ec167` |
| overfit-lab/OpenJev | `86dbc935c498448ee0b49bef0efa4b7d040c8397` |
| qualixar/jev-decision-layer | `9356cd1aac3c5ee3f3594aee27fe248e534c56c0` |

本地安全证据位于 D 盘忽略目录 `.runtime/jev-research/`：GitHub 来源清单与 README 哈希、Hugging Face 文件元数据、jevos Release 资产清单。资料脚本退出码为 0；文档检查覆盖相对链接、模型入口、提交范围和差异格式。未运行模型或构建产品，因此不报告分类准确率、手机可运行性和性能通过。
