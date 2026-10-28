# 秒杀购物券Figma设计确认清单 r1

日期：2026-10-28。状态：**待用户确认**。总体方案已获同意；本次界面、字段、状态和规格仍需用户审阅。本轮未开发Android/XML或后端产品代码。

## 审阅入口

- [商家发布与管理六屏](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-2)
- [用户抢购主流程六屏](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-49)
- [边界与异常状态七屏](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-97)
- [技术规格r1](../superpowers/specs/2026-10-28-seckill-coupon-design-r1.md) · [分步实施与验收计划](../superpowers/plans/2026-10-28-seckill-coupon-implementation-r1.md)

Figma页面为`284:2`，名称“15 秒杀券 · r1 待确认”。三个总览容器用于集中审阅，每个业务状态仍是独立393×852画板；U04在完整画板内展示详情背景和底部确认弹层。交付为可编辑静态设计稿，未交付可点击运行原型；下表明确导航和动作语义。

## 商家页面

|编号|节点|内容与动作|
|---|---|---|
|SK-M01|[285:8](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-8)|我的→商家管理→秒杀活动；已授权门店选择，列表进入M05，新增进入M02|
|SK-M02|[285:48](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-48)|填写券名称、描述、使用规则；下一步M03；返回保留本地输入|
|SK-M03|[285:82](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-82)|原价、秒杀价、库存、每人限购、开抢/结束时间及券使用日期；下一步M04|
|SK-M04|[285:128](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-128)|核对当前表单；确认发布成功后M05，返回可修改，不预先宣称发布成功|
|SK-M05|[285:165](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-165)|展示持久化活动、预告倒计时、库存/待支付/已付汇总；未开始可编辑，开始后隐藏编辑；终止进入M06|
|SK-M06|[285:204](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=285-204)|终止前再次确认；继续活动返回M05；确认成功后回列表并刷新为“已终止”，不能保留旧可售标签|

补充交互：多门店账号点击当前门店选择本人授权门店；切换有未保存输入时确认放弃。表单错误在对应字段下方使用明确中文原因，不只以颜色提示；错误输入不丢失，页面定位首个错误。保存中按钮“正在发布…”禁用；结果未知展示“发布结果待核查 / 查询发布结果”，保留原请求，禁止新键重发。普通用户无商家入口；撤权后展示“当前账号无此门店管理权限 / 返回我的”，不能继续写入。未保存退出弹窗使用“继续编辑 / 放弃修改”。这些状态复用本稿Field/Action组件与现有通用错误样式，不另扩新业务流程。

## 用户页面

|编号|节点|内容与动作|
|---|---|---|
|SK-U01|[286:55](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-55)|门店团购区域增加秒杀券卡，查看进入U02/U03；旧普通团购继续展示|
|SK-U02|[286:83](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-83)|未开抢倒计时，底部“即将开抢”禁用；归零后U12，不自动购买|
|SK-U03|[286:113](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-113)|服务端确认已开始，显示“立即抢购”；游客先登录，回来重取资格，不自动下单|
|SK-U04|[286:144](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-144)|底部弹层展示当前券、数量、金额、规则与5分钟说明；确认成功进入U05；限购1时加减均禁用|
|SK-U05|[286:177](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-177)|已预留1份，支付倒计时；明确模拟支付；成功进入U06，超时核查后U07|
|SK-U06|[286:205](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=286-205)|真实订单已支付后显示抢购成功；查看团购券进入既有券详情|
|SK-U07|[287:103](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-103)|服务器确认关闭及释放后显示结果；返回活动重新读资格，不能从旧订单继续付|
|SK-U08|[287:129](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-129)|已抢光，按钮禁用；说明可能释放但不承诺抢到；活动进行中可刷新恢复U03|
|SK-U09|[287:159](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-159)|已达个人限购，禁用新抢购；查看本人订单；未付超时释放与已付不返额度的区别可见|
|SK-U10|[287:188](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-188)|活动已结束，不能新购；商家终止同布局使用“商家已终止活动”；有效既有订单仍可支付|
|SK-U11|[287:216](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-216)|离线旧内容明确标记，库存未知；“联网后抢购”禁用，重连后只读同步|
|SK-U12|[287:244](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-244)|归零正在确认开抢；确认可购后U03，同步失败保留禁用并显示“同步失败，点击重试”|
|SK-U13|[287:273](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=287-273)|结果未知只查询原请求，不声称已抢到；查到原订单后按当前真实状态展示，不一律转待支付|

使用规则变更、报价过期、最后库存被抢等失败在当前确认弹层提示明确原因；关闭旧确认并返回刷新，金额变化需再次确认。支付响应未知同样先查本人订单，不重复扣付。超时数字归零但服务不可达时显示“正在确认订单状态”，不能直接展示“已释放”。

## 视觉与结构核查

- 字体：Noto Sans SC Regular/Medium/Bold；颜色与间距/圆角沿用本文件现有Design Tokens。原价使用小号次级色与删除线，秒杀价突出；时间卡沿用深绿，主操作沿用珊瑚橙。
- 复用既有`Task/Action · AG03 r2`三种按钮，新增本任务必要的`Seckill/Field`、`Seckill/Countdown`、`Seckill/CouponCard`三个本地组件。原已确认页面和原组件未修改。
- Code Connect检索无匹配；检查组件页和已确认详情后，针对缺失资产搜索无匹配，才补三个本地组件。未引入无关社区组件样式。
- 三个总览分别235/204/201后代节点，合计640；其中390个TEXT、192个FRAME、57个INSTANCE、1个RECTANGLE。图片填充节点0，无整屏位图伪装可编辑设计。
- 字体族核查全部Noto Sans SC；内容区域均在容器边界内；购买确认弹层内容占411px，可用464px。截图人工复核无明显遮挡、截断或错位。
- 结构证据见[节点与检查结果](seckill-coupon-r1-structure.json)。Figma本轮设计内容为演示数据，不是生产交易事实。

## 预览与版本摘要

|预览|SHA256|
|---|---|
|[商家六屏](seckill-coupon-r1-merchant.png)|`ceed9f450f682680b29f7ce68571dfd3490ffaeb8b74a1723a63058e27d2489b`|
|[用户主流程](seckill-coupon-r1-purchase.png)|`5910d91496f714d92e9159626c3f2d2d23e2a0d4fcdae658196cabb541a2849e`|
|[边界七屏](seckill-coupon-r1-boundaries.png)|`3964c9484cf1b459429258e2c0461e75b31de2f211a6919f9c319790538c32fc`|

用户确认后以本稿节点清单、导出图片摘要和规格摘要作为开发输入；变更需记录原因和版本。当前尚未获得本稿确认，不把总体方案同意标成界面确认。
