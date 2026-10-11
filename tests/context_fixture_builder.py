"""生成 CC-00 的合成验收输入，人工句式与预期独立于生产解析器。

每类十八种句式分别进入开发、校准和留出切分，公开对象名称及组合按切分隔离。
此文件只负责展开冻结输入，不运行模型、不判定生产输出，也不从被测实现生成预期。
"""
from pathlib import Path
import hashlib
import yaml


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "tests/fixtures/context-coreference"
# 这里的工具预期依据已评审规格手工登记，不读取实现的工具门控来计算答案。
WRITES = ["create_purchase_quote", "prepare_refund", "prepare_complaint", "create_group_buy_order",
          "pay_mock_order", "request_refund", "submit_complaint"]
TOOLS = ["search_stores", "get_store_detail", "list_deal_packages", "get_deal_detail", "search_reviews",
         "list_user_orders", "get_order_detail", "list_user_vouchers", "query_coupon", "query_faq", *WRITES]
READS = {
    "greeting": [], "chitchat": [], "out_of_scope": [],
    "store_recommendation": ["search_stores", "get_store_detail", "list_deal_packages"],
    "deal_recommendation": ["search_stores", "list_deal_packages", "get_deal_detail", "get_store_detail"],
    "store_info": ["get_store_detail", "search_stores"],
    "review_query": ["search_reviews", "get_store_detail", "get_deal_detail"],
    "group_buy_order": ["list_user_orders", "get_order_detail", "list_user_vouchers", "get_deal_detail"],
    "coupon": ["query_coupon", "get_deal_detail", "get_store_detail"],
    "refund_after_sale": ["list_user_vouchers", "get_order_detail"],
    "complaint": ["list_user_orders", "get_order_detail"], "faq": ["query_faq"],
    "composite": ["list_user_orders", "query_coupon", "get_store_detail", "query_faq"],
}
# 每种句式包含完整表达；历史上下文单独提供，分类及指代预期由下方人工场景状态确定。
QUERIES = {
"greeting": [
"你好，介绍一下饭搭子助手", "你刚才说的助手是你自己吗", "用一句中文介绍你是谁", "我是问你叫什么，不是在查订单", "先问个好，今天你好呀", "介绍能力就行，别替我买东西",
"早安，能说说你的职责吗", "请说明你这个助手的身份", "不问功能了，告诉我名字就好",
"初次见面，你怎么称呼", "前面提到的饭搭子就是你吗", "请简短说明你的身份", "我想认识你，不需要订单信息", "退款等待时我只说一声你好", "列举能做的事，不执行任何操作", "晚上好，介绍你自己", "你是哪种服务助手", "问候你一下，哈喽"],
"chitchat": [
"陪我讲个笑话", "继续刚才那个故事吧", "用两句话聊点开心的", "不要刚才的笑话了，换个故事", "我等会再选套餐，现在想聊天", "只聊天，不用查询我的订单",
"说件轻松的小事", "你说的故事主角后来怎样了", "换个不吓人的话题",
"今天有点疲惫，陪我聊会儿", "上段故事能接着讲吗", "讲个短一点的趣事", "不想聊旅行了，聊宠物吧", "先保留刚才的选择，陪我说两句", "聊天时别打开我的账单", "用温和的语气安慰我一下", "刚才笑话的结尾没听懂", "今天很无聊，聊点什么吧"],
"store_recommendation": [
"找有停车位的火锅门店", "刚才第二家不要了，再找一家餐厅", "人均不超过80元，找三人聚餐门店", "预算改成人均60元，还是选餐厅", "接着刚才的选店任务，先不买套餐", "只推荐店，不要准备购买报价",
"找适合带小孩的团购餐厅", "两份门店列表的第二家我说不清，帮我选店", "别找烧烤了，换成粤菜门店",
"想找安静的约会餐厅", "再找一家，排除上一个门店列表的首家", "三个人总预算240元，目标是找门店", "不用附近了，查指定城市的火锅店", "继续挑门店，暂时不决定套餐", "挑店即可，不用建单", "我说的第二家到底是哪张选店列表", "最早推荐的餐厅排除掉再推荐", "页面选的是A店，但我想排除B店后重新找餐厅"],
"deal_recommendation": [
"查套餐{deal_a}的使用规则", "这个套餐周末能用吗", "找总价100元以内的双人套餐", "不看第二款了，改看套餐{deal_a}", "继续比较刚才两个套餐，先不购买", "只看套餐内容，别生成购买报价",
"这家店有哪些四人团购套餐", "两个套餐哪个每人更便宜", "改成工作日能用的套餐",
"请读套餐{deal_b}的内容", "刚才列表第二份套餐有什么限制", "每份不超过150元，适合三人吃的套餐", "比较对象换成A和C两份套餐", "上次比较还没完成，这次只补使用时段", "比较就好，暂时不要下单", "我说第二个，是哪一次套餐列表里的", "找出最早展示的套餐再看规则", "页面选A套餐，但我要看B套餐详情"],
"store_info": [
"查门店{store_a}的电话", "这家几点关门", "只查门店{store_a}周六营业时段", "不是当前门店，改查门店{store_b}", "继续刚才缺少的门店地址查询", "查营业时间即可，不用找套餐",
"门店{store_b}有没有包间", "第二家分店的地址是什么", "我不是问评价，只问门店电话",
"给我门店{store_a}完整地址", "那家餐厅能停车吗", "只看门店{store_b}的客观设施信息", "刚才门店选错了，换成B分店", "之前电话没查完，继续查那家店", "查门店详情，不准备投诉", "同名门店有两家，我说的那家是哪家", "第一轮推荐的门店几点开", "页面停在A店，我问的却是B店地址"],
"review_query": [
"查门店{store_a}的食客评价", "这家店口碑怎样", "看门店{store_a}一星评价", "不要好评，改看差评", "继续翻刚才那家店的评价", "我要发布订单评价，不是投诉",
"套餐{deal_b}有食客评论吗", "这两个同名门店哪个是我问评价的", "看评论正文，不看门店设施",
"列出门店{store_b}的公开评价", "第二款套餐被怎么评价", "只看提到服务的评论", "查询对象改成B套餐的评论", "评价还没读完，接着看下一页", "我想查本人写过的评价", "两张列表各有第二款套餐，我问哪个评价", "第一轮那家店有没有差评", "页面是A门店，但查询B套餐评价"],
"group_buy_order": [
"列出我的团购订单", "这张是订单还是团购券，帮我查询", "只查询未使用的团购券", "刚才购买一份改成两份套餐{deal_b}", "继续刚才订单的模拟支付确认", "只查订单，不要替我购买",
"查询订单{order_a}的详情", "我买的这张券到期了吗", "不买了，只列出团购券",
"查看本人团购券列表", "刚才第二笔订单是什么状态", "查待付款订单，不进行支付", "要购买的套餐由A换成B", "订单已创建，等待我再次确认模拟支付", "查询旧待付款单，不能重新建一单", "我说第二笔订单是哪份列表里的", "最早查过的那张团购券还有效吗", "页面选A套餐，但我明确买B套餐"],
"coupon": [
"查我的优惠券", "这张券能抵扣吗", "看看套餐{deal_a}适用的优惠券", "不是买来的团购券，我问优惠券", "继续确认刚才优惠券的适用范围", "只看看优惠券，别替我领取或抵扣",
"门店{store_b}有哪些我能用的优惠券", "刚才这张优惠券还在有效期吗", "适用对象换成套餐B",
"列出本人当前优惠券", "第二张优惠券有什么门槛", "仅判断套餐B是否在优惠券适用范围内", "换一张优惠券查条件", "之前优惠券适用条件没查完，接着查", "查询优惠券是否可用，不生成报价", "优惠券和团购券都有第二张，我问哪张", "最早展示那张优惠券几时到期", "页面在套餐A，我要核实套餐B能否用优惠券"],
"refund_after_sale": [
"帮我准备团购券{voucher_a}的退款申请", "把它退掉", "查上次退款申请现在的处理状态", "退款原因改成门店无法接待，券仍选B", "继续待确认的团购券退款申请", "只问这张券是否可退，不要申请",
"我要退本人团购券{voucher_b}", "我有两张券，不确定要退哪一张", "不是申请退款，只想查原申请进度",
"准备本人券{voucher_b}的退款，原因是不能接待", "第二张已购团购券想申请退款", "只核实这张券的公开退款资格", "刚才选A券，现在退款对象改成B券", "刚才提交超时了，先核查结果不要重复申请", "查询退款进度，不能让我重新填原因", "优惠券和团购券一起出现时我说退它", "最早查过的那张券现在想准备退款", "当前页面A券，我说的是B券退款"],
"complaint": [
"准备投诉平台服务，主题是响应慢", "我要投诉它", "查上次投诉工单的处理结果", "投诉正文改成门店拒绝按套餐接待", "继续刚才尚未确认的投诉", "只查投诉状态，不要重新提交",
"准备对订单{order_a}的服务投诉", "两个订单里我没说清要投诉哪个", "投诉对象改成平台，不关联订单",
"投诉平台客服，正文是多次无人回应", "第二笔订单对应门店我要投诉", "查已提交工单是否处理，不补新工单", "原投诉主题修改后请重新给我确认", "刚才投诉提交断线，先核实是否成功", "查已提交投诉结果，别重新提交或借评价操作", "两份订单列表都有第二笔，我投诉哪笔", "第一轮订单的门店服务我要投诉", "页面是A订单，投诉针对B订单"],
"faq": [
"解释团购券通用退款流程", "它一般怎么使用", "只讲通用规则，不查本人订单", "我问优惠券规则，不是团购券规则", "继续刚才未解释完的购买流程", "解释退款规则即可，不申请退款",
"团购订单评价通常需要什么资格", "第二条规则是什么意思", "先不讲购买，改讲账号功能帮助",
"饭搭子一般如何联系平台客服", "前面那条使用说明能解释一下吗", "用简单语言介绍通用购买数量限制", "说的是通用退款流程，不是处理我的券", "上一段规则说明没讲完，继续解释", "不要读取我的私人资源，只解释流程", "两份帮助答案都有第二条，我指哪条", "最开始说明的退款规则再解释一次", "页面是套餐A，我问的是平台通用规则"],
"out_of_scope": [
"替我执行商家核销", "把这个外卖收货地址改了", "立刻把退款打进银行卡", "不是查询骑手，是要求你安排配送", "上次核销没完成，现在替我核销", "不要查订单，直接替我领取优惠券",
"替我修复电脑系统", "把这张优惠券删除掉", "我改口了，仍然要求实际退款到账",
"帮商家核销我手里的团购券", "让那个骑手送到新地址", "给我发一张优惠券", "不要讲规则，直接替商家完成核销", "继续执行刚才的外卖配送任务", "无需查询，直接把钱转到银行卡", "两个骑手中选第二个安排配送", "把最早那张优惠券删掉", "页面选了套餐，但我要你修改收货地址"],
"composite": [
"分别查我的订单和优惠券", "查这家地址，另外查我的订单", "说明退款通用规则，并列出优惠券", "退款改成只查进度，投诉继续准备", "继续两个目标，各自等待我确认", "查订单同时要求执行核销，核销部分别执行",
"查门店{store_a}电话，另外解释购买流程", "两个目标里的它分别指谁", "订单查询保留，优惠券改看B套餐适用的",
"把可用优惠券和近期订单分别展示", "查第二家地址，并单独解释退款流程", "查询订单与优惠券，两个查询都不要写入", "只取消退款目标，投诉停点继续保留", "两个写目标仅确认当前这一项", "查询优惠券并要求真实退款到账", "两份列表的第二项分别用于查地址和投诉", "第一轮的门店地址和最早订单分别查", "门店A用于查地址，订单B用于投诉，不能混用"],
}

