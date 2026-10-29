## AG08-CANCEL-20261029：响应头前断连与同步网络收束

同一主Agent，开发修复及真实组合复验；不是正式质量或性能结果，不合master。E指`.runtime/acceptance/ag08-knowledge-qa`。

目的：补齐JSON归属解释读完正文后、流响应发头前的断连覆盖，并核对同步SDK的实际占用。控制变量为原17工具/3协议、审核目录、模型配置和35秒总预算；本轮没有修改业务确认或共享代理设置。

首次证据：`preheader-disconnect-red-r1.log`两个指定反例失败；中间件原来不持续读取ASGI receive，断连需等应用完成才结束。补接收转发后23项通过，但进一步发现接收异常被吞掉，以及to_thread协程取消不等于同步线程退出。`disconnect-network-red-r1`中接收异常为有效反例，网络线程例因合成JWT过短未到网络，是驱动问题；修正测试凭据后`red-r2`两个指定断言均失败。

第一次同步修复尝试用请求归属锁登记当前socket并shutdown，`green-r1`24通过/1失败，`diagnostic-r1`证明取消已置位且仍有一项阻塞操作；Windows带超时recv的等待没有被及时唤醒。该尝试源码保存在`disconnect-interrupt-attempt-r1`，没有覆盖或删除失败。最终取消采用请求级线程事件，网络读取在原连接上每100ms回到检查点；继续等待仍共用原读取上限和请求总期限，不创建新连接、不重新发送HTTP、不重置预算。原库负责异常后的连接清理，不跨线程关闭共享池。TCP建连、TLS握手、写入仍受原累计截止，不声称它们都已验证100ms取消。

`disconnect-network-green-r3`退出0，28项通过：响应前取消、接收异常传播、同步HTTPX及HTTPX2直连/代理取消、并发另一请求不被取消、后继请求、滴流总截止、SDK私有池装配。命令：`clean-python-r1/Scripts/python.exe -m pytest tests/knowledge/test_request_deadline.py tests/knowledge/test_disconnect_sync_transport.py tests/knowledge/test_sync_deadline_transport.py tests/knowledge/test_sync_deadline_boundaries.py -q`。本机合成TCP只用于传输反例，不代替模型质量。

真实复验：`agent-runtime-r17`232文件，相对r16仅两个截止模块改变并增加已冻结依赖锁；Spring仍为backend-runtime-r11/r18。按完整身份停止r26，启动r27（包装PID52528）及只读resource-observer-r27，干净依赖、35秒预算。`python -m tests.knowledge.live_disconnect_r2`退出0，`cancellation-live-r2`四项通过：

| 场景 | 实际结果 | 资源收束 |
|---|---|---|
| 已过期签名 | HTTP504，未启动模型/运行 | 0.539秒内连续三次空闲 |
| 签名缩短至2秒 | HTTP200半流在2.009秒终止，无完成事件 | 开始后2.879秒空闲 |
| 流运行中断连 | 原35秒预算，0.275秒观察到同步模型占用后断开 | 断开后0.433秒空闲 |
| JSON归属解释响应前断连 | 原35秒预算，6.297秒观察到归属模型占用后断开，无响应头 | 断开后0.438秒空闲 |

连续三次采样包含同步分类、异步模型、HTTP归属、流生产者、队列和只读调度器；四项均零领域工具及订单/退款/投诉写入。原请求身份、逐100ms采样、数据库事实均保留。截止半流HTTP200不记业务成功。观察器仅记录安全计数，未替换模型、工具或生产工厂；这些结果不用于正式延迟分母。

影响：本轮证实并修复已覆盖的响应前/模型读阶段取消缺口。正式F3仍待安全/新文档输入及完整证据映射，正式质量和C1/C2/C4矩阵未运行；不能由四项开发取消结果宣称AG08完成。下一阶段回到无观察器的纯生产装配，再固定正式输入与资源条件。
