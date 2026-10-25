# AG06 E8LP Linux机制及观察源前置核查 r1

日期2026-10-25；开发HEAD be09595a2a128d59d9176832d038da4ee0d73952；同一主Agent。独立报告先写，随后退出冻结回写动态计划。范围为有界方案、既有证据适用性、一次Linux自有进程机制验证和来源/部署审查，不能视为AG06正式验收通过。

## 实际结论

E8LP-00输入/环境前置通过；E8LP-01首次Linux机制7/7通过；E8LP-02来源覆盖清单和E8LP-03部署门控审查完成，但真实观察源与部署隔离仍受阻，未启用任何探针。E8LP-04报告及共享检查按实际回写。旧436/434两消失进程、40/49及快照10%正式失败全部保留，无产品性能补丁。

本轮通过Docker只读查询确认内核6.6.87.2-microsoft-standard-WSL2、linux/x86_64、32CPU、Docker29.1.3及本地精确镜像2ad8e103…存在；不拉取、不构建。两次查询各退出0，不能据此声称内核CONFIG/BTF/hook能力已验证。初始错误检索引用了不存在的capture-closure-live-r1/frozen-inputs.json，未作为证据；随后使用其实际preflight.json核对原冻结。

## 证据选择与结果

| 步骤 | 新运行/复用/待运行 | 输入、命令及实际结果 | 适用范围与原因 |
|---|---|---|---|
| E8LP-00 | 新运行 | preregistered.json登记2条只读Docker命令，均退出0；evidence-audit.json：7份代码/测试+冻结计划8/8一致、正式输入20/20一致 | 无源码或验收标准修改；旧动态计划使用原frozen-plan副本核对 |
| E8PW31方法 | 限定复用 | be09595提交内容与原isolated代码相同；原Windows Python3.13.5，unittest31及compileall均退出0；原日志/结构化退出码已读并记录摘要 | 仅复用合成接口/离线守卫结果，不能外推Linux环境，也不是本轮重跑31方法；零字节compile日志结合原退出码判断 |
| E8LP-01 | 本轮新运行 | freeze-linux.json固定命令/源码/计划；Linux Python3.12.15，python -I -S -B /case/verify_linux.py，退出0，7/7断言 | 受限容器中实际os边界，读取自有两个PID；只验证自身句柄和退出，不代表根视图、全球扫描或完整窗口 |
| E8LP-02/03 | 本轮静态审查；真实验证待运行 | source-coverage-audit.json：四源producer_verified均false；部署实际作用域false | 现有窗口守卫仅offline_contract；尚无生产者，不能解锁真实隔离 |
| Linux清理 | 本轮新运行，原输出离线纠正 | docker rm -f精确CID退出0；inspect同CID退出1并明确no such object | 首次布尔判定误用大写No such，原linux-run.json保留false；cleanup-verification.json按精确CID/退出码/小写完整文本确认，无追加Docker命令 |
| 正式性能/业务/UI | 未运行 | 新模型/数据库/保存/全局proc扫描/trace写入均0 | 本轮纯诊断机制及文档，不替代后续必需验收；不自动重跑 |

所有本轮原件位于 `.runtime/acceptance/ag06-latency-resources/ag06-08/linux-source-readiness-r1/`。实际命令完整argv在freeze-linux.json；linux-case/verify_linux.py和proc_handles.py为冻结只读副本，模块SHA256为22fcbc590080c141216e8967a58f5cb363dbc479bd5c9513a07d1b79d4b1a485。镜像完整ID见freeze-linux.json，现场与冻结一致。

Linux断言分别为：自身前后身份与完整maps；已关闭句柄EBADF；自有子进程前后身份与完整maps；子进程退出并回收后旧句柄errno3/ESRCH；maps上限EFBIG；错误根身份拒绝；自有fd计数4→4。单容器单助手、最多一个子进程、无重试；只读根及代码、network none、非root65534、cap-drop ALL、no-new-privileges、CPU0.5/128MiB/PID16。没有宿主proc/设备/端口/特权挂载。未创建数据库/卷/内核事件，只有本任务容器已删除，宿主临时源码证据保留。未测试强制PID复用、他人权限错误或整机隔离，不将未测内容写通过。

## 明确尚缺的前置

1. 精确运行内核的源码/build/config及hook适用性；Docker返回内核版本不能代替这些证明。
2. 成功映射转换、fork/CLONE_VM/exec继承的对象及mm身份，文件写/截断/共享映射写的全路径覆盖，namespace及挂载变化覆盖。
3. 每CPU来源覆盖、原生丢失/覆盖计数和启停边界；用户态自增序号及自报lost0不是来源完整性。
4. 注册/断点安装的实际作用域及观察器自身扰动；PID输出过滤不是对其他任务无影响的证明。未来对任务/mm限定机制也须先证实，不作现成能力假设。
5. 新实例严格初始扫描。原两个vanished无完整maps和后身份，不能被Linux自有进程实验、其他历史完整扫描或后来事件补回。

方案固定了四通道+传输覆盖表、D1—D5部署门控以及后续12个各1次语义夹具/4份离线坏证据的最小范围；后者尚未实现生产者，不是立即执行许可。不加载全局观察器、不创建MySQL验证作用域、不以修改冻结要求绕过缺口。

## 五维结论与下一步

需求符合性：本轮有界准备、前置和实际Linux句柄验证完成，未忽略任何扫描缺口。代码质量：产品及既有诊断模块无改动；新临时验证有中文说明、失败即停、自有资源清理。实际运行：Linux7断言通过、环境查询2/2；清理误判保留并由原始回执纠正。源码可构建性：既有同字节模块原隔离编译证据限定复用，本轮Linux副本实际成功导入/运行；非全项目新构建。性能：未测、无新达标结论，原10%保持失败。

下一步先实现/核对观察源的版本化覆盖映射及部署作用域证据；若无法满足共享内核下的D2事前隔离则保持不部署，不反复运行Linux助手或完整扫描来凑通过。需要改变环境/验收依据时另写具体方案。继续保持预算420/390/80、历史保存1710不变；不自动采集、整轮或付费，不合master，合并前仍须当次明确同意。
