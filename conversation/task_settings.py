"""AG03部署配置：新2.2任务默认关闭，与AG02可信上下文开关联合校验。"""
import os
from pathlib import Path
import yaml


def load_task_settings(context_settings,path=None):
    """只读受控部署文件；未知版本/非布尔开关/缺AG02前置明确拒绝，不半装配新语义。"""
    path=Path(path or os.getenv('TASK_LIFECYCLE_CONFIG') or Path(__file__).resolve().parents[1]/'config/task_lifecycle.yaml')
    value=yaml.safe_load(path.read_text(encoding='utf-8'))
    if not isinstance(value,dict) or value.get('version')!='ag03-r2':raise ValueError('任务配置版本无效')
    lifecycle=value.get('task_lifecycle',{})
    if set(lifecycle)!={'enabled'} or type(lifecycle['enabled']) is not bool:raise ValueError('任务开关必须为明确布尔值')
    if lifecycle['enabled'] and not all(context_settings['features'][key] for key in ('collect_events','inject_context','deterministic_binding','model_binding')):
        raise ValueError('任务执行须先装配全部AG02可信上下文能力')
    return value
