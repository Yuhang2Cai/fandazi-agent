# Task15.4 公共图片缓存按步骤验收

2026-10-05，同一主Agent开发、自测、冻结、验收和精确提交。依据原Oct3规格6.6、计划5.6；冻结摘要见[安全记录](task15-4-implementation-summary.json)，验收期间未修改通过条件。正式arm64真机与三批性能仍受阻，S05保持未勾，依据规格6.12继续Task15.5。

手机前置`1531816aba3937088edc689b88debde0329b480f`，本仓前置`30d79d1`。拟提交源码树`3924227c0c087af262ab661f601669622fc9f610`，手机精确提交`40a2e53faab73fa4b7893db40f5e2b0a03daaf79`。25项精确增量：图片策略/加载器/局部元数据和地址模块；目录、门店、套餐详情、报价确认、支付结果、订单/券及退款/评价的实际图片入口；资源ID、真实JPEG设备测试及两项新增单测；Maestro与受控代理/运行器。既有Glide、仓库、API身份/取消和Task13站内full/thumb资源作为依赖，不添加库、账户图片磁盘缓存、业务数据、后续对比/离线或核销功能。原默认索引五项和ApiClient原日志按开工blob/摘要保留。

## 步骤与实测证据

| 步骤 | 结论 | 实际动作、退出码与输出 |
|---|---|---|
| 15.4-S01 | 通过 | 真实Glide、同一Task13 JPEG与受控HTTP。修复前device-red退出1，指定断言“普通公开图片暖态不得再次请求HTTP expected1 actual2”；最终device-submit退出0，冷态1次/28117正文字节，内存暖态与clearMemory后的磁盘暖态均无新增请求。不是仅断言策略枚举。 |
| 15.4-S02 | 通过 | 普通公开图两级缓存，URL和长度前缀稳定版本签名无时间戳；同URL换版本实际显示两张不同授权餐图，解码像素指纹比较通过，版本请求2次。503后等待无自动请求，明确点击仅同资源再请求一次；最终Maestro失败/恢复序列503→200，元数据0。版本内容证据为实际ImageView解码像素比较，页面失败/恢复截图13张记录在私有视觉检查中。 |
| 15.4-S03 | 通过 | 普通小图仅对同API来源、无签名参数、严格版本化路径选择Task13同名thumb，外部/旧/签名/私人地址保持原资源。thumbnail-red实际APK流程成功但请求路径指定断言失败，证明旧版无thumb；最终暖返回真实thumb请求存在。实际100×100视图解码100×75、30000字节，未加无测量依据的override。现有接口图片是公开餐图，不包括用户上传私图；合成账户甲乙同URL实际读两张不同图、各1次网络，私人请求关闭两级缓存并隔离在途签名。 |
| 15.4-S04 | 通过 | 最终APK缺图仅GET该门店一次且目录仍1次；失败只重试该图；报价图片点击GET套餐一次，POST报价仍1次，数量/总价不变。订单和券各首次+局部刷新2次GET，售后进度仅初始1次GET404，图片点击不重查/不准备交易。复用清理旧图片/点击/滤镜；metadata-red在“视图复用必须取消旧元数据任务”指定失败，最终旧Job真实取消且迟到响应无覆盖。原菜品DTO没有公开ID：只读该门店菜品集合并精确唯一名称/描述/价格定位图片，歧义或变化不猜图、不重绘页签。 |
| 15.4-S05 | 功能与精确源码通过；正式性能受阻 | 最终隔离树87任务全部执行、退出0；9套37非ASR单测零失败/错误/跳过，lint0错误646警告；最终设备1例和同APK五个页面阶段通过，38门店和本人1订单前后摘要一致。模拟器单批正文计数与解码仅开发证据，未满足arm64/三批/正式性能目标，不勾整步或整Task。 |

最终debug APK SHA256=`514cd5a9ebf1ccef3b11cf44a1a04b3fb99058dc8e0054ea858aad224daee8d2`。前三段完整运行进入登录后发生账号输入异常，保留首次失败；同一冻结APK/源码/环境在checkout-only和orders-only退出0，版本和业务事实相同，前三段既有通过证据未受影响，按AGENTS规则复用。开发APK与最终APK摘要不同，最终设备及所有页面场景均使用最终APK，未以开发结果替代最终证据。

## 命令、来源与环境

私有证据根`.runtime/advanced/task15-4-stage/`。精确导出`C:/fdz-build/.runtime/task15-4-submit-r4`；前3次冻结树/构建保留，补齐遗漏调用时退出冻结、修改、重新固定25项；不修改旧快照。固定Java17、API36.1/x86_64模拟器emulator-5560、1080×2400/420dpi/60Hz、Spring18080及既有隔离业务库。原Docker/模拟器关机后已恢复，未使用独立3306。ASR模型只复制用于编译，未录音、推理或运行ASR测试。

