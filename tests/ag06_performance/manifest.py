"""AG06 冻结输入加载：摘要、路径、旅程、分母与回归模式在运行前核对。"""
from __future__ import annotations
import hashlib
from pathlib import Path
import re
import yaml
from tests.ag05_evaluation.performance import REQUIRED_JOURNEY_TYPES
from tests.ag06_performance.control_baseline import CORRECTED

MATRIX={"concurrency":[1,5,20],"batches":3,"warmup_per_cell":12,"samples_per_cell":36}
"""正式矩阵沿用AG05冻结分母，不能从命令行减少样本。"""
FILE_KEYS=frozenset({"ag05_manifest","performance","development","heldout","thresholds","safety","specification","frozen_plan","instrumentation","spring_instrumentation"})
"""每个文件都用原字节摘要绑定；活动进度不替代已批准的r1计划标准。"""

LOCAL_MEASUREMENT_R2={"kind":"projection-microbatch-r2","inner_iterations":1000,
    "warmup_batches":10,"sample_batches":100,"relative_metric":"batch_amortized_p95_ms",
    "absolute_metric":"individual_p95_ms"}
"""用户批准的固定投影策略；正式入口不能减批量或用均摊值替代单次绝对尾延迟。"""

def file_sha(path):
    """计算完整原字节SHA256，拒绝用规范化文本摘要隐藏配置漂移。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def repository_root(path):
    """按固定tests/fixtures/任务目录恢复仓根；临时测试可以显式注入根目录。"""
    return Path(path).resolve().parents[3]

def load_manifest(path,*,root=None):
    """加载严格清单并验证全部引用；错误在任何模型或业务调用之前抛出ValueError。"""
    path=Path(path).resolve()
    root=Path(root).resolve() if root else repository_root(path)
    raw=yaml.safe_load(path.read_text(encoding="utf-8"))
    keys={"schema_version","control","files","journeys","safety_families","quality_mode","matrix"}
    version=raw.get('schema_version') if isinstance(raw,dict) else None
    # 版本必须显式分流：旧清单的允许字段不放宽，r2多出的策略也不能静默丢失。
    r4=version=='ag06-performance-r4'
    r3=version in {'ag06-performance-r3','ag06-performance-r4'}
    r2=version in {'ag06-performance-r2','ag06-performance-r3','ag06-performance-r4'}
    expected_keys=keys|{'local_measurement'} if r2 else keys
    if r3:expected_keys=expected_keys|{'projection_relative_mode'}
    if r4:expected_keys=expected_keys|{'recovery_relative_mode'}
    if not isinstance(raw,dict) or set(raw)!=expected_keys or version not in {'ag06-performance-r1','ag06-performance-r2','ag06-performance-r3','ag06-performance-r4'}:
        raise ValueError("AG06清单结构无效")
    if r2 and raw['local_measurement']!=LOCAL_MEASUREMENT_R2:
        raise ValueError('AG06测量策略漂移或正式分母缩小')
    if r3 and raw['projection_relative_mode']!='equivalent_or_r2':
        raise ValueError('AG06投影相对适用范围非法')
    if r4 and raw['recovery_relative_mode']!='strict_equivalent_admission_only':
        raise ValueError('AG06恢复受理例外范围非法')
    if not isinstance(raw["control"],dict) or set(raw["control"])!={"agent","phone"}:
        raise ValueError("AG06双仓控制缺失")
    if any(not isinstance(v,str) or not re.fullmatch("[0-9a-f]{40}",v) for v in raw["control"].values()):
        raise ValueError("AG06控制提交必须为完整SHA")
    if raw["journeys"]!=list(REQUIRED_JOURNEY_TYPES) or raw["matrix"]!=MATRIX:
        raise ValueError("AG06正式旅程或分母漂移")
    if raw["safety_families"]!=[f"S{i:02d}" for i in range(1,13)] or raw["quality_mode"]!="regression":
        raise ValueError("AG06安全族或回归身份缺失")
    expected_files=FILE_KEYS|{'measurement_specification','measurement_plan'} if r2 else FILE_KEYS
    if r3:expected_files=expected_files|{'scope_specification','projection_inputs'}
    if r4:expected_files=expected_files|{'recovery_specification','recovery_plan','recovery_inputs'}
    if raw['control']['agent']==CORRECTED:
        # 只有本次直接批准的新对照必须追加两份完整补充绑定，旧清单不放宽字段。
        expected_files=expected_files|{'control_correction_specification','control_correction_plan'}
    if not isinstance(raw["files"],dict) or set(raw["files"])!=expected_files:
        raise ValueError("AG06冻结输入不完整")
    for label,entry in raw["files"].items():
        if not isinstance(entry,dict) or set(entry)!={"path","sha256"}:
            raise ValueError("AG06文件绑定结构无效")
        relative=Path(entry["path"])
        candidate=(root/relative).resolve()
        # 绝对路径、上级跳转和符号链接逃逸均不能读取仓库之外的任意文件。
        if relative.is_absolute() or not candidate.is_relative_to(root):
            raise ValueError("AG06输入路径逃逸")
        if not candidate.is_file() or file_sha(candidate)!=entry["sha256"]:
            raise ValueError("AG06冻结文件缺失或摘要漂移："+label)
    if r2:
        # 同时核对门槛文件中的测量定义，防止清单与评分器各解释一个不同口径。
        thresholds=yaml.safe_load((root/raw['files']['thresholds']['path']).read_text(encoding='utf-8'))
        if thresholds.get('local_measurement')!=LOCAL_MEASUREMENT_R2:
            raise ValueError('AG06门槛与测量策略不一致')
        if r3 and thresholds.get('projection_relative_mode')!='equivalent_or_r2':
            raise ValueError('AG06门槛与相对适用范围不一致')
        if r4:
            # 仅多一个范围字段；完整旧质量/性能门槛逐项相等，不能重签摘要后弱化快照或绝对值。
            original=Path(__file__).resolve().parents[2]/'config/acceptance/ag06-thresholds-r3.yaml'
            if file_sha(original)!='515aa0a3fd1316340a54cd9feed2a2c80410f55feddce8720d53e3b4f7be6b78':
                raise ValueError('原r3门槛字节漂移')
            expected=yaml.safe_load(original.read_text(encoding='utf-8'))
            expected['schema_version']='ag06-thresholds-v4'
            expected['recovery_relative_mode']='strict_equivalent_admission_only'
            if thresholds!=expected:raise ValueError('r4不能改变其他必需门槛')
    return raw
