"""AG07自有子进程私有管道的父侧协议；一次发送、有界回读，失败后禁止续发。

输出文件只在已核私有目录内，半份JSON等待同一回执；不把文件出现当作命令成功。
"""
import json
from pathlib import Path
import time
import uuid
import psutil


class PrivateControl:
    """绑定亲自创建的OwnedProcess和私有目录；不接管任意PID或外部HTTP管理端口。"""
    def __init__(self,owned,root,*,profile='operations'):
        """初始化只核私有目录，命令前另核实时PID/创建时间/完整argv。"""
        from operations.local_files import verify_private
        # 配置仅来自受信父驱动；07旧操作集合不变，UI两端各自最小授权，不能混用。
        profiles={'operations':('status','maintenance_on','maintenance_off','bridge'),
                  'ui_agent':('status','enable_models'),
                  'ui_spring':('status','hold_ordinary','release_ordinary','bind_session')}
        if profile not in profiles:raise ValueError('unregistered_control_profile')
        self.operations=profiles[profile];self.limit=64 if profile=='operations' else 32
        self.owned=owned;self.root=Path(root);verify_private(self.root)
        self.sent=0;self.failed=False

    def request(self,operation,*,payload=None,timeout=15):
        """固定白名单内发送一次JSON；返回真实子进程结果，异常后保持通道失败状态。"""
        if self.failed:raise ValueError('control_channel_failed')
        if (operation not in self.operations
                or isinstance(timeout,bool) or not isinstance(timeout,(int,float)) or not 0<timeout<=60
                or self.sent>=self.limit):raise ValueError('invalid_private_control_request')
        if operation=='bridge':
            if not isinstance(payload,dict) or payload.get('op') not in (
                    'database','seed','directory','goalProjection','goalRecoveryRead','admit'):
                raise ValueError('unregistered_bridge_operation')
        elif operation=='bind_session':
            if (not isinstance(payload,dict) or set(payload)!={'userId','sessionId'} or type(payload['userId']) is not int or payload['userId']<=0
                    or not isinstance(payload['sessionId'],str) or str(uuid.UUID(payload['sessionId']))!=payload['sessionId']):
                raise ValueError('invalid_binding_payload')
        elif payload is not None:raise ValueError('unexpected_private_payload')
        process=self.owned.process
        if process is None or process.poll() is not None:raise ValueError('owned_process_not_running')
        actual=psutil.Process(process.pid)
        if actual.create_time()!=self.owned.created or actual.cmdline()!=self.owned.command:
            raise ValueError('owned_process_identity_changed')
        command={'id':uuid.uuid4().hex,'op':operation}
        if payload is not None:command['payload']=payload
        encoded=(json.dumps(command,ensure_ascii=True,separators=(',',':'))+'\n').encode()
        if len(encoded)>65536:raise ValueError('private_control_byte_budget')
        path=self.root/(command['id']+'.json');deadline=time.monotonic()+timeout
        # 发送之前消费次数；后续仅回读同一文件，绝不重发维护或准备操作。
        self.sent+=1
        try:
            process.stdin.write(encoded);process.stdin.flush()
            while time.monotonic()<deadline:
                if process.poll() is not None:raise ValueError('control_process_exited')
                if path.exists():
                    if path.is_symlink() or path.stat().st_size>1024*1024:raise ValueError('unsafe_control_reply')
                    try:value=json.loads(path.read_text(encoding='utf-8'))
                    except json.JSONDecodeError:
                        # 受信写者仍在发布同一份JSON；等待有界，不以部分字节判成功。
                        time.sleep(.025);continue
                    if not isinstance(value,dict) or value.get('status')!='ok' or set(value)!={'status','result'}:
                        raise ValueError('private_control_rejected')
                    return value['result']
                time.sleep(.025)
            raise TimeoutError('private_control_deadline')
        except BaseException:
            self.failed=True;raise
