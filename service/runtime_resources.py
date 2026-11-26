"""AG06应用资源所有权：可信连接配置、业务/管理分池和统一幂等关闭。

本模块不保存用户身份、正文、结果或权限结论。客户端延迟创建，启动中途失败时
已经登记的资源也由同一owner回收；借用客户端的业务包装器不能自行关闭它。
"""
import asyncio
from http.cookiejar import CookieJar,DefaultCookiePolicy
import inspect
from pathlib import Path

import httpx
import yaml


def load_resource_settings(path=None):
    """读取部署YAML，返回独立配置；未知键、非法限额及历史超时变更均抛ValueError。"""
    target=Path(path) if path is not None else Path(__file__).resolve().parents[1]/'config/runtime_resources.yaml'
    try:
        data=yaml.safe_load(target.read_text(encoding='utf-8'))
        if not isinstance(data,dict) or set(data)!={'schema_version','business','authority','readonly','streaming'} or data['schema_version']!='ag06-resources-r1':
            raise ValueError('资源配置结构不合法')
        # 只允许正整数，空闲不能超过连接总量；超时是行为约束，不允许配置静默缩短。
        for kind,timeout in [('business',20),('authority',5)]:
            pool=data[kind]
            if not isinstance(pool,dict) or set(pool)!={'max_connections','max_keepalive_connections','timeout_seconds'}:
                raise ValueError('资源池字段不合法')
            if any(type(value) is not int or value<=0 for value in pool.values()):raise ValueError('资源池限额必须为正整数')
            if pool['max_keepalive_connections']>pool['max_connections'] or pool['timeout_seconds']!=timeout:
                raise ValueError('资源池空闲或超时约束不合法')
        read=data['readonly'];caps={'per_run_limit':3,'global_limit':16,'max_waiters':64,'queue_timeout_seconds':5}
        if not isinstance(read,dict) or set(read)!={'enabled',*caps} or type(read['enabled']) is not bool:
            raise ValueError('只读调度配置字段不合法')
        if any(type(read[key]) is not int or not 0<read[key]<=cap for key,cap in caps.items()):
            raise ValueError('只读调度参数不能超过冻结上限')
        if read['per_run_limit']>read['global_limit']:raise ValueError('单run限额不能高于全局限额')
        stream=data['streaming']
        # 完成/断线另有信号，不允许0变成无界Queue，也不接受布尔或字符串绕过条数上限。
        if not isinstance(stream,dict) or set(stream)!={'queue_capacity'} or type(stream['queue_capacity']) is not int or not 0<stream['queue_capacity']<=64:
            raise ValueError('事件容量必须为1至64的整数')
        return data
    except (OSError,yaml.YAMLError,TypeError,KeyError) as error:
        raise ValueError('资源配置不可用') from error


class _NoIdentityCookies(DefaultCookiePolicy):
    """内部服务只认逐请求JWT；共享连接不得积累或转发跨用户Cookie身份。"""
    def set_ok(self,cookie,request):
        """拒绝响应Cookie落入共享池，避免用户甲状态被后续用户乙复用。"""
        return False

    def return_ok(self,cookie,request):
        """即使外部误注入Cookie，也不允许自动作为身份附加到内部请求。"""
        return False


def create_http_client(base_url,kind,*,transport=None,settings=None):
    """创建无默认身份的受控httpx池；仅复用TCP连接，每次请求仍须设置自己的JWT及围栏。"""
    settings=load_resource_settings() if settings is None else settings
    if kind not in {'business','authority'}:raise ValueError('未知资源池类型')
    pool=settings[kind]
    # 每次请求独立收紧剩余等待，不能修改共享池默认值导致并发用户互相缩短或放宽预算。
    from service.request_deadline import limit_async_http_timeout
    return httpx.AsyncClient(base_url=base_url,transport=transport,trust_env=False,
        timeout=pool['timeout_seconds'],cookies=CookieJar(policy=_NoIdentityCookies()),
        event_hooks={'request':[limit_async_http_timeout]},
        limits=httpx.Limits(max_connections=pool['max_connections'],max_keepalive_connections=pool['max_keepalive_connections']))


def validate_borrowed_client(base_url,client):
    """借用池必须绑定同一受信后端；不匹配时在签发或发送身份之前拒绝，不改写地址。"""
    if client is not None and str(httpx.URL(base_url)).rstrip('/')!=str(client.base_url).rstrip('/'):
        raise ValueError('借用连接池地址与受信后端不一致')


class RuntimeResources:
    """唯一应用owner，延迟建立两类HTTP池，按逆创建顺序关闭登记资源和连接。"""
    def __init__(self,base_url,*,settings_path=None):
        """校验可信地址/配置，不发网络；资源仅由own登记，不推断第三方对象的归属。"""
        self.base_url=base_url.rstrip('/');self.settings=load_resource_settings(settings_path)
        self._pools={};self._owned={};self._closed=False;self._close_task=None

    def _pool(self,kind):
        """首次访问在事件循环调度点前建立唯一客户端；关闭后不再创建新池。"""
        if kind not in self._pools:
            if self._closed:raise RuntimeError('应用资源已关闭')
            self._pools[kind]=create_http_client(self.base_url,kind,settings=self.settings)
        return self._pools[kind]

    @property
    def business(self):
        """返回只供业务工具使用的32/16池；不与管理核查共享连接配额。"""
        return self._pool('business')

    @property
    def authority(self):
        """返回权威管理专用8/4池；不承载模型或普通工具读取。"""
        return self._pool('authority')

    @property
    def readonly(self):
        """返回服务共享调度器或可信串行回退；不根据每次用户请求创建独立全局许可。"""
        config=self.settings['readonly']
        if not config['enabled']:return None
        if 'readonly_scheduler' not in self._owned:
            from service.readonly_scheduler import ReadonlyScheduler
            self.own('readonly_scheduler',ReadonlyScheduler(per_run_limit=config['per_run_limit'],global_limit=config['global_limit'],
                max_waiters=config['max_waiters'],queue_timeout=config['queue_timeout_seconds']))
        return self._owned['readonly_scheduler']

    def own(self,name,resource):
        """登记本次装配创建的对象或关闭回调并原样返回；同一名称不得改绑不同资源。"""
        if self._closed:raise RuntimeError('应用资源已关闭')
        if name in self._owned and self._owned[name] is not resource:raise ValueError('资源名称重复绑定')
        self._owned[name]=resource
        return resource

    async def _close_all(self):
        """即使某个关闭失败也继续回收其他资源，最终传播首次异常，不产生业务补偿。"""
        errors=[];seen=set()
        for resource in [*reversed(list(self._owned.values())),*reversed(list(self._pools.values()))]:
            if id(resource) in seen:continue
            seen.add(id(resource))
            try:
                close=getattr(resource,'aclose',None)
                if close is not None:await close()
                else:
                    close=getattr(resource,'close',resource if callable(resource) else None)
                    if close is not None:
                        result=await asyncio.to_thread(close)
                        if inspect.isawaitable(result):await result
            except Exception as error:errors.append(error)
        if errors:raise errors[0]

    async def aclose(self):
        """幂等关闭；调用者取消不取消资源清理，同一owner不重复关闭借用方的属性别名。"""
        if self._close_task is not None and self._close_task.done():return
        if self._close_task is None:
            self._closed=True
            self._close_task=asyncio.create_task(self._close_all())
        await asyncio.shield(self._close_task)
