# 端侧意图识别可行性调查

日期：2026-10-06。用户问题：分享的“淘宝抓出了大模型”笔记是否说明项目可以用端侧模型做意图识别。状态：资料调查与工程判断，没有下载模型、运行分类实验或修改生产路由。

## 已核实与未核实

提供的[小红书分享链接](https://xhslink.cn/o/1TtL5QeFLcm)经网页工具无法访问，普通公开 HTTP 请求最终跳转登录页；未读取笔记正文、作者截图或模型文件。因此不能核实所述模型名称、参数规模、用途、是否被调用，也不能归因淘宝发热。

阿里官方 [MNN 项目](https://github.com/alibaba/MNN)说明其推理引擎用于淘宝等多款 App，覆盖多种端侧机器学习场景，并提供移动端 LLM 运行能力。[Walle 原始论文](https://www.usenix.org/conference/osdi22/presentation/lv)说明阿里已生产使用端云协同机器学习系统。这些证明端侧模型部署有实际基础，不证明淘宝当前某功能使用某个大模型进行意图识别，也不证明该模型导致具体设备发热。

发现模型文件只能证明它存在；要证明发热因果，需要在固定设备、版本、输入、网络和温度条件下，比较模型启用/禁用，记录实际调用、处理器负载、能耗与温度。推理引擎的存在不等于所有功能均使用 LLM。

## 可行性结论与模型选择

意图识别能够在端侧运行，不要求先部署通用生成式大模型。Google 提供 Android BERT 文本分类接口，输入文本并输出类别与分数，可接入符合契约的自定义模型。[BERT 文本分类官方接口](https://ai.google.dev/edge/litert/libraries/task_library/bert_nl_classifier?hl=zh-CN)。该接口的存在不能替代本项目中文数据训练与验证，现成情感分类权重也不能直接当业务意图分类器。

本项目建议优先比较以下候选，这属于工程建议，尚无本项目设备性能或准确率实测：

| 候选 | 适合任务 | 关键限制 |
|---|---|---|
| 轻量中文编码器 + 分类头 | 固定意图标签，另设复合请求判断输出 | 需要标注和训练；未知意图与依赖上下文的输入必须拒识或回退 |
| 文本向量 + 训练分类头 | 用语义表示区分类别，便于复用已有向量模型 | 相似度不是校准置信度；不能仅取最近模板就终结业务路由 |
| 量化小型生成模型 | 更复杂的语境或结构化分类输出 | 模型加载、内存、推理和持续能耗需真机测；JSON 合法不等于判断正确 |

Qwen 官方说明其 Embedding 系列支持文本分类等任务，提供不同模型规模；它证明语义表示模型可参与分类，不代表已有适合本项目意图的标签头或设备资源保证。[Qwen3 Embedding 官方资料](https://github.com/QwenLM/Qwen3-Embedding)。部署运行时可评估 MNN 或 ONNX Runtime；转换后必须复核 tokenizer、算子、量化误差和目标 ABI，而不是只检查模型能加载。[ONNX Runtime 移动部署](https://onnxruntime.ai/docs/tutorials/mobile/)。本轮不固定具体模型或依赖版本。

## 与当前项目的衔接

现有规格要求“人工审核本地整句规则 → decision-model-preview → 重型模型兜底 → out_of_scope”，第二层同时判断 `intent` 与 `is_composite`。本调查不调整该顺序，也不把语义相似度或模型预测混入本地确定性规则。

首个试验宜采用 Android 端侧影子分类：用户显式发送后计算候选标签与复合标记，真正业务路由仍执行既有服务端链路。不可每次输入一个字就全量运行大模型，不后台持续推理；取消、离页、模型异常或资源不足时及时释放/降级。

评测通过后，才讨论是否以端侧模型承担第二层的部分职责及如何调整权威协议。移动客户端输出可被篡改，端侧高分不是业务授权；创建订单、支付、退款等仍由后端校验本人资源、当前状态和明确确认。依赖聊天历史、业务页面选择或指代消解的分类必须使用一致且受约束的上下文，不能只给端侧一句话却与服务端含完整上下文结果直接比较。

## 后续实验条件

冻结同一独立测试集，按真实意图区分正例、反例、否定、错别字、复合请求、上下文指代和 out_of_scope。训练集与测试集按语义来源隔离，避免审核模板变体泄漏。重点报告 macro-F1、各意图召回、复合漏判、out_of_scope 误接纳率、高置信度错误率、覆盖率与回退率；阈值通过验证集校准，不直接使用任意 0.9 或模型口头给出的分数。

固定低/中/高档 arm64 真机、模型/量化/运行时版本与线程条件，分别测冷启动和暖推理 P50/P95、模型磁盘大小、进程峰值内存、能耗、持续温升、前台卡顿及量化前后准确率；与同输入的云端分类比较完整链路耗时。异常、无上下文、低置信度、模型损坏和设备不支持均应回退，不直接认定 out_of_scope。

本轮没有实际实验，因此没有准确率、耗时或发热收益结论。实际意图实验开始后按项目规范记录在 `docs/experiments/intent-routing-experiments.md`，明确版本、数据规模、控制变量和命令。本资料调查不记作已完成在线测量，不复用现有 ASR 的验收或模型许可结论。

## 资料核查范围

前置根仓提交 `530546f8867309bc47477440fae2b6760a61bb90`；核对当前架构文档、意图规格及实验记录。此次仅新增本文；生产源码、规格、规则、阈值、设备和服务均不变。链接正文可访问性与本项目推理能力分开报告，正式路由仍按现有规格执行。

## 延伸阅读：端侧部署博客

按阿里文章展开的模型选择、下载、导出、Android JNI 接入与分类边界，见 [MNN + Qwen 使用指南](2026-10-06-mnn-qwen-android-guide.md)。指南已核对官方接口，示例未运行，不代表端侧接入完成。

2026-10-06按用户要求检索并打开下列文章，发布日期按文章正文记录。此追加仅整理阅读资料，未执行文章中的安装、下载、转换、模型推理或性能实验。内容摘要用于选择阅读顺序，不把作者设备上的数据当作本项目实测。

| 顺序 | 文章 / 日期 | 来源类型与阅读重点 | 对当前项目的参考价值 |
|---|---|---|---|
| 1 | [MNN × Qwen 实战：离线运行大模型的正确姿势](https://developer.aliyun.com/article/1688650)，2025-11-13 | 中文，阿里云社区刊载的端侧 AI 创新挑战赛教程；包括引擎编译、模型转换/量化、Android 核心库与 App 构建 | 最适合先理解模型到手机 App 的完整链路；页面属于社区贡献，不把阿里云域名本身当作官方 API 保证，命令与当前 MNN 源码核对 |
| 2 | [LiteRT: The Universal Framework for On-Device AI](https://developers.googleblog.com/litert-the-universal-framework-for-on-device-ai/)，2026-01-28 | Google 官方博客，介绍转换、CPU/GPU/NPU、AOT/JIT 与回退 | 了解统一运行时如何组织跨芯片适配；涉及 Google Play 分发的路径需结合国内目标设备判断 |
| 3 | [LLM Inference on Edge: A Fun and Easy Guide to run LLMs via React Native on your Phone!](https://huggingface.co/blog/llm-inference-on-edge)，2025-03-07 | Hugging Face 博客原始应用教程，包含模型选择、GGUF 量化、环境和手机 Demo | 可参考模型下载与加载、资源管理和本地生成；示例采用 React Native，当前 Kotlin/XML 项目不直接迁移整套 UI |
| 4 | [Building real-world on-device AI with LiteRT and NPU](https://developers.googleblog.com/en/building-real-world-on-device-ai-with-litert-and-npu/)，2026-04-23 | Google 官方博客，讨论 NPU 生产案例、热管理/电池/帧率、AOT/JIT 与设备覆盖验证 | 对“是否要适配不同设备”有直接参考价值；供应商案例性能不代表分类模型收益 |
| 5 | [Accelerating on-device AI: A look at Arm and Google AI Edge optimization](https://developers.googleblog.com/en/accelerating-on-device-ai-a-look-at-arm-and-google-ai-edge-optimization/)，2026-05-14 | Google 与 Arm 工程人员撰文，讲模型导出、FP16/INT8、XNNPACK/KleidiAI 和 CPU 基准 | 用于理解 CPU 推理也能优化，以及为何单线程/多线程和实际硬件应分别测试；音频模型案例不等于意图识别案例 |

更直接对应意图分类的补充资料是[BERT 自然语言分类器教程](https://ai.google.dev/edge/litert/libraries/task_library/bert_nl_classifier?hl=zh-CN)，它是官方技术文档，不是博客。配合[ONNX Runtime 移动部署说明](https://onnxruntime.ai/docs/tutorials/mobile/)阅读模型体积、CPU 基线、加速后端与实测指标，比只看聊天生成 Demo 更接近固定业务标签的部署问题。

工程阅读建议：先读第1篇理解 Android 部署链路，再读 BERT 分类教程确定任务接口，最后读第2/4/5篇处理运行时和设备性能。本文中的这个顺序是针对当前项目的判断，不代表框架已经选定或端侧替换已获验收。
