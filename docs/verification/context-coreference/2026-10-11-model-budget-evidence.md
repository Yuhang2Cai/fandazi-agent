# 候选解析模型预算核查

2026-10-11 核查 [阿里云 Qwen-Plus 官方模型页](https://www.alibabacloud.com/help/en/model-studio/qwen-plus)，页面更新日期 2026-09-28：当前别名等同 `qwen-plus-2025-12-01`，上下文窗口 1,000,000，最大普通输入 997,952，最大输出 32,768。评测固定快照名称，不修改已有分类模型配置。

仅在隔离合成评测启用此 profile：输出 2,048，瞬时材料 4,096，安全余量 4,096，模板余量 1,024。请求通过直接兼容 HTTP 发送，完整 model/messages/max_tokens/temperature/response_format/enable_thinking 字段都先按 UTF-8 字节核算，没有 SDK 隐藏的附加提示或重试。字节计量作为保守估算，并不声称等于真实 tokenizer；每例保存实际 prompt/completion tokens，核对实际输入未超过字节上界加模板预留。超预算或无法验证的部署不得复用此配置。

校准/留出在线观测结果随后写入统一实验记录。当前核查不证明其他调用入口（尤其 decision-model-preview 的 state/questions 包装）窗口已核实，也不自动开启生产注入、模型绑定或新增真实用户留存。