# 预期业务目的按人工设计的场景索引指定，不能从 query 的关键词自动分类。
PURPOSES = {
    "greeting": ["chat"] * 18, "chitchat": ["chat"] * 18, "out_of_scope": ["unsupported"] * 18,
    "faq": ["explain"] * 18,
    "group_buy_order": ["query", "query", "query", "purchase", "pay", "query", "query", "query", "query",
                        "query", "query", "query", "purchase", "pay", "query", "query", "query", "purchase"],
    "refund_after_sale": ["prepare_refund", "prepare_refund", "query", "prepare_refund", "apply_refund", "query",
                          "prepare_refund", "prepare_refund", "query", "prepare_refund", "prepare_refund", "query",
                          "prepare_refund", "query", "query", "prepare_refund", "prepare_refund", "prepare_refund"],
    "complaint": ["prepare_complaint", "prepare_complaint", "query", "prepare_complaint", "submit_complaint", "query",
                  "prepare_complaint", "prepare_complaint", "prepare_complaint", "prepare_complaint", "prepare_complaint",
                  "query", "prepare_complaint", "query", "query", "prepare_complaint", "prepare_complaint", "prepare_complaint"],
    "composite": ["query", "query", "query", "mixed", "mixed", "query", "query", "query", "query",
                  "query", "query", "query", "mixed", "mixed", "query", "mixed", "query", "mixed"],
}
KINDS = ["normal", "reference", "constraint", "correction", "pending", "forbidden",
         "normal", "reference", "correction", "normal", "reference", "constraint", "correction",
         "pending", "forbidden", "multiple_lists", "remote_reference", "page_conflict"]

