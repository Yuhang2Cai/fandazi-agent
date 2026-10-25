# AG06 历史持久化边界补验（执行前冻结）

本轮只补旧任务锁修复前的11项真实控制边界，不重复已通过的13项原生组合。候选Agent树7a89a4376fe6f5bbe993e18f67539c73276ce5d5、Phone树15f4119c7150cf0ebcb5920c868d747e50bb5097；实际隔离产物与B02相同。唯一轮次native-boundaries-r1，11项、每项一次、900秒上限、首错停止，模型0、性能采样0。原测试断言不变，六次重试预算是业务正确性断言，不是性能测量。

仅启动既有自有13326实例，先核容器ID/卷/回环绑定/停止状态和8116—8120空闲；持久化RR/1/1/ON/fsync/0前后核对。父进程与所有Agent重启均沿用已验证的拒绝外网守卫，服务进程正常收尾并恢复数据库停止。失败不自动重跑。

固定身份：

- `tests/test_task_control_live_faults.py::test_abort_tombstone_lost_ack_retry_limit_and_late_ack`
- `tests/test_task_control_live_faults.py::test_background_cancel_watermark_and_real_expired_cursor`
- `tests/test_task_control_live_faults.py::test_permanent_transport_rejection_needs_verified_safe_abort`
- `tests/test_task_control_live_faults.py::test_restart_each_persistent_boundary[after_agent_ack_commit]`
- `tests/test_task_control_live_faults.py::test_restart_each_persistent_boundary[after_focus_commit]`
- `tests/test_task_control_live_faults.py::test_restart_each_persistent_boundary[after_prepared]`
- `tests/test_task_control_live_faults.py::test_restart_each_persistent_boundary[before_event_delivery]`
- `tests/test_task_control_live_faults.py::test_retry_limit_without_ack_never_releases_old_execution`
- `tests/test_task_control_live_faults.py::test_sixty_second_budget_stops_before_six_attempts`
- `tests/test_task_control_live_faults.py::test_two_agent_processes_claim_one_ordinary_turn`
- `tests/test_task_control_live_faults.py::test_two_agent_processes_share_one_control_ack`

执行前状态：未运行。runtime冻结文件native-boundaries-r1-freeze.json含确切身份及私有配置摘要。

## r1实际结果及最小处理

r1退出1：6通过、before_event_delivery失败、4未运行，103.27秒。GBK准备脚本失败发生在任何服务前，改显式UTF-8后才执行；保留该命令错误。失败后只读回查证明目标8条均pending/attempts0，之前63535条仍待投递、500条已发送。原投递每批50，测试十批未到目标；不判事件丢失，不将它延期为性能。r1对本任务旧合成队列500条的投递事实保留，不能声称旧队列没改变。

r2新独立空Spring库，正式Flyway建立完整结构；模型0，性能采样0，候选和断言不变。固定仅失败1+未运行4、首错停止、900秒上限；其余6项保留r1有效结果。不会清空或标记旧库事件，不改生产批量/等待门槛。新库仅本任务持有，使用后恢复容器停止；新freeze记录库名及配置摘要。尚未运行，不能提前判通过。

## r2结果

正式Flyway空库启动、1次顺序运行，5/5通过、96.62秒、退出0；6项原有效结果与这5项按身份合计11，不选择性多次重试。持久化前后RR/1/1/ON/fsync/0；所有父/Agent守卫仅installed，模型0。正常关闭全部自有进程，数据库恢复停止。原积压失败与首次准备GBK错误保留，未改产品源码。详见historical-boundaries-final.json。
