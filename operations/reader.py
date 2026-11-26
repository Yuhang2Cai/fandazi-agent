"""AG07私有事件目录的有界增量读取，不写业务、不启动线程、不发网络请求。

返回游标供上层与汇总/告警状态一起原子持久化，不能先保存游标再丢弃本批记录。
文件身份、偏移、尾锚点处理轮换和截断，窗口内eventId处理重复复制；能力不足明确报错。
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from operations.events import make_event
from operations.pricing import utc_stamp


MAX_BYTES = 2 * 1024 * 1024
MAX_STATE_BYTES = 1024 * 1024
MAX_SEEN = 4096
"""读取与状态上限；当前窗口超出去重容量必须报告滞后，不丢弃仍适用身份。"""


def _safe_path(path):
    """拒绝整条路径上的链接/重解析点，目标必须属于调用方声明的本机私有根。"""
    for item in (path, *path.parents):
        if item.is_symlink() or getattr(item, 'is_junction', lambda: False)():
            raise ValueError('reader_path_link')


def _state(state, window_start):
    """校验并复制受控状态；窗口只能前进，不能借倒退窗口重放已消费历史。"""
    if state is None:
        return {'version': 'ag07.reader.v1', 'window_start': window_start, 'files': {}, 'seen': {}}
    try:
        if len(json.dumps(state).encode('utf-8')) > MAX_STATE_BYTES:
            raise ValueError()
        if (set(state) != {'version', 'window_start', 'files', 'seen'} or state['version'] != 'ag07.reader.v1'
                or not isinstance(state['files'], dict) or len(state['files']) > 80
                or not isinstance(state['seen'], dict) or len(state['seen']) > MAX_SEEN
                or utc_stamp(window_start) < utc_stamp(state['window_start'])):
            raise ValueError()
        for key, cursor in state['files'].items():
            if (not re.fullmatch(r'\d+:\d+', key) or set(cursor) != {'offset', 'anchor', 'anchor_size'}
                    or type(cursor['offset']) is not int or cursor['offset'] < 0
                    or type(cursor['anchor_size']) is not int or not 0 <= cursor['anchor_size'] <= min(8192, cursor['offset'])
                    or not re.fullmatch('[0-9a-f]{64}', cursor['anchor'])):
                raise ValueError()
        for key, value in state['seen'].items():
            if (not isinstance(key, str) or len(key) > 36 or set(value) != {'stamp', 'hash'}
                    or not re.fullmatch('[0-9a-f]{64}', value['hash'])):
                raise ValueError()
            utc_stamp(value['stamp'])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError('invalid_reader_state') from None
    result = deepcopy(state);result['window_start'] = window_start
    # 仅淘汰本次统计窗口之外的身份；窗口内容量不足不能静默清空去重集合。
    result['seen'] = {key: value for key, value in result['seen'].items()
                      if utc_stamp(value['stamp']) >= utc_stamp(window_start)}
    return result


def _files(root):
    """只枚举本根及最多16个UUID实例目录的五份固定日志，不遍历其他业务目录。"""
    folders = [root]
    for count, child in enumerate(root.iterdir()):
        if count >= 128:raise ValueError('reader_directory_budget')
        if re.fullmatch(r'[0-9a-f]{32}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}', child.name):
            _safe_path(child)
            if child.is_dir():folders.append(child)
    if len(folders) > 16:raise ValueError('reader_instance_budget')
    result=[]
    for folder in sorted(folders):
        for index in range(4,-1,-1):
            path=folder/('events.jsonl' if index==0 else f'events.{index}.jsonl')
            _safe_path(path)
            if path.exists():result.append(path)
    return result


def _object(pairs):
    """JSON重复键有歧义，不能保留最后一值掩盖原事件冲突。"""
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate_json_key')
        result[key]=value
    return result


def read_incremental(root, state, window_start, *, max_bytes=MAX_BYTES):
    """最多读取2MiB安全事件并返回records/state/lag；输入状态不原地修改。

