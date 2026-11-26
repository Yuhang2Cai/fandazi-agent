"""AG07已创建订单的最后两段续验前置；只核已有事实，禁止把已完成写再次执行。"""
import json
import xml.etree.ElementTree as ET
from tests.ag07_operations.ui_facts import verify_order,verify_resume
from tests.ag07_operations.ui_paused import normalize


def verify_post_order(expected_scope,actual_scope,original_orders,previous,current,receipt):
    """核同一已提交订单、原键回执与未支付停点；返回原执行行，不产生任何请求。"""
    old=normalize(previous);now=normalize(current)
    # 两个已登记读取器对JSON列的返回形态不同；只解析明确的工具结果列，不忽略字段差异。
    # 原始证据保持不动，非法JSON继续抛错；普通字符串、业务状态和执行键不做有损清洗。
    for facts in (old,now):
        for row in facts.get('tools',[]):
            if isinstance(row.get('result_json'),str):row['result_json']=json.loads(row['result_json'])
    verify_resume(expected_scope,actual_scope,old,now)
    execution=verify_order(original_orders,now)
    # 会话打开只读取历史；任何授权、上下文或工具账本变化都需先单独查清，不能自动继续。
    for key in ('orders','grants','tasks','runs','tools'):
        if old[key]!=now[key]:raise ValueError('post_order_facts_changed')
    state=now['runs'][0]['snapshot'];order=next(x for x in now['orders'] if x.get('idempotency_key')==execution['execution_key'])
    if (state.get('action')!='pay_mock_order' or state.get('phase')!='confirmation'
        or state.get('prepared',{}).get('orderId')!=order['public_id'] or state.get('slots',{}).get('quantity')!=2
        or now['tasks'][0].get('pending_command_id') is not None
        or state.get('inFlightWrite') or state.get('uncertain')):
        raise ValueError('post_order_stop_changed')
    grants=now['grants'];purchase=[g for g in grants if g['action']=='CREATE_GROUP_BUY_ORDER'];payment=[g for g in grants if g['action']=='PAY_MOCK_ORDER']
    if (len(grants)!=4 or len(purchase)!=3 or len(payment)!=1
        or sum(bool(g['consumed']) for g in purchase)!=1
        or sum(bool(g['revoked']) and not g['consumed'] for g in purchase)!=2
        or payment[0]['consumed'] or payment[0]['resource_id']!=order['public_id']):
        raise ValueError('post_order_grants_changed')
    if receipt.get('state')!='committed' or receipt.get('resources',{}).get('orderId')!=order['public_id']:
        raise ValueError('post_order_receipt_mismatch')
    return execution


def verify_page(xml):
    """实际会话恢复须显示176元待支付卡，旧确认不可用；不以助手措辞推断已提交。"""
    if '\ufffd' in xml:raise ValueError('post_order_ui_encoding')
    root=ET.fromstring(xml)
    if root.tag!='hierarchy' or root.get('source')!='maestro-json':raise ValueError('post_order_ui_source')
    nodes=list(root.iter('node'));prefix='com.fandazi.app:id/'
    meta=[n for n in nodes if n.get('resource-id')==prefix+'agent_order_meta']
    amounts=[n for n in nodes if n.get('resource-id')==prefix+'agent_order_amount']
    actions=[n for n in nodes if n.get('resource-id')==prefix+'agent_order_action']
    if (not any(n.get('text','').startswith('待支付') for n in meta)
        or not any(n.get('text')=='合计 ¥176.00' for n in amounts)
        or not any(n.get('text')=='旧确认已失效' and n.get('enabled')=='false' for n in actions)
        or any(n.get('text')=='确认' and n.get('enabled')=='true' for n in actions)):
        raise ValueError('post_order_ui_state')
