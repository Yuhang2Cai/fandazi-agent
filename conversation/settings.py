"""会话功能配置入口：默认关闭生产新增留存，异常配置拒绝启用。

依赖受控 YAML，不接受用户聊天字段切换开关；模型预算的具体合法性另由预算模块校验。
"""
from pathlib import Path
import os
import yaml


def load_settings(path=None):
    """读取部署指定配置或本仓默认；未知开关、非布尔值及未授权生产留存抛 ValueError。"""
    default=Path(__file__).resolve().parents[1]/"config/conversation_context.yaml"
    source=Path(path or os.getenv("CONVERSATION_CONTEXT_CONFIG") or default)
    settings=yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(settings,dict) or settings.get("version")!="context-intent13-r1":
        raise ValueError("上下文配置版本不受支持")
    features=settings.get("features",{})
    required={"collect_events","inject_context","deterministic_binding","model_binding"}
    if set(features)!=required or any(type(value) is not bool for value in features.values()):
        raise ValueError("上下文开关配置不完整或类型错误")
    if any(features[key] for key in required-{"collect_events"}) and not features["collect_events"]:
        raise ValueError("上下文注入及绑定必须有可信事件采集")
    # 已填写的模型入口启动即核验，空配置保持离线开发可用，但不能启用相应模型路径。
    profiles=settings.get('budget',{}).get('profiles',{})
    if not isinstance(profiles,dict):raise ValueError('模型预算 profiles 必须是映射')
    from conversation.budget import load_profile
    for callsite in profiles:load_profile(settings,callsite)
    if features['deterministic_binding'] and not features['inject_context']:
        raise ValueError('确定性绑定必须接入统一上下文执行门控')
    if features['inject_context']:
        # 启动即核验每个实际入口，不等首个退款/复合请求才发现模型窗口缺失。
        for callsite in ('fast_classify','heavy_classify','slot_extract','plan','reply','summary'):
            load_profile(settings,callsite)
    if features['model_binding']:
        # 显式启用仍限定合成部署，并须匹配真实校准/首次留出及当前源码，不能单改开关。
        if (settings.get('environment')!='synthetic' or settings.get('retention',{}).get('synthetic_only') is not True
                or os.getenv('CONVERSATION_SYNTHETIC_ONLY')!='1'):
            raise ValueError('模型绑定仅允许显式合成验收环境')
        if not features['inject_context'] or not features['deterministic_binding']:
            raise ValueError('模型指代须先装配规则及统一上下文')
        from conversation.quality import validate_release
        release=validate_release(default.parents[1],settings.get('quality',{}).get('release_ref'))
        profile=load_profile(settings,'coreference')
        if profile.model_dump()!=release['profile']:raise ValueError('指代模型预算与通过证据不符')
    if features["collect_events"]:
        # 草案期限尚非生产授权；只能在明确的合成部署窗口启用，不从业务文本猜环境。
        if settings.get("environment")!="synthetic" or settings.get("retention",{}).get("synthetic_only") is not True:
            raise ValueError("真实用户新增留存尚未授权，仅允许合成环境")
        if os.getenv("CONVERSATION_SYNTHETIC_ONLY")!="1":
            raise ValueError("启用采集需要显式合成部署标记")
    return settings
