"""AG07零模型故障窗口网络守卫，仅允许已登记回环服务/双源/新恢复目标和自有代理。

父与Python子进程都必须显式安装；只修改当前进程socket，不改变宿主代理/网络或其他任务。
"""
from contextlib import contextmanager
import socket


PORTS=frozenset((13371,13372,13373,13374,18071,18072,18073,18074,18075))
"""源双库、恢复双库、源/恢复Chroma、两应用及单自有故障代理；不是任意localhost许可。"""


def validate_destination(address):
    """连接或DNS前拒绝非登记字面地址；支持底层库传bytes地址，不接受名称回退。"""
    if (not isinstance(address,tuple) or len(address)!=2
            or address[0] not in ('127.0.0.1',b'127.0.0.1')
            or type(address[1]) is not int or address[1] not in PORTS):
        raise ValueError('ag07_unregistered_destination')


@contextmanager
def local_only():
    """整个独占驱动进程持续拦截同步/异步连接；结束恢复函数但不扩展任何预算。"""
    original=socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo
    def connect(sock,address):
        """普通socket也必须先核范围。"""
        validate_destination(address);return original[0](sock,address)
    def connect_ex(sock,address):
        """非阻塞连接不能绕过同步检查。"""
        validate_destination(address);return original[1](sock,address)
    def resolve(host,port,*args,**kwargs):
        """禁用外部模型DNS，避免仅拦截HTTP却产生外部请求。"""
        validate_destination((host,port));return original[2](host,port,*args,**kwargs)
    socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo=connect,connect_ex,resolve
    try:yield
    finally:socket.socket.connect,socket.socket.connect_ex,socket.getaddrinfo=original


@contextmanager
def guarded_runner():
    """先创建Windows asyncio自唤醒管道，再将应用装配/运行/关闭全部置于同一网络守卫。

只在尚未装配业务对象前调用标准Runner.get_loop；不豁免任何业务随机端口或外部DNS。
"""
    import asyncio
    runner=asyncio.Runner()
    runner.get_loop()
    with local_only():
        try:yield runner
        finally:runner.close()