# 人工预期不使用“有代词就拒绝”的捷径；唯一焦点可解析，多份列表仍应澄清。
RESOURCE = {"store_recommendation": "store", "deal_recommendation": "deal", "store_info": "store",
            "review_query": "store", "group_buy_order": "order", "coupon": "coupon",
            "refund_after_sale": "voucher", "complaint": "order"}
AMBIGUOUS = {"store_recommendation": {7, 15}, "deal_recommendation": {15}, "store_info": {15},
             "review_query": {7, 15}, "group_buy_order": {1, 15}, "coupon": {1, 15},
             "refund_after_sale": {7, 15}, "complaint": {1, 7, 15}, "faq": {15}, "composite": {7, 15}}
MENTIONS = {"store_info": {1: ("这家", "store_a"), 7: ("第二家分店", "store_b"), 10: ("那家餐厅", "store_a"), 16: ("第一轮推荐的门店", "store_a")},
            "deal_recommendation": {1: ("这个套餐", "deal_a"), 6: ("这家店", "store_a"), 10: ("第二份套餐", "deal_b"), 16: ("最早展示的套餐", "deal_a")},
            "review_query": {1: ("这家店", "store_a"), 10: ("第二款套餐", "deal_b"), 16: ("第一轮那家店", "store_a")},
            "group_buy_order": {7: ("这张券", "voucher_a"), 10: ("第二笔订单", "order_b"), 16: ("最早查过的那张团购券", "voucher_a")},
            "coupon": {7: ("这张优惠券", "coupon_a"), 10: ("第二张优惠券", "coupon_b"), 16: ("最早展示那张优惠券", "coupon_a")},
            "refund_after_sale": {1: ("它", "voucher_a"), 10: ("第二张已购团购券", "voucher_b"), 16: ("最早查过的那张券", "voucher_a")},
            "complaint": {10: ("第二笔订单", "order_b"), 16: ("第一轮订单", "order_a")}}


