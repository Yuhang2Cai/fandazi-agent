"""进程内准入与控制保留的确定性测试；不调用模型，不声明并发容量达标。"""
import asyncio
import importlib
from pathlib import Path
import threading

import pytest


def api():
    """指定缺实现红测，正常依赖异常不当作预期失败。"""
    assert Path('service/admission.py').exists(), '缺少AG07准入许可'
    return importlib.import_module('service.admission')


def test_one_normal_two_controls_and_idempotent_return():
    """普通饱和不阻断合法控制；没有等待队列，重复归还不会释放他人许可。"""
    m=api();gate=m.AdmissionController(enabled=True,clock=lambda:100)
    first=gate.acquire('account-a')
    with pytest.raises(m.AdmissionDenied) as error:gate.acquire('account-b')
    assert error.value.status_code==503 and error.value.retry_after==1
    c1=gate.acquire('account-a',control=True);c2=gate.acquire('account-b',control=True)
    with pytest.raises(m.AdmissionDenied):gate.acquire('account-c',control=True)
    first.close();first.close();assert gate.snapshot()['ordinary']==0
    c1.close();c2.close();assert gate.snapshot()['control']==0


def test_rate_limit_is_per_account_and_failed_capacity_does_not_debit():
    """全局占用拒绝不偷扣另一个账号额度；突发2与60秒最多6都受限。"""
    m=api();now=[100.0];gate=m.AdmissionController(enabled=True,clock=lambda:now[0])
    a=gate.acquire('a')
    with pytest.raises(m.AdmissionDenied):gate.acquire('b')
    a.close();gate.acquire('b').close();gate.acquire('b').close()
    with pytest.raises(m.AdmissionDenied) as error:gate.acquire('b')
    assert error.value.status_code==429 and error.value.retry_after>=1
    for instant in (110,120,130,140):now[0]=instant;gate.acquire('b').close()
    now[0]=150
    with pytest.raises(m.AdmissionDenied):gate.acquire('b')
    now[0]=161;gate.acquire('b').close()


async def _cancelled_caller_keeps_actual_sync_work_lease():
    """取消await不等于同步SDK停了；线程真实退出前普通许可不能归零。"""
    m=api();gate=m.AdmissionController(enabled=True);entered=threading.Event();finish=threading.Event()
    def sdk():
        """用可控线程模拟同步SDK，核心是实际占用，不发网络。"""
        with m.retain_sync_work():entered.set();finish.wait(5)
    async def request():
        """请求拥有者退出后，线程持有独立引用，最终finally只归还一次。"""
        async with gate.acquire('a'):await asyncio.to_thread(sdk)
    task=asyncio.create_task(request())
    assert await asyncio.to_thread(entered.wait,2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert gate.snapshot()['ordinary']==1
    with pytest.raises(m.AdmissionDenied):gate.acquire('b')
    finish.set()
    for _ in range(100):
        if gate.snapshot()['ordinary']==0:break
        await asyncio.sleep(.01)
    assert gate.snapshot()['ordinary']==0


def test_cancelled_caller_keeps_actual_sync_work_lease():
    """使用项目已有事件循环入口，避免依赖未安装的异步测试插件。"""
    asyncio.run(_cancelled_caller_keeps_actual_sync_work_lease())


def test_late_work_cannot_restart_after_owner_cancel():
    """排队线程尚未开始就被取消，晚启动不能借已释放的上下文重新调用SDK。"""
    m=api();gate=m.AdmissionController(enabled=True);lease=gate.acquire('a')
    with lease.bind():
        lease.close()
        with pytest.raises(RuntimeError,match='closed'):
            with m.retain_sync_work():raise AssertionError('不得执行迟到工作')


def test_maintenance_denies_normal_keeps_control_and_bounded_accounts():
    """维护只停止新普通请求，控制/原键核查保留；账号表不会无界增长。"""
    m=api();gate=m.AdmissionController(enabled=True,max_accounts=2,clock=lambda:100)
    gate.acquire('a').close();gate.acquire('b').close()
    with pytest.raises(m.AdmissionDenied):gate.acquire('c')
    gate.set_maintenance(True)
    with pytest.raises(m.AdmissionDenied):gate.acquire('a')
    gate.acquire('a',control=True).close()
    assert gate.snapshot()['maintenance'] is True


def test_disabled_profile_and_invalid_configuration():
    """旧部署默认关闭，不声称已经启用生产保护；非法账号/容量在工作前拒绝。"""
    m=api();gate=m.AdmissionController(enabled=False)
    first=gate.acquire('a');second=gate.acquire('a');first.close();second.close()
    assert gate.snapshot()['enabled'] is False
    with pytest.raises(ValueError):m.AdmissionController(enabled=True,max_accounts=0)
    with pytest.raises(ValueError):gate.acquire('')