```powershell
# 精确隔离android-app，指定实际存在的非ASR测试，九套共37例。
.\gradlew.bat :app:testDebugUnitTest --tests '*CatalogImageRequestPolicyTest' --tests '*CatalogImageUrlsTest' --tests '*CatalogImageThumbnailUrlTest' --tests '*ImageFallbackTest' --tests '*CatalogRepositoryTest' --tests '*ApiClientCancellationTest' --tests '*VoucherRepositoryTest' --tests '*PurchaseStateTest' --tests '*AfterSaleImageLoaderTest' --init-script D:/project/-Demo-master/.runtime/advanced/asr-exclusion.init.gradle :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest --max-workers=1 '-PdebugApiBaseUrl=http://10.0.2.2:18080/api/'
adb -s emulator-5560 shell am instrument -w -r -e class com.fandazi.app.core.image.CatalogImageCacheTest com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner
python scripts/Run-AdvancedImageCache.py --apk <最终APK> --fixture <私有既有合成账号> --evidence <私有目录>
# 登录输入故障后的定向复验，无产品源码/配置/设备变更。
python scripts/Run-AdvancedImageCache.py --apk <同一最终APK> --fixture <同一夹具> --evidence <独立目录> --section checkout
python scripts/Run-AdvancedImageCache.py --apk <同一最终APK> --fixture <同一夹具> --evidence <独立目录> --section orders
```

设备真实照片复制自Task13已审核thumb：28117字节SHA`b182b10400e6d31cd0202590f1b951801e731bda179f028ca42b9d98905e0f5f`、33456字节SHA`32521b4243e9cae1b087c325d8c19fe900363879bc0608c89940ab45e4794406`。受控HTTP只用于负例和计数；页面业务仍从真实Spring读取。宿主代理只剔除首次图片字段或注入503，不写业务DB；允许登录和购买确认所需的初始五分钟报价，禁止订单/支付/退款写入。finally恢复原全局代理并撤销本任务18083反向端口。记录JPEG响应正文而非HTTP协议总字节，不能据此计算正式流量收益。

## 首次失败、修复与视觉

四类真实指定负例均保留：关闭缓存的暖请求2次；缺图重新POST报价2次；小图没有thumb路径；旧元数据Job未取消；最后调用扫描追加订单/券负例，旧版券图片再次查询售后进度，orders-red退出1，新版及最终APK该读取只有1次。未把环境失败当指定红灯：最初设备测试错误调用Glide.get.clear；编译误用不存在的菜品publicId；pm path空包退出1处理；代理短连接未显式告知OkHttp造成EOF；Maestro SDK/PATH缺失导致adb重连失败；clipboard变量误用output.copiedText；最终登录输入与夹具不一致HTTP400。对应修复/重跑日志均保留，临时诊断Test和DealDetail错误显示已移除，未纳入提交。购买状态测试首次命令类名不存在，补用实际PurchaseStateTest，最终逐XML核对37例。

13张最终图片阶段截图均亲阅：`maestro-submit-r1`缺图/失败/暖返回、`maestro-submit-checkout-r2`报价、`maestro-submit-orders-r1`订单和券。对照已确认Figma UI01(63:2)、UI07(29:41)、UI11(31:43)、UI12(31:70)，保留外观、标题、真实价格/数量/规则与状态；失败只恢复点击的那张图，其他同URL失败区域不自动重试。订单显示真实待支付100.01元、数量3，券无付款记录，“核销暂未开放”依现行延期契约保留，无出码入口。无新增结构错误、重叠、不可点击、串图或伪造交易事实。

安全记录只含版本、次数、内容摘要和路径。检查Maestro元数据时曾误输出一条既有合成测试凭据，随后改为只提取status；该凭据未写入源码、公开文档或Git提交。原始Maestro环境/截图/日志保留私有目录，公开安全摘要不包含登录字段或确认凭证。

## 五轴结论

需求符合性：公开缓存、版本/同图重试、缩略图、账号归属、复用取消和所有活动图片局部刷新通过。代码质量：兼容原四参数/尾随回调；字段提取与生命周期令牌集中模块；详细中文说明覆盖策略、来源、取消和测试；无新依赖或交易行为。实际运行：37非ASR、真实Glide与最终五UI阶段通过，目录和本人订单事实不变。源码可构建：25项精确树隔离87任务通过，646lint警告保留。适用性能：缓存请求/字节和解码有真实受控证据；正式arm64/三批及总性能目标未测，不冒称达标。Task14人工ASR/模型许可和Task15.0正式性能保持待办，立即继续Task15.5。
