# 饭搭子 AI 用户 Push 推送技术方案

日期：2026-10-06。状态：技术方案，尚未接入 SDK、开通厂商服务或进行实际推送。本文所有接口、表和指标均为拟议设计；原有能力另行标注。默认服务国内 Android 用户，海外通道按需扩展。

建议首版采用 **JPush 聚合厂商通道 + Spring Boot 通知模块 + MySQL 持久队列 + Android 通知与受保护导航**。前台聊天继续使用现有 SSE；系统 Push 负责 App 在后台或进程被回收时的提醒。站内通知保存可查询的记录，Push 丢失时用户仍能在 App 中看到信息。

## 1. 项目基线与实施边界

本次按已提交源码核对，避免把工作区中其他任务的修改当作现有交付：

| 项目 | 核对版本与事实 | 对方案的影响 |
|---|---|---|
| Android / Spring 手机仓 | `C:/fdz-build`，提交 `0aad72a325465f35eeb5437f38e1495bcdae7fe8` | Android Kotlin/XML；`minSdk=26`、`targetSdk=35`；Spring Boot 3.4.5、Java 17、JPA/Flyway/MySQL |
| 新 Agent / 文档仓 | `D:/project/-Demo-master`，前置提交 `aa8d1ec8683b631b203e511bd38f60ee7fa16e7c` | Agent 输出经 Spring 校验，手机不直接连接推送服务端 |
| 现有通知能力 | Manifest 无 `POST_NOTIFICATIONS`；已提交主源码未找到推送 SDK、通知队列或发送 Worker；`home_notification` 只是文案 | 需要新增完整链路，不能把首页图标或 SSE 当作系统推送 |
| 登录能力 | 已有访问 JWT、刷新会话、`sid` 撤销和 Android 加密会话 | 设备绑定复用鉴权；推送地址不是登录凭据 |
| 业务与历史 | `GroupBuyOrderService`、`RefundService`、`VoucherService`；`AgentMessageWriter` 保存助手消息 | 只从持久化事实触发，保留原业务授权和交易规则 |

本次只新增本文及方案核查报告，资料保存在 D 盘。不改原未提交代码、数据库、设备、服务、Task18 状态及既有规格。ASR、核销实施、真实支付、退款处理后台、iOS 客户端不包含在本方案首版。

## 2. 用户场景与通知内容

| 场景 | 权威触发条件 | 首版优先级 / 时效建议 | 点击目标 |
|---|---|---|---|
| 助手回复已就绪 | Spring 已保存完整可恢复的助手终态；不是任意 progress 或单个工具完成事件 | P0；TTL 15 分钟；同一轮一条 | 对应聊天会话，读取历史后续接 SSE |
| 团购订单状态变化 | 已有业务事务真正提交状态变化 | P0；TTL 1 小时；同资源新状态替换旧提醒 | 本人订单详情 |
| 退款申请已提交 | `RefundService.request` 成功保存 `REQUESTED` | P0；TTL 1 小时 | 本人售后详情；文案只能说明已提交 |
| 团购券即将到期 | 定时扫描本人已支付、未使用、未过期的券；无进行中的退款；仍符合提醒条件 | P1；首次建议到期前 24 小时；TTL 不超过到期时间 | 本人券详情 |
| 优惠活动 / 个性化推荐 | 已发布真实活动，用户明确订阅营销通知 | P2，首版关闭；TTL 2 小时 | 当前有效的活动或套餐 |

以上数字是待验证的产品默认值，不是实测结论。退款“已退款 / 已到账”必须等待将来的权威处理结果，不能从申请成功或模型回答推导。券提醒扫描只生成通知，不修改券状态、不核销。

首版外部通知使用通用文案，例如“你有一条新的消息，点击查看”。不向 SDK、厂商或锁屏发送聊天正文、退款原因、金额、门店偏好、二维码、授权凭证、JWT 或刷新秘密。详细标题和内容经本人接口进入 App 后读取。这同时限制离线退出后旧通知迟到的隐私风险。

## 3. 通道选型

