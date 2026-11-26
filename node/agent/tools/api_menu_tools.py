from langchain_core.tools import tool
import json

from utils.logger_handler import logger


@tool(description="查询数据库或者redis内部数据,获取前10的热点菜品,并返回json格式字符串")
def top_menu():
    """查询数据库或者redis内部数据,获取前10的热点菜品,并返回json格式字符串

    Return:
        从网络上搜索相关信息生成的总结
    """

    # 模拟数据库查询结果
    menu_data = [
        {
            "id": 1,
            "name": "宫保鸡丁",
            "price": 38.0,
            "sales": 1523,
            "category": "川菜"
        },
        {
            "id": 2,
            "name": "麻婆豆腐",
            "price": 28.0,
            "sales": 1456,
            "category": "川菜"
        },
        {
            "id": 3,
            "name": "糖醋里脊",
            "price": 42.0,
            "sales": 1389,
            "category": "鲁菜"
        },
        {
            "id": 4,
            "name": "红烧肉",
            "price": 58.0,
            "sales": 1267,
            "category": "浙菜"
        },
        {
            "id": 5,
            "name": "鱼香肉丝",
            "price": 35.0,
            "sales": 1198,
            "category": "川菜"
        },
        {
            "id": 6,
            "name": "水煮鱼",
            "price": 68.0,
            "sales": 1145,
            "category": "川菜"
        },
        {
            "id": 7,
            "name": "北京烤鸭",
            "price": 128.0,
            "sales": 1089,
            "category": "京菜"
        },
        {
            "id": 8,
            "name": "回锅肉",
            "price": 45.0,
            "sales": 1034,
            "category": "川菜"
        },
        {
            "id": 9,
            "name": "东坡肉",
            "price": 62.0,
            "sales": 987,
            "category": "浙菜"
        },
        {
            "id": 10,
            "name": "辣子鸡",
            "price": 48.0,
            "sales": 945,
            "category": "川菜"
        }
    ]
    return json.dumps(menu_data, ensure_ascii=False)


@tool(description="根据标签查询菜品,并返回json格式字符串")
def search_menu_by_taste(tag:str)->str:
    """根据口味标签查询菜品,并返回json格式字符串

    Args:
        tag: 标签

    Return:
        从数据库或者redis内部数据,获取订单信息,并返回json格式字符串
    """
    logger.info(f"标签{tag}")

    # 模拟数据库查询结果
    menu_data = [
        {
            "id": 101,
            "name": "麻辣香锅",
            "price": 52.0,
            "sales": 876,
            "category": "川菜",
            "tags": ["麻辣", "重口味"]
        },
        {
            "id": 102,
            "name": "酸菜鱼",
            "price": 68.0,
            "sales": 743,
            "category": "川菜",
            "tags": ["酸辣", "鲜香"]
        },
        {
            "id": 103,
            "name": "剁椒鱼头",
            "price": 78.0,
            "sales": 654,
            "category": "湘菜",
            "tags": ["辣", "鲜辣"]
        },
        {
            "id": 104,
            "name": "毛血旺",
            "price": 88.0,
            "sales": 598,
            "category": "川菜",
            "tags": ["麻辣", "重口味"]
        },
        {
            "id": 105,
            "name": "口水鸡",
            "price": 42.0,
            "sales": 521,
            "category": "川菜",
            "tags": ["麻辣", "凉菜"]
        }
    ]

    return json.dumps(menu_data, ensure_ascii=False)