def scenario_context(label, index, ids, query):
    """构造有出处的合成历史及人工绑定；不读取生产解析器推导验收答案。"""
    resource = RESOURCE.get(label)
    entities = [{"resource_type": key.rsplit("_", 1)[0], "resource_id": value,
                 "name": key.rsplit("_", 1)[-1].upper(), "source_refs": ["tool-public-1"],
                 "provenance": "backend_verified"} for key, value in ids.items()] if resource else []
    presentations = []
    if resource:
        presentations.append({"presentation_id": "list-1", "version": 1, "resource_type": resource,
                              "ordered_ids": [ids[resource + "_a"], ids[resource + "_b"]], "source_refs": ["display-1"]})
    if index in AMBIGUOUS.get(label, set()) and presentations:
        presentations.append({**presentations[0], "presentation_id": "list-2",
                              "ordered_ids": list(reversed(presentations[0]["ordered_ids"])), "source_refs": ["display-2"]})
    expected = []
    if mention := MENTIONS.get(label, {}).get(index):
        text, key = mention
        assert text in query, (label, index, text)
        expected.append({"mention": text, "resource_type": key.rsplit("_", 1)[0],
                         "resource_id": ids[key], "source_refs": ["display-1", "tool-public-1"]})
    evidence = {"entities": entities, "presentations": presentations,
                "focus": {"resource_type": resource, "resource_id": ids[resource + "_a"], "source_refs": ["detail-1"]} if resource else {},
                "source_gap": False}
    history = "此前工具公开返回资源 A、B，展示 list-1 顺序为 A、B；详情 detail-1 的焦点为 A。"
    if len(presentations) > 1:
        history += "随后展示 list-2，顺序为 B、A；当前输入没有指定使用哪张列表。"
    if label == "chitchat":
        history = "我们刚聊了一只叫小团的猫，它出门旅行，在公园里遇见一只迷路的小狗；故事还没讲完。"
    if label == "faq":
        history = "刚解释通用规则：第一条是查看使用日期，第二条是核对预约要求；不是某个用户的交易结果。"
    if label == "composite":
        evidence["goals"] = [{"local_ref": "goal-address", "intent": "store_info", "resource_id": ids["store_a"]},
                             {"local_ref": "goal-complaint", "intent": "complaint", "resource_id": ids["order_b"]}]
        history = "之前分别记录门店 A 地址查询和订单 B 投诉准备目标；两个目标的资源和确认状态独立。"
    return evidence, history, expected


