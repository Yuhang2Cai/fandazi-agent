# AI记忆管理设计与数据边界

沿用已确认饭搭子设计体系，新增的Task10派生状态不是历史图片，也不冒称用户逐页人工批准。Figma文件`FxsWKGs10z7BL1MhFAOqFN`，账户页面`6:7`，字体Noto Sans SC，白色内容、橙色操作和既有图标。Android使用XML和真实接口，不导入整页截图。

| 状态 | Figma node | Android实现 | 数据与操作 |
|---|---|---|---|
| UI22A 记忆列表 |191:2|fragment_memory/item_memory|GET /api/agent/memories，本人真实内容、来源、状态、到期时间|
| UI22B 待确认 |191:15|item_memory|普通确认后才使用，确认前不召回|
| UI22C 敏感确认 |191:27|item_memory/dialog_memory|过敏、健康、宗教单独确认，未同意不使用|
| UI22D 编辑 |191:39|dialog_memory|PUT本人记录，version乐观锁；敏感纠正重新确认|
| UI22E 删除 |191:61|dialog_memory|取消不写；成功后重新读取，主库立即停止使用|
| UI22F 全部清除 |191:83|dialog_memory|DELETE本人全部记忆，不能删除订单/会话|
| UI22G 空状态 |191:105|fragment_memory|真实空列表，不用网络失败伪造空状态|
| UI22H 错误重试 |191:111|fragment_memory|错误单列，重试真实API；401正式登录返回|
| UI16B 登录后我的 |192:2|fragment_profile|用户名来自Session；本人订单、AI记忆、退款、帮助、设置|
| UI16A 游客我的 |34:2|fragment_profile|只有登录与设置，隐藏业务菜单|

记忆不在Android写死。Figma里的川菜/回答偏好仅是设计内容示例，不是客户端默认记录。所有实际记录以Agent MySQL为准；Chroma残留结果必须复核主库。尺寸颜色轻微差异允许，状态错误、不可点击、虚假成功或跨用户内容均阻塞。

本次截图与Maestro验收需使用最新APK；ASR和核销仍不在本期范围。独立验收通过前不将此文档作为验收证据。
