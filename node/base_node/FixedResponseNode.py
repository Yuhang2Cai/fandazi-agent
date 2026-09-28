import random
import time

from langchain_core.messages import AIMessage

from states.QueryState import QueryState
from langgraph.types import StreamWriter


hello_res1 = """
您好！我是您的智能小T ^o^ !
作为您的专属的点餐管家，我具备以下能力，能够全方位提升您的用餐体验：
    1. **周围发现美食**：我可以根据您的口味偏好为您精准匹配菜品，并实时为您寻找高性价比的优惠套餐。
    2. **订单贴心跟进**：您可以随时向我询问订单的实时位置、预计送达时间，或者进行催单和简单的售后咨询。
    3. **优惠玩法指引**：我会帮您算清各种满减规则，通过搜索为您找到最划算的用券方案。
    请告诉我您现在的需求，或者直接对我下达指令（例如：‘帮我找找评分高的轻食店’），我很乐意为您效劳٩(๑^o^๑)۶！
    """

hello_res2 = """
嘿，来啦！我是智能小T,你的点餐小管家^ω^。
今天想吃点啥？是纠结不知道吃啥，还是想找个好吃的地方犒劳一下自己？
找吃的这事儿交给我，你只管说口味，我帮你把附近的好店和优惠都扒拉出来。
订单到哪了、啥时候能送到，随时问我，我帮你盯着。
那些复杂的满减、优惠券咋用最划算，我也门儿清，保证帮你省到位。
别客气，有啥需要直接说，我随时都在(✪ω✪) ！
"""

hello_res3 = """
哈喽！我是智能小T，你的外卖小跟班已上线(๑˃̶ᗜ˂̶)و ̑̑！
肚子饿了吗？或者单纯嘴馋了？快跟我说说，我帮你看看附近有啥好吃的。
下单了就放心去忙吧，外卖小哥到哪了，我帮你看着呢，保证不让你饿着肚子等太久。
还有哦，怎么点最省钱，我可是个小机灵鬼，保证帮你把优惠都安排得明明白白。
来吧，告诉我你的想法，或者直接给我下指令，比如“我想吃火锅”“帮我看看有啥优惠”，
我马上行动✧٩(ˊωˋ*)و✧！
"""

hello_res_list = [hello_res1, hello_res2, hello_res3]

def fixed_response_node(state: QueryState, writer: StreamWriter):
    """固定打招呼回复节点"""
    #随机调用一个打招呼回复
    hello_res = random.choice(hello_res_list)

    #模拟流式输出
    full_text = ""
    for char in hello_res:
        full_text += char
        writer({"type": "agent_token", "delta": char})
        time.sleep(0.005)  # 稍微停顿，模拟打字感

    # 更新状态
    return {
        "messages": [AIMessage(content=full_text)]
    }



if __name__ == "__main__":
    query_state = QueryState(user_id="123", query="你是谁", messages=[], current_intent=None)
    res_state = fixed_response_node(query_state)
    print(res_state["messages"][-1]["content"])