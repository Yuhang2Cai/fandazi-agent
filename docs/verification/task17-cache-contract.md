# Task17 公开缓存冻结合同

2026-10-05，依据原 2026-10-03 规格第8节与计划17-S01–S08，UI17A–K已获用户确认。此合同在产品实现前固定预期，不按实现修改验收标准。

数据库为独立 `public-catalog.db`，版本1。只有 `catalog_records` 和 `catalog_queries` 两个应用表；Room内部身份表不属于业务实体。订单、券、账户、聊天、记忆、JWT、确认凭证、经纬度和录音没有表、字段或序列化入口。结构版本失效只清除此纯公开数据库，不接触其它业务/加密存储。

| 表 | 允许字段 | 约束 |
|---|---|---|
| catalog_records | kind、publicId、payload、schemaVersion、source、fetchedAt、expiresAt | 联合主键kind/publicId；payload仅由下述公开DTO白名单编码，source固定ONLINE |
| catalog_queries | queryKey、kind、orderedIds、complete、schemaVersion、source、fetchedAt、expiresAt | queryKey为完整条件的长度前缀编码，orderedIds保留真实顺序；同次成功响应实体及集合在一个事务内保存 |

公开DTO白名单：门店publicId/name/cityCode/category/averageSpendCents/address/openingHours/rating/reviewCount/reviewDistribution/imageUrl/imageAlt/featuredDeal；套餐publicId/storePublicId/title/description/priceCents/originalPriceCents/inventory/validFrom/validTo/active/purchaseLimit/imageUrl/imageAlt/peopleCount/contents(name,quantity)/usageRules/storeName；菜品publicId/name/description/priceCents/imageUrl；公开评价publicId/storePublicId/reviewerName/rating/content/createdAt；城市cityCode/name。评价只存公开展示摘要，不接受账户ID或私有响应JSON。门店distanceMeters保存前强制null。不能直接保存原HTTP正文、任意Map或其它领域对象。

列表键包含端点类别、城市、分类、规范化关键词、排序；门店摘要键额外含原门店ID与上述条件；菜品/公开评价/门店套餐键包含原门店ID；套餐详情键包含原套餐ID；城市键固定。含任何经纬度的查询及DISTANCE排序不写缓存，也不借无定位结果返回；距离排序离线明确不可用。无账号字段意味着公开数据可跨账号复用，私人草稿仍按原会话身份隔离。

时效以当前墙钟减fetchedAt计算：0≤年龄<900000毫秒为新鲜；900000≤年龄≤86400000为过期只读快照；年龄>86400000隐藏。时间倒退（年龄<0）、结构版本不同、expiresAt与fetchedAt不一致或来源不合法均拒绝使用。集合和每个成员都要满足时效及版本条件；缺成员、重复ID或类型不匹配为不完整，整个列表隐藏，不从其它条件补齐。成功返回空集合是完整空结果。

联网先发同条件可用快照并标识刷新，再发当前HTTP结果；失败才发离线快照/无缓存/超时效/不完整。磁盘读写异常不能改变在线成功。取消原样传播；同键读取用代次阻挡旧请求覆盖新缓存，页面用查询身份及代次拒绝迟到结果。恢复仅对当前可见页面防抖重读，不重建查询、锚点、选择或草稿，也不排队或重放任何写请求。

缓存来源为ONLINE或CACHE，状态区分在线、刷新、离线、过期、无缓存、超过24小时、不完整。快照不授予交易或AI请求资格；恢复成功取得最新事实后，购买仍重新报价并显式确认。离线图片保持原URL/稳定签名且onlyRetrieveFromCache，未命中显示“图片未缓存”，禁用元数据联网重试。

UI对应Figma文件FxsWKGs10z7BL1MhFAOqFN：A229:10先显，B229:102刷新，C229:194离线，D229:286过期，E229:378无缓存，F229:471超过24小时，G229:564不完整，H229:657恢复，I229:749缺图，J229:842离线详情，K229:886离线对比；延用现有首页/详情/对比组件。动态数据只来自真实HTTP或本库。

依赖仅增Room及匹配Kotlin2.1.20的KSP，不改变AGP/Kotlin/压缩/启动加密/Profile配置。依据：[Room官方版本](https://developer.android.com/jetpack/androidx/releases/room)、[KSP 2.1.20-2.0.1](https://github.com/google/ksp/releases/tag/2.1.20-2.0.1)、[Glide只读缓存](https://bumptech.github.io/glide/doc/caching.html)。最终选择须记录真实依赖与隔离构建结果。