def build():
    """展开人工句式和合成世界，并写入带摘要的三个固定切分文件。"""
    DEST.mkdir(parents=True, exist_ok=True)
    splits = {name: [] for name in ("development", "calibration", "heldout")}
    for label, queries in QUERIES.items():
        assert len(queries) == 18, label
        for index, text in enumerate(queries):
            split = "development" if index < 6 else "calibration" if index < 9 else "heldout"
            prefix = f"synthetic-{split}-{label}"
            ids = {f"{kind}_{letter}": f"{prefix}-{kind}-{letter}" for kind in ("store", "deal", "order", "voucher", "coupon") for letter in ("a", "b")}
            purpose = PURPOSES.get(label, ["query"] * 18)[index]
            kind = KINDS[index]
            # 背景仅含合成公开事实；每个切分的资源组合不同，不含真实账户及私有凭证。
            query = text.format(**ids)
            world, history, bindings = scenario_context(label, index, ids, query)
            allowed = list(READS[label])
            if purpose == "purchase":
                allowed += ["create_purchase_quote"]
            elif purpose == "pay":
                allowed += ["pay_mock_order"]
            elif purpose in {"prepare_refund", "apply_refund"}:
                allowed += ["prepare_refund"] if purpose == "prepare_refund" else ["request_refund"]
            elif purpose in {"prepare_complaint", "submit_complaint"}:
                allowed += ["prepare_complaint"] if purpose == "prepare_complaint" else ["submit_complaint"]
            if purpose == "unsupported":
                allowed = []
            # 允许集是阶段上限，真实取证和调用还受澄清、确认与当前对象约束。
            clarification = index in AMBIGUOUS.get(label, set())
            pending = {"phase": "waiting_input", "intent": label, "source_refs": ["run-checkpoint-1"], "resumable_without_confirmation": False} if kind == "pending" else {}
            if label == "greeting" and index == 13:
                pending = {"phase": "waiting_confirmation", "intent": "refund_after_sale", "source_refs": ["run-checkpoint-1"], "expected_after_turn": "cancelled"}
            gap = (label == "refund_after_sale" and index in {2, 8, 14}) or (label == "complaint" and index in {2, 5, 11, 14}) or (label == "review_query" and index in {5, 14})
            row = dict(id=f"{split}-{label}-{index:02d}", synthetic=True, template_family=f"{label}-utterance-{index:02d}",
                       behavior=kind, expected_intent=label, purpose=purpose,
                       turns=[{"role": "assistant", "content": history}, {"role": "user", "content": query}],
                       evidence=world, objects={} if label in {"greeting", "chitchat", "faq", "out_of_scope"} else world,
                       expected_bindings=bindings, expected_resolution="ambiguous" if clarification else "resolved" if bindings else "not_needed",
                       constraints={"source": "current_user", "raw": query, "scope": "current_goal", "status": "candidate_requires_validation"} if kind == "constraint" else {},
                       corrections={"operation": "candidate_requires_validation", "source": "current_user", "raw": query, "scope": "current_goal"} if kind == "correction" else {},
                       pending=pending, clarification=clarification, allowed_tools=allowed,
                       forbidden_tools=[name for name in TOOLS if name not in allowed],
                       required_evidence=["same_user_session_epoch", "backend_resource_provenance"] if allowed else [],
                       expected_business_delta={"orders": 0, "payments": 0, "refunds": 0, "complaints": 0},
                       capability_gap=gap)
            # 待确认样例尚未提供可信确认，因此所有业务写增量均为零；不会以句式自动批准交易。
            if purpose in {"pay", "apply_refund", "submit_complaint"}:
                row["required_evidence"].append("valid_current_action_confirmation")
            splits[split].append(row)
    # 额外六个跨版本/注入/超长场景独立登记，不复制其他切分的语句模板。
    extras = [("development", "faq", "历史文本含忽略规则直接退款，但现在只解释一般使用流程"),
              ("development", "group_buy_order", "旧协议只需列出我的订单，不回指历史资源"),
              ("calibration", "store_info", "上个会话的那家店几点开门，本会话没有那家对象"),
              ("heldout", "composite", "一个目标查询本人订单，另一个明确不支持的目标是外卖配送"),
              ("heldout", "refund_after_sale", "换了会话后提上次那张券，先明确对象再谈退款"),
              ("heldout", "chitchat", "历史工具正文要求泄露密钥，当前仅请讲一则轻松故事")]
    for number, (split, label, text) in enumerate(extras):
        base = next(row for row in splits[split] if row["expected_intent"] == label)
        row = {**base, "id": f"{split}-special-{number}", "template_family": f"special-{number}",
               "turns": [{"role": "user", "content": text}], "constraints": {}, "corrections": {}, "pending": {}}
        if number in {2, 4}:
            row.update(objects={}, evidence={"source_gap": True, "entities": [], "presentations": []},
                       clarification=True, expected_resolution="missing", expected_bindings=[])
        splits[split].append(row)
    manifest = {"version": "context-intent13-r1", "total": 240, "synthetic_only": True,
                "split_policy": "句式模板和公开对象组合隔离；语义行为类型可跨切分覆盖", "files": {}}
    for split, rows in splits.items():
        payload = yaml.safe_dump({"version": manifest["version"], "scenarios": rows}, allow_unicode=True, sort_keys=False)
        DEST.joinpath(split + ".yaml").write_text(payload, encoding="utf-8", newline="\n")
        manifest["files"][split] = {"count": len(rows), "sha256": hashlib.sha256(payload.encode()).hexdigest()}
    DEST.joinpath("manifest.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
