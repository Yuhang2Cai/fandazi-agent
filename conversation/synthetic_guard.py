"""CC-10合成网络边界：模型指代只处理部署者明确登记的本地合成会话，默认拒绝。

该白名单只用于本轮合成验收，不代表生产留存或真实用户历史发送授权。依赖显式
部署环境、任务数据库地址和忽略目录清单；请求文本不能新增白名单或切换环境。
"""
from pathlib import Path
import copy,json,os,re


class SyntheticBindingGuard:
    """逐次核对合成scope和本地数据库；缺文件或不匹配抛ValueError，必须早于HTTP调用。"""
    def __init__(self,settings,database_url,source):
        """保存受控部署配置、连接元数据和清单路径；不读取或公开数据库密码。"""
        self.settings=copy.deepcopy(settings);self.database_url=database_url
        if not source:raise ValueError('合成模型白名单未配置')
        self.source=Path(source)
        self._read()

    def _read(self):
        """清单可由验收驱动追加已创建的合成scope；未知字段及非本地数据库拒绝。"""
        if (self.settings.get('environment')!='synthetic' or self.settings.get('retention',{}).get('synthetic_only') is not True
                or os.getenv('CONVERSATION_SYNTHETIC_ONLY')!='1'):
            raise ValueError('模型指代仅允许显式合成环境')
        try:value=json.loads(self.source.read_text(encoding='utf-8'))
        except (OSError,ValueError) as error:raise ValueError('合成模型白名单不可用') from error
        if set(value)!={'purpose','database','scope_keys'} or value['purpose']!='cc10_synthetic_only':raise ValueError('合成白名单格式非法')
        url=self.database_url;expected={'host':url.host,'port':url.port,'name':url.database}
        if url.host not in {'127.0.0.1','localhost'} or url.database!='dianping_intent' or value['database']!=expected:
            raise ValueError('合成模型数据库不匹配')
        keys=value['scope_keys']
        if not isinstance(keys,list) or any(not isinstance(key,str) or re.fullmatch(r'[0-9a-f]{64}',key) is None for key in keys):
            raise ValueError('合成scope白名单非法')
        return frozenset(keys)

    def verify(self,scope):
        """只有已明确登记的完整user/session/epoch摘要可发送；其他scope不能借同用户越界。"""
        if scope.key not in self._read():raise ValueError('会话未登记为本轮合成验收')