调用方必须控制根目录ACL并原子保存消费结果与返回state。新增/截断文件从零有界读取，
旧数据不在当前窗口则不交给统计。无文件或无新行不代表业务健康。非法证据抛安全原因码。
"""
    root=Path(root)
    if not root.is_absolute():raise ValueError('reader_root_absolute_required')
    if type(max_bytes) is not int or not 1024 <= max_bytes <= MAX_BYTES:raise ValueError('reader_byte_budget')
    start=utc_stamp(window_start);next_state=_state(state,window_start)
    _safe_path(root)
    if not root.is_dir():raise ValueError('reader_root_missing')
    result={'records': [], 'state': next_state, 'bytes_read': 0, 'lag': False,
            'duplicate_events': 0, 'resets': 0, 'capacity_limited': False}
    present=set()
    for path in _files(root):
        # 比较打开前后实际身份，拒绝链接/硬链接以及打开期间目标切换；不读取任意系统文件。
        before=path.stat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:raise ValueError('reader_nonregular_file')
        with path.open('rb') as source:
            opened=os.fstat(source.fileno());_safe_path(path)
            if (opened.st_dev,opened.st_ino)!=(before.st_dev,before.st_ino) or opened.st_ino==0:
                raise ValueError('reader_file_identity_changed')
            identity=f'{opened.st_dev}:{opened.st_ino}';present.add(identity)
            if identity not in next_state['files']:
                next_state['files'][identity]={'offset':0,'anchor_size':0,'anchor':sha256(b'').hexdigest()}
            cursor=next_state['files'][identity];offset=cursor['offset']
            reset=opened.st_size<offset
            # 前一完整行校验纳入同一预算；只校验尾部固定coverage字段会漏掉eventId变化。
            if not reset and cursor['anchor_size']:
                amount=cursor['anchor_size']
                if result['bytes_read']+amount>max_bytes:result['lag']=True;break
                source.seek(offset-amount);anchor=source.read(amount);result['bytes_read']+=len(anchor)
                reset=sha256(anchor).hexdigest()!=cursor['anchor']
            if reset:
                cursor.update(offset=0,anchor_size=0,anchor=sha256(b'').hexdigest());offset=0;result['resets']+=1
            source.seek(offset)
            while source.tell()<opened.st_size:
                remaining=max_bytes-result['bytes_read']
                if remaining<=0:result['lag']=True;break
                # 单行最多8KiB；额外1字节也从本轮剩余预算扣除，防止探测越过硬上限。
                data=source.readline(min(8193,remaining));result['bytes_read']+=len(data)
                if len(data)>8192:raise ValueError('event_line_too_large')
                if not data.endswith(b'\n'):
                    result['lag']=True;break
                try:
                    raw=json.loads(data,object_pairs_hook=_object)
                    if (not isinstance(raw,dict) or raw.get('schemaVersion')!='ag07.ops.v1'
                            or not raw.get('eventId') or not raw.get('utcTime')):
                        raise ValueError()
                    clean=make_event(raw.get('eventType'),raw)
                except (ValueError,TypeError,UnicodeError):
                    raise ValueError('invalid_event_json') from None
                if utc_stamp(clean['utcTime'])>=start:
                    key=clean['eventId'];fingerprint=sha256(json.dumps(clean,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                    existing=next_state['seen'].get(key)
                    if existing is not None:
                        if existing['hash']!=fingerprint:raise ValueError('event_identity_conflict')
                        result['duplicate_events']+=1
                    else:
                        if len(next_state['seen'])>=MAX_SEEN:
                            result.update(lag=True,capacity_limited=True);break
                        next_state['seen'][key]={'stamp':clean['utcTime'],'hash':fingerprint}
                        result['records'].append(clean)
                # 游标只在完整、有效且已纳入处理的行尾前进，未完行/容量不足留到下一次。
                cursor.update(offset=source.tell(),anchor_size=len(data),anchor=sha256(data).hexdigest())
        if result['lag']:break
    # 若本轮因预算提前结束，保留尚未扫描的游标；完整扫描才回收已轮换淘汰的文件身份。
    if not result['lag']:next_state['files']={key:value for key,value in next_state['files'].items() if key in present}
    if len(json.dumps(next_state).encode())>MAX_STATE_BYTES:raise ValueError('reader_state_budget')
    return result
