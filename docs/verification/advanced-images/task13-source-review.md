# Task13 版本化餐图来源与逐实体审核

日期：2026-10-04。范围：13307 隔离业务库与当前演示目录。审核清单位于手机仓 `backend/src/main/resources/fixtures/catalog-images-v1.json`，SHA256 `6A73F4343D32D25EC8E503ECB998A62E44E94F9811E173BDE2219A4A0396AEC3`。清单本身包含每条实体 ID、原值、目标 URL、替代文本、套餐演示组成、摄影者、原始来源页、许可、原字节摘要和画面审核判断；本文件记录主 Agent 的整体复核结论。

## 映射范围及业务边界

- 审核了 15 张授权真实摄影，生成 120 条菜品主键映射和 129 条活动套餐公开 UUID 映射。另有 8 条非活动历史测试套餐逐 ID 排除，未删除、未改图。所有 249 条目标映射按清单中的精确 ID 回填，不能按标题或前缀在线匹配。
- 30 个套餐种子模板按原 `title + description` 与当前库逐项核对，再写出每个公开 UUID 的演示审图组成；同名追加的 9 条套餐与唯一的活动测试夹具也逐 ID 包含。组成只用于确认照片所示主菜和套餐标题/描述不冲突，不写入交易描述、订单、券或价格字段。套餐图的替代文本明确说“仅主菜，不展示完整套餐”。
- 12 个菜品模板各有 10 条实体。照片的替代文本只写可见食材或菜品主体，标明是授权图库示意、非演示门店实拍。桂花/乌龙茶底、辣味、藜麦等不可凭像素确认的细节不会以图片替代文本作出保证；这些属性仍以权威菜品文字数据为准。
- 旧订单和券会读取当前套餐描述，所以本步骤不更改 `deal_packages.description` 或任何交易字段；图片回填仅允许改变 `dishes.image_url` 与 `deal_packages.image_url/image_alt`。

## 照片及许可复核

以下每行对应一张来源摄影；原图/取得的官方派生图 SHA256、尺寸、来源页、摄影者及许可链接均保存在版本化清单。实际餐图来自 [Unsplash License](https://unsplash.com/license) 的逐页免费照片，或 [Wikimedia Commons](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia/licenses/en) 的逐文件 CC0 / CC BY / CC BY-SA 授权。项目托管目录内的 `CREDITS.md` 给出逐图署名、许可与缩放及元数据移除说明。

| 资源编号 | 画面主体与用法 | 许可 |
|---|---|---|
| chili-chicken-rice | 鸡肉、米饭、青椒；盖饭主菜 | Unsplash License |
| chicken-leg-rice | 鸡腿、米饭、蔬菜；鸡腿饭主菜 | Unsplash License |
| beef-noodle | 牛肉汤面；不以照片证明鲜椒 | Unsplash License |
| grilled-chicken-salad | 鸡肉与蔬菜沙拉；不声称配菜完全一致 | Unsplash License |
| chili-oil-dumplings | 红油饺形面食；抄手主体示意 | Unsplash License |
| pumpkin-millet | 南瓜小米粥；来源说明和画面一致 | CC BY-SA 4.0 |
| tomato-egg-noodles | 番茄鸡蛋面；来源说明和画面一致 | CC0 |
| avocado-bowl | 牛油果蔬菜碗；来源说明为藜麦碗，藜麦未显露 | CC0 |
| chicken-skewers | 烤鸡串；孜然/辣味不以照片证明 | CC0 |
| dim-sum | 蒸点主菜；套餐饮品未入镜 | CC0 |
| hot-pot | 火锅主体；锅底调味不以照片证明 | CC BY-SA 4.0 |
| mapo-tofu-rice | 麻婆豆腐和米饭；来源说明与画面一致 | CC BY-SA 2.0 |
| milk-tea | 奶茶；桂花与乌龙茶底不以照片证明 | CC BY-SA 4.0 |
| lemongrass-chicken-soup | 鸡肉、菌菇、米饭和汤汁；来源菜式另含香茅 | CC BY 2.0 |
| vegetable-rice | 蔬菜米饭主菜；套餐小菜未入镜 | CC0 |

## 可重现核对

私有暂存脚本 `make_catalog_manifest.py` 使用先前 13-S01 审计 JSON、固定套餐快照和 30 条种子模板构造映射；命令退出码 0，输出 `images=15, dishes=120, activeDeals=129, excludedInactiveDeals=8`。固定套餐快照 SHA256 `43F365548561164E36A26C46D1E04EE2CC9279007521A1E66C26C8878172D547`，13-S01 审计 JSON SHA256 `6795E9887DCE806FB54B22AEC01E96C034B107E5DC26271524F4FE5038678668`。脚本核对全部照片可解码、尺寸至少 480px、每条实体唯一匹配，若模板数量或活动套餐规模变化则失败而非自动套图。原图字节和生成过程仅在忽略目录，许可证及来源记录进入交付清单。

本步骤按“真实摄影与可见菜品主体匹配、套餐以主菜示意”判定通过；若未来要求证明桂花/乌龙等不可见配方，需由门店提供其实际菜品照片及授权，现有图库照片不能作为该证据。
