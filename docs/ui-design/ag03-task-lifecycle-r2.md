# AG03 r2 任务对话设计确认稿

当前状态：**八个可编辑完整Frame已绘制并视觉检查，用户于2026-10-12明确确认全部8屏为TL-07实现与验收基线；TL-07已按步骤验收并精确提交，八屏实际截图及限定复用范围见[验收报告](../verification/ag03-task-lifecycle/2026-10-12-tl-07-acceptance.md)，最终固定条件性能另由TL-10验收。**

前置Agent `bb04b985a37952e616928a56807e8fe5a076212c`，Phone `22117e5dc11fd7d40ad5ea3f8ab514154b892140`。本次同一主Agent执行，无另派设计或验收Agent。依据r2规格第8节及实施计划TL-07.1，具体新Frame确认后才进入XML；已批准技术方案不冒充新视觉稿已确认。

[Figma设计总览](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-3)，页面`237:2`：`12 AG03任务对话 · 待确认`。每个状态仍是393×852完整页面，总览只是审阅容器，不替代单屏Frame。

| 完整界面 | Figma节点 | 确认状态 |
|---|---|---|
| AG03-A 当前任务与停点 | [237:7](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-7) | 用户已确认 |
| AG03-B 暂停任务列表 | [237:71](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-71) | 用户已确认 |
| AG03-C 任务交接处理中 | [237:140](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-140) | 用户已确认 |
| AG03-D 需要核查 | [237:199](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-199) | 用户已确认 |
| AG03-E 历史确认已失效 | [237:259](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-259) | 用户已确认 |
| AG03-F 恢复后的新确认 | [237:323](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-323) | 用户已确认 |
| AG03-G 歧义时选择任务 | [237:395](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-395) | 用户已确认 |
| AG03-H 插问结束返回停点 | [237:459](https://www.figma.com/design/FxsWKGs10z7BL1MhFAOqFN?node-id=237-459) | 用户已确认 |

![AG03八屏设计总览](ag03-task-lifecycle-r2.png)

## 行为与界面对应

- 当前任务条固定在聊天头部下方，显示公开标题、实际等待字段/未完成事项和可用操作；消息列表在其下滚动。原输入区和首页/AI助手/订单/我的四项导航保留。
- 任务列表明确区分已暂停与已结束。暂停任务通过显式ID选择恢复，最多5项；终态只有查看入口，不提供恢复。长列表滚动，不挤压聊天输入区。
- 交接处理中禁用重复控制及业务确认，按原requestId查询同一命令；等待不伪造交接成功，不重新发业务文本。
- 需要核查只提供只读状态重查，结果不明不重试退款/建单/支付。读取到权威结果后才按服务端状态显示操作。
- 历史确认可读且明确失效，按钮禁用；恢复只回原停点。新的准备和有效确认来自当前task/run/代次/事件，点击新确认后才执行业务。
- 多个暂停候选时先选任务，不默认最近任务；选择前不填槽、不发业务工具。
- 显式“然后回来”只在插问成功且目标版本/焦点仍有效时恢复原任务；展示原未完成事项，不自动提交业务。原始插问及返回指令保留在历史，不用子请求替换用户原句。
- 冷启动、换账号、事件游标过期先只读重载；加载期间控件不具执行资格。无当前任务时沿用已确认聊天基线；任务事件更新不自动滚动或覆盖新账号。

设计中的订单、金额、原因和任务标题均为合成视觉示例，不会写入Android作为业务兜底。运行时必须来自Spring真实接口及公开事件。

## 复用与实际检查

原已确认基线`56:2`未修改；字体沿用Noto Sans SC，背景/正文/次级文案/珊瑚橙及间距/圆角绑定现有Design Tokens。原聊天未使用组件实例，已核对组件页；代码中未配置Code Connect。现有Button/Primary复用为本轮三状态操作组件`236:8`；缺失Task/StatusCard和Button/Secondary搜索无匹配，只新增本轮所需状态卡`236:9`，不改原组件。

最终总览441个后代节点：78 Frame、171 Text、112 Rectangle、40 Ellipse、40 Instance；没有完整UI图片填充，全部界面以可编辑文本、图标、组件和层级组成。8屏内容区高度364/488/330/330/390/516/480/490，均小于615；字体族检查只有Noto Sans SC。卡片标题/正文复用Compare/Body、状态复用Compare/Caption，实际样式ID见[设计台账](ag03-task-lifecycle-r2.json)。实例多行内容保留显式安全高度，Android须按wrap_content动态排版，不按合成文案写死高度。

首版总览横向容器高度1造成截图塌缩；修正counterAxisSizingMode后总览1716×1800。第二版发现多行用户文字与卡片重叠，已定向修复文字高度并重新截图；当前图逐屏核对无明显重叠、缺失核心区或截断。下载通道TLS失败，改用Figma内嵌截图；本地证据`.runtime/ag03-task-lifecycle/tl07`保留首次图、最终图及台账。PNG SHA256 `ee40659790e91fae8793d086a3eaa923899731ef671abc91e377f24e1b1bf754`。

上述为用户确认前的设计检查历史：当时尚未构建/安装APK，TL-07.1等待确认。用户确认记录见下节；后续已实施XML及实际设备验收，最新进度以TL-07单独验收报告为准，设计检查本身不算APK通过。

## 用户确认记录

2026-10-12，用户对八屏节点237:7/71/140/199/259/323/395/459回复：“确认这 8 个界面，继续 TL-07 开发和验收”。确认范围为本稿八屏及既定r2行为；不代表APK验收或允许合入master。基线截图及Figma节点保持，后续文案从真实服务读取。
