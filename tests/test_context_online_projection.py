"""在线检查点投影回归：读取真实规范字段，保留纠正链，不把缺失观测解释为没有限制。

这里只替代SQL连接返回的合成检查点；不调用模型，不修改线上评分或业务状态。
"""
import json
from contextlib import contextmanager
from types import SimpleNamespace
from tests.run_context_online_matrix import state_projection


def database(state):
    """返回受限SQL替身，核对查询仍绑定同一用户和会话，不靠跨用户最新快照取数。"""
    @contextmanager
    def connect():
        """只返回本例单行状态，缺少归属参数时立即失败。"""
        def execute(statement, parameters):
            """保留生产函数发出的归属条件，结果只含事先定义的合成状态。"""
            assert parameters == {'u': 'owner', 's': 'session'}
            return SimpleNamespace(scalar_one_or_none=lambda: json.dumps(state))
        yield SimpleNamespace(execute=execute)
    return SimpleNamespace(connect=connect)


def test_projection_reads_canonical_constraints_and_correction_lineage():
    """实际字段contextConstraints优先；替换操作、旧事实引用和作用范围不能在投影时丢失。"""
    fact=dict(field='city_code',operation='replace',value='上海',status='active',scope='current_run',
              goal_ref=None,supersedes='prior-fact',source_refs=['source:0'])
    state=dict(runId='run',intent='store_recommendation',contextConstraints=[fact],
               contextConditions=[{'field':'city_code','value':'错误旧字段'}])
    projected=state_projection(database(state),'owner','session')
    assert projected['conditions']==[fact]


def test_missing_constraint_projection_is_unobserved():
    """旧协议或未解释路径缺该字段时保持None，不能伪装成已核对且没有限制的空列表。"""
    projected=state_projection(database({'runId':'run','intent':'greeting'}),'owner','session')
    assert projected['conditions'] is None
