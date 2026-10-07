# 饭搭子独立团购Agent服务

当前交付入口是`service.app:create_app`：三层意图、复合DAG、真实Spring V1工具、授权长期记忆和NDJSON。启动使用`python -m uvicorn service.app:create_app --factory --host 127.0.0.1 --port 8091`，健康`/internal/v1/health`明确标识group-buying-agent与入口/版本。模型和独立dianping_intent库凭据保存在忽略.env或环境，不能提交。

Android只访问Spring，Agent不调用旧地址/购物车/配送工具，也不回退手机项目的agent-service。ASR和核销延期；普通业务在Agent停机时仍由Spring提供。验证使用`python -m pytest tests -q`；意图/记忆实测记录见docs/experiments/intent-routing-experiments.md。

Task12提供独立Docker镜像和[可插拔评测入口](evaluation/README.md)。千级规则未获真人审批时，生产保持影子匹配并进入模型；不能把离线规则测试通过当成上线批准。双库/Chroma/Spring集成Compose及设备全链运行器在手机仓，说明为`docs/integration-deployment.md`；部署仅读取进程环境中的私有配置。

以下CQ_toC_demo/Supervisor内容保留为历史参考，不是当前服务的默认启动或发布架构。

# CQ_toC_demo 智能客服协作系统（历史）