| 方案 | 适用性 | 成本与取舍 | 结论 |
|---|---|---|---|
| JPush 聚合厂商通道 | 统一接入国内主要厂商，提供服务端发送及回执接口 | 仍需各厂商参数、审核和配额；回执明细与套餐能力需核实 | 首选，先做指定测试设备验证 |
| 个推聚合厂商通道 | 同类国内聚合方案 | 需独立验证 SDK 数据采集、回执、配额、合同与真机表现 | 备选；通过适配器保持可替换 |
| FCM 或逐家直连 | FCM 适合具备 Google 服务条件的设备；逐家直连能自行控制渠道 | FCM 有设备服务条件；逐家直连需要维护多套 SDK/API/回执 | FCM 作为海外扩展；首版不逐家自建 |

极光说明厂商通道能减少对 App 进程长连接的依赖，但普通通道及套餐限额仍影响离线触达。[JPush Android FAQ](https://docs.jiguang.cn/jpush/client/Android/android_faq)。个推也提供多厂商集成与通道策略，是可验证的同类备选。[个推进阶功能](https://docs.getui.com/getui/start/advance/)。FCM Android 客户端有 Google 服务环境要求，不能默认覆盖所有国内设备。[FCM Android 接入](https://firebase.google.com/docs/cloud-messaging/android/get-started)。上述首选是基于项目形态的工程判断，尚无本项目跨厂商实测数据。

国内首批目标为华为、荣耀、小米、OPPO、vivo；实际启用名单以开通结果为准。企业资质、正式包名 `com.fandazi.app`、签名证书、厂商应用信息、渠道分类和测试设备都要对应。极光的申请指南列出部分通道需要企业账号或应用上架，未上架时可能只有测试权限；正式开通时须再核对当前厂商规则。[厂商参数申请指南](https://docs.jiguang.cn/jpush/client/Android/android_3rd_param)。

不预写价格、额度或“99% 到达率”。实施 P-S01 核实 SDK/插件固定版本、正式与测试权限、报价、回执能力和数据处理条款。只接入确有使用计划的厂商插件，不同时集成两套聚合 SDK。海外有明确需求时再选择 JPush 的 FCM 插件或独立 FCM 适配器，同一安装实例只启用一个投递路径。

## 4. 链路与职责

```mermaid
flowchart LR
    B[业务事务 / 已保存助手消息 / 券提醒扫描] --> N[Spring 通知策略与模板]
    N --> DB[(业务 MySQL：站内通知与持久队列)]
    DB --> W[有租约的发送 Worker]
    W --> A[PushProvider 适配器]
    A --> J[JPush]
    J --> O[厂商系统通道]
    O --> D[Android 系统通知]
    D --> C[用户点击：会话与归属校验]
    C --> API[Spring 本人接口读取当前事实]
    J --> R[已验证回执]
    R --> DB
    DB --> I[App 站内通知列表]
```

Spring 是唯一通知决策方，负责资源归属、订阅、去重、模板和发送。新 Agent 不接触推送密钥，不自行选择用户、渠道或外部通知正文。模型只提供既有公开结果，确定性后端规则判断是否生成提醒。

首版沿用业务 MySQL，通过 Flyway 新增通知表；不写入意图库 `dianping_intent`、Agent 记忆库或 Chroma。不引入 Redis、Kafka 或新消息队列。后续实际吞吐证明单库 Worker 达不到目标时，才将已提交队列转投专用消息系统，继续保留业务幂等键。

## 5. 数据模型

以下为逻辑表名；实施时核对最新 Flyway 编号，本文不提前占用 `V21`。

| 表 | 核心字段 | 约束与用途 |
|---|---|---|
| `push_installations` | `id`、`environment`、`installation_id`、`credential_hash`、`platform`、`provider`、加密 `provider_address`、地址摘要、App/系统版本、权限观测、`last_seen_at`、`token_revision` | 随机安装标识，不使用 IMEI/手机号；地址必须可解密后投递，摘要只用于索引；安装密钥防止仅凭安装 UUID 改绑 |
| `push_bindings` | `binding_id`、`installation_id`、`user_id`、`auth_sid`、`generation`、`status`、创建/撤销时间 | 每安装同时一个有效账号绑定；重新登录产生新绑定；同账号多设备分别管理 |
| `notification_preferences` | `user_id`、业务类别开关、安静时段、时区、`revision` | 账号设置与系统权限分开；营销需明确订阅 |
| `user_notifications` | `notification_id`、`user_id`、`event_key`、`category`、`resource_type/id`、模板版本、创建/失效时间、已读时间 | `UNIQUE(user_id,event_key)`；站内记录不依赖外部送达；保存必要引用，不复制完整聊天 |
| `notification_outbox` | `id`、`event_key`、`notification_id`、`state`、`not_before`、租约/重试字段 | 与来源事实/站内记录同事务保存；唯一事件键； Worker 重启可恢复 |
| `push_deliveries` | `notification_id`、`binding_id`、`generation`、`token_revision`、渠道、供应商消息 ID、供应商幂等标识、状态、尝试次数、下次尝试、错误分类 | `UNIQUE(notification_id,binding_id,generation)`；按设备保存可观测投递状态 |

时间使用 UTC；提醒窗口通过明确的业务时区计算。状态索引覆盖 `(state,not_before)` 和租约到期；券扫描应按到期时间和状态分页，不能每分钟全表加载。建议通知保留 90 天、尝试详情 30 天；删除账号解除设备绑定并删除本人通知，最终保留期在上线前确认。

安装标识和安装密钥排除 Android 自动备份，防止还原到第二台设备复制地址归属；清数据/重装生成新的安装身份。服务端 Token、安装凭据与用户关系限制访问，普通日志只记录通知 ID、绑定 ID、错误分类和耗时。推送服务端 Secret 通过部署秘密注入，不进入仓库或 APK；厂商要求嵌入的客户端应用标识按官方 SDK 契约配置，不把客户端 AppKey 当认证秘密。

## 6. 安装注册、绑定与登录联动

1. 用户完成所需的 SDK 数据处理告知与选择后才初始化 SDK。取得 provider 地址后注册安装；服务端发放随机安装密钥，Android 加密保存。JPush 要求隐私授权后再调用业务接口，自动初始化及厂商自动初始化也应按所选版本检查。[JPush 合规指引](https://docs.jiguang.cn/jpush/client/jghgzy_a_i_h)。系统通知许可、SDK 数据处理选择、营销订阅是三个不同状态。
2. 登录成功或加密会话恢复后，以有效访问 JWT 和安装密钥绑定。后端从认证上下文取得 `user_id/sid`，不接受请求正文指定接收用户；没有有效 `sid` 的旧会话先完成正常重新登录。
3. Token/RID 变化只更新当前安装的地址和 `token_revision`，不重新生成业务通知。登录后、App 回到前台及 SDK 地址回调时同步；离线更新在本地加密队列中保留。FCM 也要求维护注册地址并清理明确失效的注册。[FCM 地址管理](https://firebase.google.com/docs/cloud-messaging/manage-tokens)。
4. 发送前验证有效绑定、订阅、对应 `auth_sid` 未撤销且仍有效、地址版本。访问 JWT 的 60 分钟到期不等于解绑；刷新会话到期或撤销则停止该绑定投递。不得拿刷新秘密作为设备 ID，也不为通知在后台持续刷新登录。
5. 主动退出先在本地使当前绑定不可用、递增本地账号代次并清理通知/待导航，然后沿现有会话流程清除登录；线上 `/auth/logout` 撤销同一 `sid` 的绑定。安装级解除绑定可作为额外重试，不依赖已清掉的访问 JWT。
6. 离线退出把“旧 `binding_id` 的解除请求”加密落盘，由安装密钥授权的接口在网络恢复后幂等补交。不可只按安装 ID 泛化删除，否则旧退出请求可能删掉新账号绑定。新账号改绑由服务端锁住安装、递增 generation 并撤销原绑定；迟到更新需匹配绑定与版本，否则返回冲突。

不能保证离线退出立刻从远端撤销已入厂商队列的通知，也不能靠本地回调拦截全部由系统自动展示的通知。因此所有外部通知都使用通用内容；旧 generation 点击不打开私人详情。提供 SDK 停止/厂商撤回只能作为尽力动作，不替代这条边界。

客户端取得的 provider 地址不天然证明设备所有权。首版闭测限定受控安装和测试设备，生产绑定前必须用供应商支持的可信映射或 SDK 验证链路证明地址属于当前安装；若没有可验证能力，应增加注册挑战：向该地址发送短 TTL 随机挑战，SDK 收到后以当前登录身份和安装密钥回传，后端仅在匹配挑战后激活绑定。挑战必须实际验证相关通道的应用内接收能力，不能假定所有厂商支持后台透传；不支持时走前台验证流程。安装 UUID、客户端自报 RID 和模糊的“设备信息相同”都不足以通过生产验收。

## 7. 拟议 API 契约

普通用户接口均位于 `/api`，强制 HTTPS；通知正文及安装凭据响应不缓存。字段设置长度、枚举、载荷上限；注册和回执有速率限制。

| 方法 / 路径 | 请求与身份 | 行为 |
|---|---|---|
| `POST /push/installations` | SDK 选择版本、随机安装 ID、provider 地址与平台；无需业务账号 | 经注册验证后建立安装凭据；限流、防枚举；重复注册不能仅凭 UUID 返回原密钥 |
| `PUT /push/bindings/current` | 访问 JWT + 安装密钥；安装、地址版本、请求 ID、绑定前预期 generation | 从 JWT 推导用户和 sid；完成地址归属验证后原子绑定，返回 binding ID/generation |
| `PUT /push/installations/current/address` | 安装密钥；旧地址版本、新地址和验证结果 | 原子轮换；不依据客户端任意重绑账号 |
| `DELETE /push/bindings/{bindingId}` | 对应安装密钥；绑定 generation | 幂等解除指定旧绑定；不得删除同安装的新绑定或其他设备 |
| `GET/PATCH /notification-preferences` | 本人 JWT；PATCH 带 revision | 读取/修改本人类别订阅和安静时段；并发冲突返回 409 |
| `GET /notifications?cursor=…&limit=…` | 本人 JWT | 有界游标分页，返回本人站内通知；首版默认 20，最大 100 |
| `GET /notifications/{id}` | 本人 JWT | 校验归属与有效性，返回允许导航的资源引用及当前站内内容 |
| `POST /notifications/{id}/read` | 本人 JWT | 幂等标记已读；打开 App 不代表所有消息已读 |
| `POST /push/receipts` | 安装密钥 + 绑定 generation + 后端签发的投递回执凭证 | 上报当前安装的接收/点击观察；不能通过任意 notification ID 修改别人的指标 |
| `POST /internal/push/callbacks/jpush` | 供应商支持的回执认证 | 持久化、幂等处理回执；不触发订单、退款或授权动作 |

安装密钥是安装管理凭据，只能更换该安装地址、解除其指定绑定及上报受约束回执，不能访问任何用户业务资源。绑定、新增账号订阅及查看通知仍需正常 JWT。Secret 不放查询参数。安装密钥丢失则新建安装，不通过猜测安装 ID 恢复。

首版不提供公开“向任意 userId 发送”接口；测试发送仅面向服务端配置的合成测试账号/绑定白名单。运营平台、批量分群与群发另设权限、审计、预览和发布流程。

## 8. 可靠发送、去重与补偿

### 8.1 事务边界

新增 `NotificationPolicyService` 和 `NotificationOutboxWriter`。订单状态变化时，在原业务事务中同时记录必要的通知意图和站内记录；不在交易事务中联网调用 JPush。事务回滚不产生通知，提交后即使服务立刻重启也能从队列恢复。

同库原子可靠性有明确代价：通知意图写入若失败，所在业务事务也会回滚。若产品要求“通知表故障绝不能阻断交易”，必须改为同事务保存更基础的领域事件/变更日志，再异步派生通知；或接受对可重建状态进行扫描补偿的漏发窗口。不能同时承诺“任何通知持久化失败都不影响交易”和“所有瞬时事件绝不漏发”。首版选择必要意图同事务，供应商故障全部在事务外隔离；审计日志仍遵守原不阻塞路由规则。

助手提醒在 `AgentMessageWriter.write` 保存完整助手消息的事务中加入通知意图，通知记录只存消息引用，不复制正文。既有记录失败不会触发已就绪提醒，不能因 SSE 进度先到就发。HTTP/SSE 的同轮重复终态使用相同 `event_key`，建议包含可信用户、会话、run/trace 与终态版本；工具步骤结束不能当整轮结束。

当前 Agent 调用没有因此变成可靠后台任务。若要求退出 App 后某任务保证继续执行，需另建持久运行队列、取消策略和恢复协议，再把已持久终态接入此通知模块；增加 Push 本身不会补齐任务执行可靠性。

### 8.2 Worker 和供应商调用

Worker 默认每秒取最多 50 条到期意图，持有 30 秒租约；用当前 MySQL 支持的行锁抢占或条件更新，必须实际验证所用数据库版本。抢占事务短时间完成，网络发送在锁外进行。记录 lease owner 与租约版本，迟到 Worker 不得覆盖新 Worker 的结果；网络超时须短于租约或续租。

事件先生成唯一站内通知，再展开当前有效设备的投递行。每次尝试重新核对绑定 generation、地址版本、订阅、资源条件与失效时间；已解绑、已读抑制、过期分别记录 `SUPPRESSED/EXPIRED`，不算发送失败。券提醒按 `(voucherId,expiresAt,reminderWindow,templateVersion)` 去重，发送前再次核实已支付/未使用、退款状态和期限，避免扫描后状态变化仍误提醒。

JPush 适配器把内部消息转换为指定 RID 的通知消息，并映射厂商分类、Android channel 与 TTL，不用公开账号名作为 alias，不用 topic/tag 广播私人通知。[JPush 创建推送 API](https://docs.jiguang.cn/jpush/server/push/rest_api_v3_push)。

供应商幂等标识先取得并落盘，再调用发送；超时使用同一标识查询或重试。JPush `cid` 需要从官方接口取得，文档说明有效期为一天，不能随意拿业务 UUID 冒充。[JPush 高级 API](https://docs.jiguang.cn/jpush/server/push/rest_api_v3_push_advanced)。本方案首版 TTL 均小于一天；过期或超过 cid 窗口停止自动重发，不盲目换 cid。聚合平台已负责厂商路由，后端不得因几秒无回执再同时走另一通道。

网络错误、429 和供应商临时错误采用带随机抖动的退避，建议间隔 5 秒、30 秒、2 分钟、10 分钟、30 分钟，受 TTL 和 `Retry-After` 限制；结果不确定先查状态。明确无效地址撤销该地址投递能力，配置/凭据错误告警并暂停对应通道；未知错误进入待核查队列。FCM 的 `INVALID_ARGUMENT` 可能是载荷错误，不能不加判断就清除所有地址。[FCM 地址管理](https://firebase.google.com/docs/cloud-messaging/manage-tokens)。

系统提供持久化重试与幂等控制，不承诺跨供应商、系统展示的严格 exactly-once。必要时 App 回调可按 notification ID 去重，但不能假定系统自动展示会先运行应用去重逻辑。

### 8.3 回执与真实状态

每设备记录 `PENDING → SUBMITTING → ACCEPTED`；超时进入 `UNKNOWN`，后续查询/回执消除不确定。临时失败回到 `RETRY_WAIT`，最终失败进入 `FAILED`。接收、展示和点击采用独立时间字段及证据来源，不强制一条线性状态链；晚到 ACCEPTED 不能覆盖 OPENED。

供应商接受请求、厂商接受、设备接收、系统展示、用户点击、站内已读是不同事实。没有展示回执时标记“未知”，不拿 ACCEPTED 推算送达率。JPush 回执细节需与供应商确认；其公开回执文档说明默认认证采用推送 API 同类方式，不能自行虚构其签名算法。[JPush 回执 API](https://docs.jiguang.cn/jpush/server/push/rest_api_v3_callback)。

回执入口按所购服务验证认证，使用 HTTPS、请求大小限制、事件幂等键、已知投递 ID 对照和异步持久化；有供应商时间戳/签名时验证时间窗。没有官方签名能力时使用其支持的认证机制，不把可伪造的来源 IP 当唯一凭据。日志脱敏，不记录回调认证头或原始完整数据。

## 9. Android 通知、点击与账户隔离

### 9.1 通知开关

Android 13 及以上声明并按场景请求 `POST_NOTIFICATIONS`，例如用户主动开启回复提醒时申请；拒绝不影响登录、浏览和业务操作。前台恢复读取系统通知及渠道状态，用于 UI 引导和后端观测，不把上次上报当系统当前状态。[Android 通知权限](https://developer.android.com/develop/ui/views/notifications/notification-permission)。

所有支持设备至少 Android 8，创建 `service_updates`（订单/售后）、`assistant_reply`（助手）、`voucher_reminder`（券提醒）、`promotions`（营销）四个固定 channel。通知渠道重要性、声音和禁用状态尊重用户设置，不能不断换新 ID 绕过禁用。[Android 通知渠道](https://developer.android.com/develop/ui/compose/notifications/channels)。厂商后台的消息分类与 Android channel 是两套配置，逐渠道映射并审核。

安静时段建议本地 22:00–08:00，常规提醒延期或静默；若延期已超过 TTL 则不外推。营销默认关闭，启用后建议最多每天一条，服务消息按资源去重，助手同轮一条。所有频控值可配置但不能由模型改变。系统 Doze 会影响送达，FCM 高优先级仅用于有时效、对用户可见的内容，不能用来偷偷保活。[FCM 消息优先级](https://firebase.google.com/docs/cloud-messaging/android-message-priority)。

### 9.2 推送信封与导航

通道信封携带 `schemaVersion`、随机 `notificationId`、不含身份信息的 `bindingId`、`bindingGeneration`、`expiresAt`、类别和受约束的回执凭证。外部信封不带 userId、聊天正文、订单金额、资源授权或任意跳转 URL；具体资源从本人通知详情接口获取。回执凭证不能用于读取业务资源。

通知点击指向显式 App Activity，由 `PushNavigationCoordinator` 处理冷启动 `onCreate` 和已运行 `onNewIntent`；本地构造 PendingIntent 使用不可变标志和区分通知的 identity，避免互相覆盖或篡改。[Android PendingIntent](https://developer.android.com/guide/components/intents-filters)。厂商 SDK 的点击 Activity 配置同样只允许预设目标，禁止执行任意 URI。

处理顺序固定为：校验信封版本/大小/期限 → 比较本地绑定 ID 与账号代次 → 恢复或正常续期会话 → 按当前 JWT 查询本人通知详情 → 白名单导航并读取当前资源。聊天走已有历史恢复/SSE 游标逻辑，订单、券、售后各走原本人接口。Push 携带的内容不直接进入业务详情模型。

未登录或旧代次点击仅进入通用通知入口/登录提示，不展示旧账号内容；登录后重新查询，不能按推送强行切换账号。网络不可用保留一个有期限的待导航引用并展示重试，不显示缓存中的他人详情。只读 GET 可沿现有一次重试规则，推送点击不得重放购买、支付、退款确认或核销。

### 9.3 前台与系统托管展示

前台正查看同一聊天时，应用可抑制自己控制的横幅并刷新未读状态；使用同一通知身份关联 SSE 和 Push。由厂商/系统自动展示的通知可能无法实时拦截，不能把前台心跳或“已在线”当可靠的勿扰保证。心跳只用于减少打扰，站内记录仍完整保存。

FCM 通知消息在后台可由系统托盘处理，带 data 的组合消息通常在用户点击后交给入口 Activity；这也解释了为何仅依赖应用回调无法解决离线退出泄密。[FCM Android 接收行为](https://firebase.google.com/docs/cloud-messaging/android/receive-messages)。国内厂商通道逐机型核对实际行为，不照搬 FCM 回调假设；外部文案通用策略覆盖两者。

## 10. 杀进程、强行停止与离线边界

| 情况 | 目标与可承诺行为 | 验证要求 |
|---|---|---|
| App 在前台 | SSE 展示实时进度，Push/站内通知以同一身份关联 | 不重复助手气泡，点击仍重查事实 |
| 按 Home、系统回收进程、普通进程终止 | 已配置厂商系统通道尽力展示通知，不依赖自建 App 长连接 | 每个目标品牌真机验证 |
| 最近任务划掉 | 受厂商系统策略影响，不能统一视作普通 kill 或 force-stop | 分别记录系统版本和电池限制 |
| 设置里的“强行停止” / `adb am force-stop` | 不承诺立即送达；用户重新打开后同步站内通知 | 强停与普通进程死亡分开测 |
| 断网、关机、Doze | TTL 内由通道能力决定恢复投递；过期不再发送旧提醒 | 断网恢复、重启、过 TTL 实测 |
| 通知权限或渠道关闭 | 系统 Push 不展示，站内列表仍可查询 | 不绕过设置，不误记展示成功 |
| 注销或账号切换 | 停止后续旧绑定投递；已排队通用提醒可能迟到，点击无私人访问权 | 跨账号、离线注销及新旧请求竞争测试 |

Android 对强停包的 stopped 状态有明确约束，Android 15 还会取消相关 PendingIntent；解除该状态依赖用户交互。[Android 15 stopped 状态](https://developer.android.com/about/versions/15/behavior-changes-all)。不做双进程拉活、隐藏前台服务或持续轮询。不宣称“杀进程可免密码登录”就必然意味着“强停后仍收到推送”，两者是不同能力。

## 11. 运维、容量与成本

初始灰度仅测试账号及白名单安装；部署开关分开控制事件生成、外部发送、单渠道和单类别。停外发后保留站内通知；队列过期清理，恢复开关不倾倒过期提醒。开发、测试、生产分别使用 provider 应用、地址和凭据，服务端按环境强制限制，不能只信任客户端上报 environment。

可观测指标：事件生成与去重数、可投递设备数、队列最老等待时间、供应商接受耗时/错误、重试/不确定结果、明确接收/展示/点击回执比例、退订及权限关闭比例。设备接收/展示的统计附带渠道覆盖率和观察窗口；没有回执不计作已送达，也不直接判未送达。外部服务异常不改变已提交订单/退款/助手事实。

初始后端目标：在 Worker 存活、无供应商限流且测试峰值 10 次业务事件/秒、最多 3 个绑定/用户时，事件提交到供应商 ACCEPTED 的 P95 ≤ 5 秒；队列超过 60 秒告警。此为验收目标，未测。计划首批用户数量、设备数、日消息量和活动峰值确定后再冻结正式容量，不把回执延迟混作后端排队耗时。

真机触达按品牌、系统版本、网络和进程状态分别记录样本数、明确展示率及 P50/P95；首轮每种状态至少 30 条指定测试通知用于发现问题，不据此宣称生产 SLA。包体、冷启动、后台耗电和 SDK 无授权网络行为与同版本无 SDK 基线对比，设备和条件固定；数值上限在 P-S01 冻结后才能正式验收。

费用取决于活跃设备、厂商通道额度、通知量、回执/统计套餐和服务支持。P-S01 获取当前正式报价；本次未取得账号、报价或 SLA，也没有实际推送成本数据。国内测试需要对应厂商真机；当前 x86_64 模拟器能验证导航/权限逻辑，不能证明厂商通道已开通或生产触达。

## 12. 实施顺序与按步骤验收

下面是可执行的阶段拆分，所有步骤均为**待实施 / 未运行**。正式开发前另建立实现计划、固定源码和验收条件；同一主 Agent 按步骤自测、验收、修复、报告及精确提交。UI 设置页和通知列表按已确认 Figma/XML 开发，新增场景不凭当前首页图标推定已经确认。

| 编号 | 工作范围 | 验收动作与通过条件 | 必留证据 |
|---|---|---|---|
| P-S01 | 账号与通道验证、固定版本和 UI/容量门槛 | 核对包名/签名/开通权限；受控测试设备跑通一个真实厂商通道；冻结目标品牌、地址证明方式、回执能力、成本和性能门槛 | 脱敏控制台状态、版本清单、指定设备回执/截图；缺资质渠道标待验收 |
| P-S02 | 安装管理、账号绑定及通知偏好 | 服务端接口亲测；覆盖伪造地址、安装冒用、generation 冲突、Token 轮换、多设备、sid 撤销、离线退出与新账号竞争；不越权、不复活旧绑定 | 定向测试/真实 API 结果、迁移校验、仅合成身份的状态摘要 |
| P-S03 | 站内通知、outbox/Worker、JPush 适配 | MySQL 实际事务回滚/重启恢复、双 Worker 抢占、租约过期、429/超时/丢响应、cid 重试、TTL、防重复及回执认证场景通过；不把接受写为展示 | 数据库版本、注入故障记录、实际日志/指标、精确拟提交树 |
| P-S04 | Android SDK、权限/channel 与受保护导航 | 最新冻结 APK 跑 Maestro；冷/热点击、无权限、关闭渠道、退出/切账号、续期、离线恢复、伪造/过期信封均符合第9节；逐屏核对确认 Figma | APK 摘要、逐屏截图/结果、真实接口归属证据、SDK 初始化抓包摘要 |
| P-S05 | 业务触发与券定时提醒 | 同事务业务失败不提醒；助手终态重复只一条；仅真实 REQUESTED 售后文案；券已使用/退款/过期/未付不提醒；扫描重启不漏重复控制 | 合成夹具、事务断言、定时扫描结果；业务事实和通知 ID 对照 |
| P-S06 | 真机灰度、容量/性能、精确交付 | 目标品牌实测后台/普通 kill/划掉/强停/Doze/断网恢复；按冻结门槛测容量与性能；隔离精确拟提交源码构建，组合链路通过后提交 | 分品牌数据、首次失败/修复/复验、源码树/APK/报告/提交号 |

首个闭环建议 P-S01–P-S04 加入“助手回复已就绪”，先证明一条完整链路；随后 P-S05 接入订单/售后和券提醒。营销、分群、运营后台与海外 FCM 放在基础投递可靠、账户隔离通过之后。

原 Task18 的人工 ASR、许可与正式性能遗留维持原状态；推送方案不代表这些任务完成。当前文档核查只覆盖架构和资料，实际接口、APK、Maestro、厂商真机和性能均未运行，详见[方案核查报告](../verification/2026-10-06-user-push-design-review.md)。

## 13. 拟新增与修改位置

| 位置 | 建议职责与变更范围 |
|---|---|
| `backend/.../feature/notification/` | 通知策略、站内查询、偏好、outbox、扫描与 Worker；事务明确，不调用模型 |
| `backend/.../feature/push/` | 安装绑定、地址验证、Provider 适配、回执认证；普通用户不得群发 |
| `backend/.../feature/auth/AuthSessionService.java` | 同 sid 撤销绑定；保留当前长期登录协议 |
| `backend/.../feature/grouporder/GroupBuyOrderService.java`、`refund/RefundService.java` | 在已提交状态变化的原事务中生成事件意图；保留原确认和幂等边界 |
| `backend/.../feature/agent/AgentMessageWriter.java` | 完整助手消息写入同事务生成通知意图；不从任意 SSE 进度触发 |
| `backend/src/main/resources/db/migration/` | 按实施时实际最新编号新增上述表、唯一键与索引 |
| `android-app/.../core/push/` | SDK 装配、安装密钥/解绑队列、通知展示、受保护导航和回执 |
| `android-app/.../feature/notification/` | 通知列表、偏好与系统设置入口；业务数据来自 Spring |
| Android Manifest、Gradle、Application、MainActivity、SessionRepository | 权限/渠道/固定插件、授权后初始化、点击入口和账号代次联动；不扩展后台录音或持续保活 |
| `maestro/`、各模块测试、部署秘密配置 | 增加对应场景与假 Provider 故障测试；真机通道须另有实际证据 |

这些是建议变更清单，不是已经新增的文件；实施前应根据实际依赖细化，保留意图节点和历史基线。所有代码、测试和复杂配置按项目要求使用详细中文注释；服务端密钥、安装凭据、真实 RID/Token 和用户信息不进入提交。
