"""恢复受理活体回执账：绑定原POST、原scope/requestId GET和目标/三版本，不保存鉴权头。

仅安装到r4零模型环境的原HTTPX客户端；观察原请求/响应，不改正文、不追加网络请求。
协议、缺回读或未知地址异常原样阻塞，不能把202字样当成身份正确或业务完成。
"""
import hashlib
import json
import re
import threading
from urllib.parse import unquote


class RecoveryReceiptJournal:
    """每个Spring格独占一份线程安全账本；不跨用户重用请求，也不接收上传成功标记。"""
    def __init__(self):
        """仅保存必要协议锚点；Authorization、JWT、SQL正文和其他响应从不登记。"""
        self._posts={};self._gets=set();self._accepted=set();self._lock=threading.Lock()

    @staticmethod
    def _identity(request):
        """精确解析本地公开恢复路径；其他正常Spring夹具请求不进入恢复账。"""
        if request.url.host!='127.0.0.1' or request.url.port!=8117 or request.url.scheme!='http':
            raise ValueError('零模型恢复客户端拒绝未知网络地址')
        match=re.fullmatch(r'/api/agent/sessions/([^/]+)/tasks/([^/]+)/goal-recoveries(?:/([^/]+))?',request.url.path)
        if not match:return None
        return tuple(unquote(value) if value is not None else None for value in match.groups())

    def request(self,request):
        """发送前登记原scope和有限只读动作，不改输入；重复POST和非法动作直接拒绝。"""
        identity=self._identity(request)
        if identity is None:return
        session,task,request_id=identity
        if request.method=='POST' and request_id is None:
            body=json.loads(request.content)
            fields={'schemaVersion','requestId','goalIds','action','expectedGoalRevision','expectedPlanRevision','expectedEffectVersion'}
            if (set(body)!=fields or body['schemaVersion']!='2.3' or body['action']!='retry_reads'
                    or not isinstance(body['requestId'],str) or not body['requestId']
                    or not isinstance(body['goalIds'],list) or not body['goalIds']
                    or any(not isinstance(item,str) or not item for item in body['goalIds'])
                    or any(type(body[k]) is not int or body[k]<minimum for k,minimum in
                           (('expectedGoalRevision',1),('expectedPlanRevision',1),('expectedEffectVersion',0)))):
                raise ValueError('恢复请求偏离固定输入构造')
            key=(session,task,body['requestId'])
            with self._lock:
                if key in self._posts:raise ValueError('零模型局部不允许重复派发恢复POST')
                self._posts[key]=body

    def response(self,response):
        """在原客户端读取同一响应时核字段；GET只能读取本账中原POST，不能跨scope替代。"""
        request=response.request;identity=self._identity(request)
        if identity is None:return
        session,task,request_id=identity
        if request.method not in ('POST','GET'):raise ValueError('恢复路径方法异常')
        response.read();body=response.json()
        if request.method=='POST':request_id=json.loads(request.content)['requestId']
        key=(session,task,request_id)
        with self._lock:
            original=self._posts.get(key)
            if original is None:raise ValueError('GET不是本scope的原恢复请求')
            expected={'schemaVersion':'2.3','requestId':original['requestId'],'goalIds':original['goalIds'],
                'action':'retry_reads','state':'accepted','goalRevision':original['expectedGoalRevision'],
                'planRevision':original['expectedPlanRevision'],'effectVersion':original['expectedEffectVersion']}
            actual={k:body.get(k) for k in expected} if isinstance(body,dict) else None
            # 规范JSON比较保留布尔/整数差异，不以Python的True==1掩盖错误版本类型。
            if (response.status_code!=(202 if request.method=='POST' else 200)
                    or json.dumps(actual,sort_keys=True)!=json.dumps(expected,sort_keys=True)):
                raise ValueError('原恢复回执的身份/目标/版本或状态不符')
            if request.method=='POST':self._accepted.add(key)
            else:self._gets.add(key)

    def audit(self,expected_count):
        """完整POST和原键GET一一对应才返回安全摘要；不输出scope明文或任何鉴权信息。"""
        with self._lock:
            if (type(expected_count) is not int or expected_count<1 or len(self._posts)!=expected_count
                    or set(self._posts)!=self._accepted or set(self._posts)!=self._gets):
                raise ValueError('恢复POST/原键GET缺失、多余或未确认')
            encoded=json.dumps(sorted(self._posts),ensure_ascii=False).encode()
            return {'posts':len(self._posts),'original_gets':len(self._gets),
                'scope_request_identity_sha256':hashlib.sha256(encoded).hexdigest()}
