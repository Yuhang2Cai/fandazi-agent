"""AG06动作注册：必需阶段不能被选样或伪造命令绕过。"""
from pathlib import Path
from tests.acceptance.models import load_policy,load_task_manifest
import pytest
ROOT=Path(__file__).resolve().parents[2]

def test_every_ag06_action_is_trusted_and_mandatory():
    """任务清单只引用受信动作ID，完整阶段保留，禁止把AG05性能豁免继承进来。"""
    path=ROOT/"config/acceptance/tasks/ag06-latency-resources.yaml"
    assert path.is_file(),"缺少AG06受信动作清单"
    policy=load_policy(ROOT/"config/acceptance/verification-policy.yaml")
    task=load_task_manifest(path,ROOT/"config/acceptance/task-manifest.schema.yaml",policy)
    expected={"acceptance.ag06-manifest","preflight.ag06-runtime","acceptance.ag06-driver-guards",
        "unit.ag06-metrics","unit.ag06-resources","unit.ag06-snapshots","unit.ag06-readonly","unit.ag06-streaming",
        "integration.ag06-components","live.ag06-safety","ui.ag06-journey","quality.ag06-regression",
        "performance.ag06-local","performance.ag06-online","regression.ag06-final","build.ag06-isolated","delivery.ag06-close"}
    assert expected<=set(task.mandatory_actions)
    assert all(policy.actions[key].repository in {"agent","phone"} for key in expected)
    assert policy.actions["performance.ag06-online"].parameters["module"]=="tests.ag06_performance.cli"


def test_r2_actions_bind_r2_manifest_without_changing_other_projects():
    """版本化策略保留旧任务重放；新AG06动作实际解析到r2且不影响其他任务动作。"""
    from tests.ag06_performance.cli import parser
    policy_path=ROOT/'config/acceptance/verification-policy-ag06-r2.yaml'
    task_path=ROOT/'config/acceptance/tasks/ag06-latency-resources-r2.yaml'
    assert policy_path.exists() and task_path.exists(),'缺少r2受信策略与任务清单'
    policy=load_policy(policy_path)
    original=load_policy(ROOT/'config/acceptance/verification-policy.yaml')
    task=load_task_manifest(task_path,ROOT/'config/acceptance/task-manifest.schema.yaml',policy)
    assert set(task.mandatory_actions)==set(load_task_manifest(
        ROOT/'config/acceptance/tasks/ag06-latency-resources.yaml',ROOT/'config/acceptance/task-manifest.schema.yaml',original).mandatory_actions)
    for key,value in policy.actions.items():
        if 'ag06' not in key:
            assert value==original.actions[key]
        elif value.handler=='python_module':
            args=parser().parse_args(list(value.parameters['arguments']))
            assert args.manifest.as_posix()=='tests/fixtures/ag06-latency-resources/manifest-r2.yaml'


def test_r3_registered_actions_preserve_mandatory_scope_and_other_tasks():
    """r3适用性只通过显式新版本进入，不能少一个必需动作或改变其他任务命令。"""
    from tests.ag06_performance.cli import parser
    original=load_policy(ROOT/'config/acceptance/verification-policy.yaml')
    policy=load_policy(ROOT/'config/acceptance/verification-policy-ag06-r3.yaml')
    first=load_task_manifest(ROOT/'config/acceptance/tasks/ag06-latency-resources.yaml',ROOT/'config/acceptance/task-manifest.schema.yaml',original)
    current=load_task_manifest(ROOT/'config/acceptance/tasks/ag06-latency-resources-r3.yaml',ROOT/'config/acceptance/task-manifest.schema.yaml',policy)
    assert set(current.mandatory_actions)==set(first.mandatory_actions)
    for key,value in policy.actions.items():
        if 'ag06' not in key:assert value==original.actions[key]
        elif value.handler=='python_module':
            args=parser().parse_args(list(value.parameters['arguments']))
            assert args.manifest.as_posix()=='tests/fixtures/ag06-latency-resources/manifest-r3.yaml'
