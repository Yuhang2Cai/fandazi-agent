from langchain_core.tools import tool

from utils.logger_handler import logger
import json



@tool(description="查询数据库或者redis内部数据,获取订单信息,并返回json格式字符串")
def search_orders(order_id:str)->str:
    """根据传入的订单id,查询数据库或者redis内部数据,获取订单信息,并返回json格式字符串

    Args:
        order_id: 订单id

    Return:
        从数据库或者redis内部数据,获取订单信息,并返回json格式字符串
    """
    logger.info(f"订单ID{order_id}")
    # 模拟订单详细信息
    order_details = {
        "order_id": order_id,
        "status": "已处理",
        "customer_name": "张三",
        "items": [
            {"name": "宫保鸡丁", "quantity": 2, "price": 38.0},
            {"name": "麻婆豆腐", "quantity": 1, "price": 28.0}
        ],
        "total_amount": 104.0,
        "order_time": "2023-10-27 12:30:00",
        "delivery_address": "北京市朝阳区某某街道123号"
    }
    return json.dumps(order_details, ensure_ascii=False)