## AG08-PLANNER-BOUNDARY-20261029

目的：定位真实2.3知识+本人订单组合在工具执行前失败的根因，保持目的目录与工具权限不变。控制变量为认可8主题、私有MySQL19336、原目标预算、qwen-plus-2025-12-01与decision-model-preview，不改共享网络。

原始与诊断：goal-live-r2单知识COMPLETED约11017ms，驱动误关联正式turn来源UUID与受理前source-input来源而判审计缺失。verify_goal_audit按原requestId及epoch复用生产公式，只读找到唯一原faq审计，另存goal-live-r2-audit-corrected.json；原失败不覆盖。goal-live-r3仅新发G2观察，HTTP200/FAILED约16908ms，零工具、零许可。透明观察只保存原模型输出，不改变解析行为；JSON和tasks通过，目标g1为refund_after_sale/explain，违反原PURPOSES。离线精确复放报planner_invalid_output“目标缺少合法类内目的”。question参数符合原Schema。原r1无完整输出，不能未经证明归为同因。

修复：仅在上下文规划提示明确一般规则属于faq/explain，而本人具体对象资格/状态/申请属于对应业务目的；17工具、目的集、阈值不变，不自动重写模型标签。上下文planner版本改为group-buying-dag-goals-v2-context-intent13-r1-ag08-plan-r1，旧2.0保持原版本。planner-boundary-red-r1为1指定失败1通过；测试草稿误写query参数，核对权威Schema后改为question，生产契约未改。绿色影响集54通过、0跳过、1依赖弃用警告，pytest退出0。

运行：agent-runtime-r4共228文件（公开门控依赖纳入manifest），原观察Agent22968/73992已核验停止；新生产工厂wrapper73108/实际2804无观察补丁，Spring仍backend-runtime-r4。goal-live-r4启动未就绪连接拒绝，0业务样本；健康200后goal-live-r5完整两条2/2通过：G1 HTTP200/COMPLETED约9629.54ms；G2约16059.64ms，知识正文、许可、唯一审计、协议、每节点单目标归属与零业务写均核对通过。

命令：`python -m tests.knowledge.diagnose_goal_plan`；`python -m pytest tests/knowledge/test_planner_knowledge_boundary.py tests/test_context_dag.py tests/test_dag_planner.py tests/test_dag_validator.py tests/knowledge/test_answer_consumers.py tests/knowledge/test_goal_tool_scope.py -q`；`python -m tests.knowledge.live_goal_probe --attempt r5`。全部设置PYTHONUTF8=1；原样本/manifest/日志在E目录。

后续真实组合：knowledge-recovery-r1驱动误用users表名，正常注册后停止，未发业务任务。r2修正为app_users后，知识+购买真实到确认、暂停、恢复、旧确认409均通过，零订单；“继续”只返回等待确认说明，不重新准备。驱动把继续等同重新准备的预期不符合原已验收协议，原失败保留，接下来同会话显式“重新准备剩余的购买确认”，不另建订单或改产品。正式F3、质量/性能、完整兼容/UI、最终闭合未完成。