本项目是一个基于 [LangGraph](https://github.com/langchain-ai/langgraph) 构建的高级多 Agent 协作系统，专为处理复杂的 C 端用户查询设计。采用 **Supervisor Pattern (主从架构)**，实现了意图识别、长对话管理及多领域专家 Agent 的协同工作。

## 🚀 项目架构

系统由 **Main Graph (主图)** 和 **Sub Graph (子图)** 嵌套组合而成：

### 1. 主工作流 (Main Graph) - [graph/main_graph.py](graph/main_graph.py)
作为系统的入口，负责全局调度：
- **`summary_node`**: 基于 [SummaryNode.py](node/base_node/SummaryNode.py) 维护历史对话摘要，解决长对话 Context 窗口限制。
- **`router_node`**: 通过 [intentRouterNode.py](node/base_node/intentRouterNode.py) 执行三层细粒度意图识别，分发至 `ChatNode`、`FixedResponseNode` 或 `sub_graph`。

### 2. 业务协作层 (Sub Graph) - [graph/sub_graph.py](graph/sub_graph.py)
采用 Supervisor 模式，由 `MainAgentNode` 统一调度：
- **`MainAgentNode`**: [MainAgentNode.py](node/base_node/sub_node/MainAgentNode.py) 核心决策大脑，根据上下文分发任务给子 Agent。
- **专业领域 Agent**:
    - `order_agent`: 订单查询、售后处理及物流跟踪。
    - `menu_agent`: 产品价目表、菜谱及服务项详情。
    - `RAG_agent`: 基于向量数据库的专业知识检索。
- **执行闭环**: 子 Agent 执行完后回到 `MainAgentNode` 进行下一步决策，直至输出 `FINISH`。

## 📁 目录结构说明 (重构后)

```text
CQ_toC_demo/
├── graph/                  # 图编排定义
│   ├── main_graph.py       # 主系统入口图
│   └── sub_graph.py        # 业务 Agent 协作子图
├── node/                   # 核心逻辑节点 (按功能拆分)
│   ├── agent/              # 智能体逻辑实现
│   │   ├── sub_agent/      # 订单、菜单、RAG 独立 Agent
│   │   ├── rag/            # RAG 服务、向量存储与检索逻辑 (Parent-Child 架构)
│   │   ├── tools/          # Agent 调用的 API 与内置工具集
│   │   └── data/           # 原始知识库文档 (.md)
│   ├── base_node/          # LangGraph 流程控制基础节点
│   │   └── sub_node/       # 业务相关的具体节点实现 (如 MainAgentNode)
│   ├── llm/                # LLM 模型实例化配置与工厂类
│   └── prompts/            # 各节点的结构化 Prompt 模板管理
├── states/                 # 状态管理
│   └── QueryState.py       # 统一的 TypedDict 状态定义
├── config/                 # 外部配置文件 (chroma.yml 等)
├── utils/                  # 通用工具类 (日志、路径、配置加载、MD5 校验)
└── logs/                   # 系统运行日志输出
```

## ✨ 技术亮点

- **模块化架构**: 重构后的目录将模型、提示词、工具、节点完全分离，极大提升了系统的可维护性。
- **Parent-Child Retriever**: [vector_store.py](node/agent/rag/vector_store.py) 实现了基于 Redis 存储父文档、Chroma 存储子块的高级检索策略。
- **两级意图识别**: 结合 `router_node` 与 `MainAgentNode` 的分层决策，确保业务逻辑精准路由。
- **记忆持久化**: 完全集成 LangGraph 的 `MemorySaver` 机制，支持 Thread 隔离的会话持久化。
- **流式输出**: 支持自定义 Token 流式回调（`agent_token`），提升前端交互体验。

## 🛠️ 快速开始

### 1. 环境配置
1. 安装依赖：
   ```bash
   pip install langgraph langchain_core langchain_openai langchain_chroma redis pyyaml
   ```
2. 配置环境变量：在根目录创建 `.env` 文件。

### 2. 知识库初始化
将 `.md` 文档放入 `node/agent/data/` 目录，并运行向量库初始化脚本：
```bash
python node/agent/rag/vector_store.py
```

### 3. 启动对话
运行主程序：
```bash
python graph/main_graph.py
```

## 📝 状态流转协议

系统使用 [states/QueryState.py](states/QueryState.py) 定义的 `QueryState` 进行通信：
- `messages`: 存储对话历史。
- `current_intent`: 当前意图标识位。
- `next_node`: 下一步执行节点决策。
# CQ_toC_demo 智能客服协作系统

本项目是一个基于 [LangGraph](https://github.com/langchain-ai/langgraph) 构建的高级多 Agent 协作系统，专为处理复杂的 C 端用户查询设计。采用 **Supervisor Pattern (主从架构)**，实现了意图识别、长对话管理及多领域专业 Agent 的协同工作。

## 🚀 项目架构

系统由 **Main Graph (主图)** 和 **Sub Graph (子图)** 嵌套组合而成：

### 1. 主工作流 (Main Graph) - [graph/main_graph.py](graph/main_graph.py)
作为系统的入口，负责全局调度：
- **`summary_node`**: 基于 [SummaryNode.py](node/base_node/SummaryNode.py) 维护历史对话摘要，解决长对话 Context 窗口限制。
- **`router_node`**: 通过 [routerNode.py](node/base_node/routerNode.py) 执行意图识别，分发至：
    - `ChatNode`: 处理通用闲聊与日常交互。
    - `FixedResponseNode`: 提供高频问题的标准化固定回答。
    - `sub_graph`: 处理需要专业领域知识的复杂业务请求。

### 2. 业务协作层 (Sub Graph) - [graph/sub_graph.py](graph/sub_graph.py)
采用 Supervisor 模式，由 `main_agent_node` 统一调度：
- **`main_agent_node`**: 核心决策大脑，根据上下文分发任务给子 Agent。
- **专业领域 Agent**:
    - `sub_order_node`: 订单查询、售后处理及物流跟踪。
    - `sub_menu_node`: 产品价目表、菜谱及服务项详情。
    - `sub_rag_node`: 基于向量数据库的专业知识检索。
- **执行闭环**: 子 Agent 执行完后回到 `main_agent_node` 进行下一步决策，直至输出 `FINISH`。

## 📁 目录结构说明

```text
CQ_toC_demo/
├── graph/                  # 图编排定义
│   ├── main_graph.py       # 主系统入口图
│   └── sub_graph.py        # 业务 Agent 协作子图
├── node/                   # 逻辑节点实现
│   ├── agent/              # Agent 实现逻辑
│   │   ├── main_agent.py   # 子图主管 Agent
│   │   └── sub_agent/      # 订单、菜单、RAG 独立 Agent
│   ├── llm/                # LLM 模型实例化配置
│   ├── prompts/            # 各节点的 Prompt 模版管理
│   ├── tools/              # 工具集 (API 调用、RAG 检索、MCP 协议)
│   └── ...                 # 各类 functional nodes (Chat, Summary, Router)
├── states/                 # 状态管理
│   └── QueryState.py       # 统一的 TypedDict 状态定义
├── utils/                  # 通用工具
│   ├── envUtils.py         # 环境变量加载
│   ├── logger_handler.py   # 结构化日志记录
│   └── path_tool.py        # 跨平台路径处理
└── logs/                   # 运行日志输出
```

## ✨ 技术亮点

- **Parent-Child Retriever**: [vector_store.py](node/agent/rag/vector_store.py) 实现了基于 Redis 存储父文档、Chroma 存储子块的高级检索策略。
- **三层意图识别**: 依次使用本地高精度规则、决策模型和原重型模型，并在最后统一兜底为 `out_of_scope`。
- **记忆持久化**: 完全集成 LangGraph 的 `MemorySaver` 机制，支持 Thread 隔离的会话持久化。
- **流式输出**: 支持自定义 Token 流式回调（`agent_token`），提升前端交互体验。

## 🛠️ 快速开始

### 1. 环境配置
1. 安装依赖：
   ```bash
   pip install langgraph langchain_core langchain_openai langchain_chroma redis
   ```
2. 配置环境变量：在根目录创建 `.env` 文件。

### 2. 启动对话
运行主程序：
```bash
python graph/main_graph.py
```

## 📝 状态流转协议

系统使用 [states/QueryState.py](states/QueryState.py) 定义的 `QueryState` 进行通信：
- `messages`: 存储对话历史。
- `current_intent`: 当前意图标识位。
- `next_node`: 下一步执行节点决策。

## 🎯 细粒度意图识别

系统使用 12 类统一意图：`greeting`、`chitchat`、`restaurant_recommendation`、`dish_recommendation`、`restaurant_info`、`review_query`、`order`、`coupon`、`refund_after_sale`、`complaint`、`faq`、`out_of_scope`。

路由分为三层：

1. 本地规则只拦截高置信度的纯问候和助手自我介绍。
2. 决策模型读取 [intent_templates.yaml](config/intent_templates.yaml)，根据置信度和候选分差判断是否接受。
3. 第二层不可信时调用重型模型；第三层仍失败则返回 `out_of_scope`。

### 初始化 MySQL 审计库

```powershell
mysql -u root -p < database/schema/001_create_dianping_intent.sql
$env:DB_URL = "jdbc:mysql://localhost:3306/dianping_intent?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai"
$env:DB_USERNAME = "fandazi"
$env:DB_PASSWORD = "<local-db-password>"
```

### 运行 100 条细粒度评测

评测包含 12 类各 8 条的 96 条核心集，以及 4 条问候叠加业务的边界样本。脚本会输出准确率、每类 precision/recall、平均耗时、P95、三层调用率、混淆矩阵和高置信度错误数，并将结果写入 `tests/results/intent_architecture_results.json`。

```powershell
C:\Users\caid0\anaconda3\envs\pinnT\python.exe tests\evaluate_intent_architecture.py
```
