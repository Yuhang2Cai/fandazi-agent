"""AG03真实UI验收转发协议：保留端到端认证与正文，过滤每段连接各自负责的逐跳字段。

只供测试转发层使用，不参与生产意图、上下文或生命周期决策；实际业务响应仍来自Spring。
"""
from collections.abc import Mapping

# 转发层固定保活120秒，覆盖原生Spring的60秒连接口径与单段界面操作间隔；不是请求重试预算。
# 客户端仍不自动重发业务；此常量只配置本任务本机Uvicorn，不能据此宣称外部网络永久可用。
UI_PROXY_KEEP_ALIVE_SECONDS = 120

def forward_headers(headers: Mapping[str, str], *, request: bool) -> dict[str, str]:
    """过滤逐跳响应/请求头，返回独立字典，不修改输入或重新解释身份和业务正文。

    request为True时重建目标Host；为False时正文已被httpx读取/可能解压，长度与编码由
    响应构造器重新计算。Connection声明的自定义逐跳字段也必须删除，不能只列固定头名。
    """
    # 输入规范化仅用于比较头名；保留端到端字段原键和值，不能丢弃认证或缓存校验信息。
    blocked={'connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade'}
    for key, value in headers.items():
        if key.lower()=='connection':blocked.update(token.strip().lower() for token in value.split(','))
    # 每段连接的保活能力由当前服务配置，不能把上游的60秒声明转给仅存活5秒的代理连接。
    blocked.update({'host'} if request else {'content-length','content-encoding'})
    return {key:value for key,value in headers.items() if key.lower() not in blocked}
