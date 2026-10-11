"""Task4 简单推荐流程：复用 RunEngine 的真实 Spring 调用、事件与持久化，不启动 DAG 或业务写入。"""

from service.models import Slots
from pydantic import ValidationError
import uuid


async def recommend_deals(engine, state, request, emit):
    """按明确门店或城市推荐可售套餐；缺少范围时暂停，工具多次调用不改变单目标分类。"""
    slots = state["slots"]
    if engine.context_settings is not None and slots.get('dealId'):
        # 新路径指定套餐无需城市范围，直接读取真实详情；不进入报价、购买或全目录发现。
        result=await engine._call(state,request,emit,'get_deal_detail',{'dealId':slots['dealId']},'正在查询指定套餐')
        await emit('card',{'card':engine._card('deal',result['deal'],'open_deal')})
        await engine._finish(state,emit,'已读取指定套餐，未提供的使用规则不能据此推断。');return
    # 输入校验：可信页面选择可直接提供门店；缺范围时等待城市，不把城市补充误当门店 UUID。
    if engine.context_settings is None and request.context.get("selectedStoreId"):
        slots = {**slots, "storeId": request.context["selectedStoreId"]}
        state["slots"] = slots
    elif engine.context_settings is None and state["phase"] in {"storeId", "cityCode"}:
        value = request.query.strip()
        key = state["phase"]
        # 兼容明确选择门店的完整 UUID；这只是资源格式校验，不是关键词意图分类。
        if key == "cityCode":
            try:
                uuid.UUID(value)
                key = "storeId"
            except ValueError:
                pass
        question = "请提供目录中的城市代码，也可返回目录先选择门店"
        if not value or any(char.isspace() or ord(char) < 32 for char in value):
            await engine._pause(state, emit, "cityCode", question)
            return
        candidate = {**slots, key: value}
        try:
            validated = Slots.model_validate(candidate)
        except ValidationError:
            # 非法或超长补充继续等待，既有品类/门店条件不被污染，工具和模型均不重新调用。
            await engine._pause(state, emit, "cityCode", question)
            return
        slots = validated.model_dump(exclude_none=True)
        state["slots"] = slots
    store_ids = [slots["storeId"]] if slots.get("storeId") else []
    # 仅消费程序已经从当前范围active事实生成的目录字段；原2.0分支仍使用原槽位行为。
    filters={key:value for key,value in state.get('contextFilters',{}).items()
        if key in {'cityCode','category'}} if engine.context_settings is not None else {}
    if store_ids and filters:
        # 已知门店不能绕过本轮新限制。复用后端目录筛选和品类展开，不在Agent猜城市码或品类映射。
        found=await engine._call(state,request,emit,'search_stores',filters,'正在核验门店筛选条件',
            task_id='recommend-deals:context-filters')
        allowed={row['publicId'] for row in found['stores']}
        store_ids=[identifier for identifier in store_ids if identifier in allowed]
        if not store_ids:
            # 后端筛选没有该对象即如实结束，不继续列出不满足条件的套餐并声称已满足限制。
            await engine._finish(state,emit,'没有找到符合当前城市或品类条件的团购套餐')
            return
    if not store_ids:
        city = filters.get('cityCode') or request.context.get("cityCode") or slots.get("cityCode")
        if not city:
            # 套餐发现允许城市级范围；缺城市先追问，用户仍可通过可信页面选择门店，不默认定位。
            await engine._pause(state, emit, "cityCode", "请提供目录中的城市代码，也可返回目录先选择门店")
            return
        payload = {"cityCode": city}
        if slots.get("category"):
            payload["category"] = slots["category"]
        # 经过逐字验证的事实优先，模型漏填同名槽位时仍保留筛选，也不会被页面旧值覆盖。
        payload.update(filters)
        # 规则判断：距离只取 Spring 已验证的坐标；工具输入沿用既有 17 工具契约。
        if request.context.get("latitude") is not None and request.context.get("longitude") is not None:
            payload.update(latitude=request.context["latitude"], longitude=request.context["longitude"])
        found = await engine._call(state, request, emit, "search_stores", payload, "正在查找可选门店")
        # 单次推荐限制三个门店，避免对整个城市逐店调用；顺序沿用后端权威顺序，不假造候选。
        # 专名只在真实门店/品牌字段内匹配，仍沿用 Spring 顺序；没有匹配不推荐其他门店代替。
        keyword = slots.get("keyword", "").strip().casefold()
        candidates = [row for row in found["stores"] if not keyword or any(
            keyword in str(row.get(field, "")).casefold() for field in ("name", "brandName"))]
        store_ids = [row["publicId"] for row in candidates[:3]]
    count = 0
    for store_id in store_ids:
        result = await engine._call(state, request, emit, "list_deal_packages", {"storeId": store_id},
                                    "正在查询团购套餐", task_id="recommend-deals:" + store_id)
        # 结果构造：空数组没有卡片，全部名称、价格、库存和公开 ID 来自真实工具结果。
        for row in result["deals"]:
            await emit("card", {"card": engine._card("deal", row, "open_deal")})
            count += 1
    await engine._finish(state, emit, f"找到 {count} 个团购套餐" if count else "没有找到符合条件的团购套餐")
