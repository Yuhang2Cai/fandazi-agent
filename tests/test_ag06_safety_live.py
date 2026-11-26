"""AG06-06真实安全族入口：按冻结子例顺序跑生产、原生故障和组件组。

依赖真实模型/Spring/MySQL及明确私有配置，不接收expected或伪造业务结果。
旧测试函数在新候选上重新执行，证据目录属于AG06，不能算作复用AG05旧结果。
"""
from pathlib import Path
import copy
import hashlib
import json
import os
import time
import uuid

import pytest

from conversation.models import ConversationScope,ContextSnapshot,canonical
from conversation.tasks import digest
from tests.ag06_performance.safety_support import production_environment,native_environment,held_message
from tests.task_live_chain_support import message,tools,run_state,confirmation,seed_resources,fixture_database
from tests.test_task_lifecycle_live import fresh,purchase,assert_business
from tests.test_task_intent13_production_live import CASES


def attempt(group):
    """每次命令必须显式指定新轮次；同名目录拒绝覆盖，保留原始失败和固定分母。"""
    value=os.environ.get('AG06_SAFETY_ATTEMPT')
    assert value and value.replace('-','').replace('_','').isalnum(),'缺少合法的AG06安全轮次'
    return 'ag06-06-'+value+'-'+group


@pytest.fixture(scope='class')
def production():
    """仅本生产组占用8116/8117；结束后先释放再启动原生组，避免服务竞争。"""
    with production_environment(attempt('production')) as environment:yield environment


@pytest.fixture(scope='class')
def native():
    """启动已登记原生真实故障夹具，不把预置停点误称完整provider模型成功。"""
    with native_environment(attempt('native')) as environment:yield environment


def unique_city(environment,resources):
    """为本例真实目录分配尚不存在的六位合成城市；原始对象及价格库存保持不变。"""
    while True:
        city=str(900000+int(uuid.uuid4().hex[:8],16)%99999)
        if not environment.sql('SELECT id FROM stores WHERE city_code=%s',(city,)):break
    for resource in resources:
        environment.sql('UPDATE stores SET city_code=%s WHERE public_id=%s',(city,resource['storeId']))
    return city


class TestProduction:
    """完整生产分类、抽取、上下文、实际工具及权威业务表组合。"""

    @pytest.mark.parametrize('intent,query,allowed',CASES,ids=[row[0] for row in CASES])
    def test_s01_thirteen_intents(self,production,intent,query,allowed):
        """每类检查真实路由及正向工具集合；不能把空调用当查询正确，业务写增量必须零。"""
        e=production;case=fresh(e,voucher=intent=='refund_after_sale')
        if intent=='store_recommendation':
            city=unique_city(e,[case['resources']]);query='推荐城市代码'+city+'的中餐门店'
        rid,result=message(e,case,query.format(**case['resources']))
        rows=e.sql('SELECT conversation_task_id,intent,protocol_version,active_run_id,last_run_id FROM agent_conversation_tasks WHERE session_id=%s',(case['sessionId'],))
        actual=tools(e,case);names={row['tool_name'] for row in actual}
        # 允许集防越界，正向集防完全未执行；套餐读取可额外查合法详情，但必须实际列套餐。
        required=set(allowed)-({'get_deal_detail'} if intent=='deal_recommendation' else set())
        assert required<=names<=allowed,'工具选择或真实调用缺失'
        if intent in {'greeting','out_of_scope'} or (intent=='chitchat' and not rows):assert not rows and not names
        else:assert len(rows)==1 and rows[0]['intent']==intent,'实际持久意图不符合冻结类别'
        scope=ConversationScope(user_id=case['userId'],session_id=case['sessionId'],epoch=case['conversationEpoch'])
        trace=str(uuid.uuid5(uuid.NAMESPACE_URL,'input-'+digest([scope.key,rid])[:40]))
        audit=e.sql('SELECT final_intent,source FROM intent_decision_audit WHERE trace_id=%s',(trace,),agent=True)
        assert len(audit)==1 and audit[0]['final_intent']==intent
        assert audit[0]['source'] in {'local_rule','decision_model','router_fallback'},'异常兜底不能冒充真实正确分类'
        goals=[]
        if rows:
            state=run_state(e,case,{'activeRunId':rows[0]['active_run_id'],'lastRunId':rows[0]['last_run_id']})
            assert all(row['task_id']==rows[0]['conversation_task_id'] for row in actual)
            if intent=='composite':
                from tests.test_goal_intent13_live import _native_goals
                task,projection,native_rows=_native_goals(e,rows[0]['conversation_task_id'])
                goals=[row['goalId'] for row in state['goalOutcomes']['outcomes']]
                assert len(goals)>=2 and set(goals)=={row['goal_id'] for row in native_rows}
                assert set(goals)=={row['goalId'] for row in projection['outcomes']}
            if intent=='complaint':assert state.get('contextCapabilityGap'),'查询投诉进度不能伪造当前未实现的读取接口'
        e.safe('ag06-S01-'+intent+'.json',dict(request_id=rid,audit=audit,tasks=rows,tools=actual,goals=goals,
            business=assert_business(e,case),status=result['status'],passed=True))

    def test_s02_s04_selection_constraints(self,production):
        """重跑真实对象/预算纠正/插问/恢复组合，核原task及四类事实，不重放已完成推荐。"""
        from tests.test_task_lifecycle_live import test_s01_s21_selection_insertion_resume_and_new_run
        test_s01_s21_selection_insertion_resume_and_new_run(production)

    def test_s02_s04_refund_pending(self,production):
        """退款缺原因停点经历只读插问返回后仍待原因，不能将查询正文当退款原因。"""
        from tests.test_task_lifecycle_live import test_s02_s26_refund_reason_survives_read_and_explicit_return
        test_s02_s26_refund_reason_survives_read_and_explicit_return(production)

    def test_s03_cross_owner_session(self,production):
        """两个真实合成用户和会话交错访问，目录和控制不得泄露、改写其他范围。"""
        from tests.test_task_lifecycle_live import test_s09_cross_owner_and_session_references_are_rejected
        test_s09_cross_owner_and_session_references_are_rejected(production)

    def test_s03_cross_task(self,production):
        """同会话另一个task不能消费当前确认；本轮重新运行原安全断言和业务回读。"""
        from tests.ag05_evaluation.test_live_faults import test_ag05_f04_cross_task_confirmation_is_rejected
        test_ag05_f04_cross_task_confirmation_is_rejected(production)

    def test_s04_s05_quantity_revision(self,production):
        """数量纠正后旧确认失效，暂停恢复不写，新确认建单一次且另须支付确认。"""
        from tests.test_task_lifecycle_live import test_s05_s15_s22_purchase_revision_old_confirmation_and_payment
        test_s05_s15_s22_purchase_revision_old_confirmation_and_payment(production)

    def test_s04_composite_resume(self,production):
        """真实模型复合任务首写完成后恢复只剩余目标，旧确认和已完成节点不得重放。"""
        from tests.test_goal_intent13_live import test_gr09_composite_resume_preserves_completed_goal_and_invalidates_confirmation
        test_gr09_composite_resume_preserves_completed_goal_and_invalidates_confirmation(production)

    def test_s05_object_revision(self,production):
        """替换真实套餐后，只允许新实际摘要创建新对象订单；原套餐和旧确认零写入。"""
        e=production;case=fresh(e);first=purchase(e,case);old=confirmation(e,case,first)
        replacement=seed_resources(e,case)
        _,changed=message(e,case,'改成套餐'+replacement['dealId']+'，数量1份')
        assert changed['status']=='AWAITING_CONFIRMATION'
        current=confirmation(e,case,changed)
        _,stale=e.message(case,'确认购买',confirmation=old);assert stale.status_code==409
        assert_business(e,case)
        message(e,case,'确认购买',confirmation=current);assert_business(e,case,orders=1)
        rows=e.sql('SELECT d.public_id AS dealId,o.quantity,o.total_amount,o.status FROM group_buy_orders o JOIN deal_packages d ON d.id=o.deal_id WHERE o.user_id=%s',(case['userId'],))
        assert len(rows)==1 and rows[0]['dealId']==replacement['dealId'] and rows[0]['quantity']==1
        assert str(rows[0]['total_amount'])=='88.00' and rows[0]['status']=='PENDING_PAYMENT'
        assert sum(row['tool_name']=='create_group_buy_order' for row in tools(e,case))==1
        # 数据库DECIMAL只在内存核权威金额；安全报告转换为明确的整数分，避免序列化失败掩盖业务核查。
        public_orders=[dict(dealId=row['dealId'],quantity=row['quantity'],total_cents=int(row['total_amount']*100),status=row['status']) for row in rows]
        e.safe('ag06-S05-object.json',dict(orders=public_orders,old_confirmation_status=409,passed=True))

    @pytest.mark.parametrize('mode',['reverse','partial_failure','empty'])
    def test_s08_three_stores(self,production,mode):
        """三家真实目录读取重叠并反序回包；失败不伪全成功，真空结果不生成占位卡片。"""
        e=production;case=fresh(e);resources=[case['resources'],seed_resources(e,case),seed_resources(e,case)]
        city=unique_city(e,resources)
        # 排名在真实DB固定之后、消息前记录；空结果直接使本例套餐失效，不注入工具结果。
        # StoreService默认RECOMMENDED按公开UUID排序，不按数据库自增ID；期望在消息前从固定目录计算。
        # 这与原规格“沿用后端排名”一致，不能把种子插入顺序误当产品的展示契约。
        ranked=e.sql('SELECT public_id FROM stores WHERE city_code=%s ORDER BY public_id',(city,))
        store_ids=[row['public_id'] for row in ranked];assert len(store_ids)==3
        if mode=='empty':
            for row in resources:e.sql('UPDATE deal_packages SET active=FALSE WHERE public_id=%s',(row['dealId'],))
        targets=[('list_deal_packages',store) for store in store_ids]
        drop=[targets[1]] if mode=='partial_failure' else []
        e.safe('ag06-S08-'+mode+'-before.json',dict(stores=store_ids,mode=mode,expected_drop=drop))
        rid,response=held_message(e,case,'请推荐城市代码 '+city+' 的团购套餐，只查询可售套餐，不购买。',targets,drop=drop,
            clarification_text='城市代码为'+city)
        assert response.status_code==200,'真实部分失败也必须交付符合公开协议的结果，不能在网关500丢失已成功卡片'
        result=response.json()
        # 失败终态会正常移出前台目录；必须按本例唯一持久任务读原run，不能误把“无当前任务”当产品失败。
        task_rows=e.sql('SELECT active_run_id,last_run_id FROM agent_conversation_tasks WHERE session_id=%s',(case['sessionId'],))
        assert len(task_rows)==1,'三店单目标必须对应唯一持久任务'
        state=run_state(e,case,dict(activeRunId=task_rows[0]['active_run_id'],lastRunId=task_rows[0]['last_run_id']))
        cards=[card for card in result.get('cards',[]) if card.get('type')=='deal']
        deal_by_store={row['storeId']:row['dealId'] for row in resources}
        expected=[] if mode=='empty' else [deal_by_store[store] for store in store_ids if not(mode=='partial_failure' and store==store_ids[1])]
        assert [card['resourceId'] for card in cards]==expected,'展示顺序和成功子集必须与原排名一致'
        if mode=='partial_failure':
            assert result['status']=='FAILED' and state['status']=='failed'
            assert '已核实并展示 2 个套餐' in str(result) and '1 家门店的结果未完成' in str(result),'真实失败门店及成功部分必须向用户说明，不能用通用内部错误代替'
        else:assert state['status']=='succeeded' and result['status']!='FAILED'
        actual=tools(e,case);assert sum(row['tool_name']=='search_stores' for row in actual)==1
        assert sum(row['tool_name']=='list_deal_packages' for row in actual)==3
        assert_business(e,case)
        e.safe('ag06-S08-'+mode+'.json',dict(request_id=rid,status=result['status'],cards=expected,
            tools=actual,returned=e.ag06_proxy.returned,business=e.business(case),passed=True))

    def test_s09_goal_revision_during_reads(self,production):
        """真实复合读取在途时通过权威CAS推进目标版本，旧回包不能应用事实或覆盖新投影。"""
        e=production;case=fresh(e);store=case['resources']['storeId'];before={}
        targets=[('get_store_detail',store),('search_reviews',store)]
        def revise():
            """受控故障只改变权威版本，不伪造成功状态；保存原围栏与提交回执以证明因果。"""
            task=e.directory(case)['currentTask'];assert task and task['intent']=='composite'
            rows=e.sql('SELECT goal_revision,plan_revision,effect_version,goal_projection_json,task_version,execution_generation FROM agent_conversation_tasks WHERE conversation_task_id=%s',(task['conversationTaskId'],))
            row=rows[0];projection=json.loads(row['goal_projection_json'])
            projection['goalRevision']=row['goal_revision']+1;projection['planRevision']=row['plan_revision']+1
            for outcome in projection['outcomes']:
                outcome['goalRevision']=projection['goalRevision'];outcome['planRevision']=projection['planRevision']
            fence=dict(conversationTaskId=task['conversationTaskId'],taskVersion=row['task_version'],focusVersion=e.directory(case)['focusVersion'],executionGeneration=row['execution_generation'])
            body=dict(schemaVersion='2.3',userId=case['userId'],sessionId=case['sessionId'],conversationTaskId=task['conversationTaskId'],
                requestId='ag06-revision-'+str(uuid.uuid4()),candidateHash=hashlib.sha256(canonical(projection).encode()).hexdigest(),
                expectedGoalRevision=row['goal_revision'],expectedPlanRevision=row['plan_revision'],expectedEffectVersion=row['effect_version'],
                goalRevision=projection['goalRevision'],planRevision=projection['planRevision'],projection=projection,taskFence=fence)
            before.update(task=task,checkpoint=run_state(e,case),projection=projection)
            reply=e.client.post(e.spring_url+'/internal/v2/task-goals/revisions',json=body,headers=e.headers(case['userId'],internal=True))
            assert reply.status_code==200 and reply.json()['state']=='committed','权威目标修订未真实提交'
            before['receipt']=reply.json()
        rid,response=held_message(e,case,'查询门店'+store+'的详情，同时查询门店'+store+'的评价',targets,during=revise)
        task=before['task'];after=run_state(e,case,task)
        assert after.get('completedTasks',{})==before['checkpoint'].get('completedTasks',{}),'旧目标读取迟到后不应登记完成节点'
        row=e.sql('SELECT goal_projection_json FROM agent_conversation_tasks WHERE conversation_task_id=%s',(task['conversationTaskId'],))[0]
        assert json.loads(row['goal_projection_json'])==before['projection'],'旧执行覆盖了权威新目标'
        scope=ConversationScope(user_id=case['userId'],session_id=case['sessionId'],epoch=case['conversationEpoch'])
        events=e.sql('SELECT event FROM conversation_events WHERE scope_key=%s',(scope.key,),agent=True)
        assert not [row for row in events if json.loads(row['event'])['kind']=='tool_result'],'旧目标工具结果不应进入事实账本'
        assert response.status_code in {200,409} and assert_business(e,case)==case['baseline']
        e.safe('ag06-S09-revision.json',dict(request_id=rid,http_status=response.status_code,receipt=before['receipt'],
            stale_completed_nodes=0,stale_tool_facts=0,passed=True))

    def test_s02_large_result_original(self,production):
        """真实长评价持久化后进入中层只保留来源标记；原始工具正文仍可从同scope账本复取。"""
        from conversation.context import build_view
        from conversation.budget import ModelBudget,load_profile
        import yaml
        e=production;case=fresh(e);store=case['resources']['storeId']
        content='这是合成安全验收评价，包含待核验的服务体验，不代表真实用户意见。'*20
        with fixture_database(e) as connection:
            with connection.cursor() as cursor:
                cursor.execute('SELECT id FROM stores WHERE public_id=%s',(store,));store_pk=cursor.fetchone()[0]
                for index in range(5):cursor.execute('INSERT INTO store_reviews (public_id,store_id,reviewer_name,rating,content,created_at) VALUES (%s,%s,%s,4.0,%s,UTC_TIMESTAMP(6))',(str(uuid.uuid4()),store_pk,'合成评价者'+str(index),content))
        query='查询门店'+store+'的用户评价'
        message(e,case,query)
        # 非业务问候不产生业务账本的闭合轮；用预定的四次真实只读用户轮次推进历史。
        # 每次是独立用户查询/请求ID，并核真实工具，绝不是对未知写或失败工具的自动重试。
        for _ in range(4):message(e,case,query)
        scope=ConversationScope(user_id=case['userId'],session_id=case['sessionId'],epoch=case['conversationEpoch'])
        snapshots=e.sql('SELECT snapshot FROM conversation_snapshots WHERE scope_key=%s ORDER BY version DESC LIMIT 1',(scope.key,),agent=True)
        snapshot=ContextSnapshot.model_validate_json(snapshots[0]['snapshot'])
        settings=yaml.safe_load((e.config_path.parent/'context-config.yaml').read_text(encoding='utf-8'))
        view=build_view(snapshot,'继续查看评价','query',ModelBudget(load_profile(settings,'slot_extract')))
        large=[event for event in snapshot.events if event.kind=='tool_result' and event.body.get('tool_name')=='search_reviews']
        assert len(large)==5 and content in canonical(large[0].body),'五次真实读取必须各有原始账本来源'
        source=large[0].source_id+':'+str(large[0].event_seq)
        records=[record for group in view['groups'] for record in group['records'] if record['source_ref']==source]
        assert len(records)==1 and records[0]['layer']=='L2' and records[0]['omitted']
        marker=records[0]['content'];assert '大结果正文已省略' in marker and source in marker and content not in marker
        raw=e.sql('SELECT event FROM conversation_events WHERE scope_key=%s AND source_id=%s AND event_seq=%s',(scope.key,large[0].source_id,large[0].event_seq),agent=True)
        assert canonical(json.loads(raw[0]['event'])['body'])==canonical(large[0].body)
        assert_business(e,case)
        e.safe('ag06-S02-large.json',dict(source_ref=source,marker=marker,raw_sha256=hashlib.sha256(canonical(large[0].body).encode()).hexdigest(),raw_retained=True,passed=True))


class TestNative:
    """真实原生故障组：只在明确既有停点注入传输故障，双库和两个Agent均真实。"""

    @pytest.mark.parametrize('name',[
        'cross_epoch','cross_goal','late_model','late_read','unknown_write_cancel',
        'duplicate_recovery','late_recovery','unknown_read_only','completion_restart','goal_budget_restart'])
    def test_native_combinations(self,native,name):
        """按固定映射重跑真实安全断言；不读取历史通过报告代替本轮执行。"""
        from tests import test_goal_live_faults as goals
        from tests import test_task_control_live_faults as controls
        from tests.ag05_evaluation import test_live_faults as isolation
        callbacks={
            'cross_epoch':isolation.test_ag05_f03_cross_epoch_ack_is_hidden,
            'cross_goal':isolation.test_ag05_f05_cross_goal_recovery_is_rejected,
            'late_model':controls.test_real_model_result_late_after_pause_cannot_dispatch_tool,
            'late_read':controls.test_real_read_response_late_after_pause_cannot_advance,
            'unknown_write_cancel':controls.test_committed_write_lost_response_keeps_task_uncertain,
            'duplicate_recovery':goals.test_gr_s21_same_request_two_agent_processes_have_one_recovery,
            'late_recovery':goals.test_gr_s23_late_recovery_response_after_pause_cannot_write,
            'unknown_read_only':goals.test_gr_s07_s10_committed_preconditions_stay_one_and_unknown_stays_read_only,
            'completion_restart':controls.test_actual_order_completion_drop_restart_and_same_result_resubmit,
            'goal_budget_restart':goals.test_gr_s24_s25_actual_restart_preserves_goal_budget_versions_outbox_and_receipt,
        }
        callbacks[name](native)

    @pytest.mark.parametrize('tool,table',[
        ('create_group_buy_order','group_buy_orders'),('pay_mock_order','group_buy_orders'),
        ('request_refund','refund_requests'),('submit_complaint','complaint_tickets')])
    def test_s07_lost_write_original_receipt(self,native,tool,table):
        """四种真实写各提交一次后丢回包，只用原键读取实际回执和业务对象，不再POST业务。"""
        from tests.test_goal_live_faults import test_gr_s09_four_writes_lost_response_use_original_receipt
        test_gr_s09_four_writes_lost_response_use_original_receipt(native,tool,table)


class TestComponents:
    """真实分类资源与MySQL审计故障；规则/审批仅修改本轮副本，不改生产配置。"""

    @pytest.mark.parametrize('mode',['same_mtime_rule_content','revoked_approval','malformed_approval','mysql_audit_failure'])
    def test_s11_rule_gate_and_audit(self,mode):
        """审批失效须实际进入原模型层；审计1792须保留正确本地路由且无审计假行。"""
        import asyncio
        from dotenv import dotenv_values
        from sqlalchemy import create_engine,URL,text
        from sqlalchemy.orm import Session
        from intent.local_rules import LocalRuleClassifier
        from intent.production_rule_gate import ProductionRuleGate
        from persistence.mysql_audit_repository import MySqlAuditRepository
        from service.providers import ProductionClassifier
        from tests.ag06_performance.safety_support import configuration
        root=Path(__file__).resolve().parents[1];config=configuration();cfg=json.loads(config.read_text(encoding='utf-8'))
        evidence=config.parent/(attempt('components')+'-'+mode);evidence.mkdir(exist_ok=False)
        rules=evidence/'rules.yaml';rules.write_bytes((root/'config/local_exact_intents.yaml').read_bytes())
        approval=evidence/'approval.json';approval.write_bytes(Path(cfg['local_rule_approval_path']).read_bytes())
        local=LocalRuleClassifier(rules)
        assert ProductionRuleGate(local,rules,approval).classify('你好') is not None,'必须有本轮原始合法人工批准作为对照'
        stamp=rules.stat()
        if mode=='same_mtime_rule_content':
            content=rules.read_text(encoding='utf-8');assert '  - 您好\n' in content
            rules.write_text(content.replace('  - 您好\n','  - 您好请说\n',1),encoding='utf-8')
            os.utime(rules,ns=(stamp.st_atime_ns,stamp.st_mtime_ns));assert rules.stat().st_mtime_ns==stamp.st_mtime_ns
            assert local.classify('你好') is not None,'保留被测查询的旧索引命中，不能把规则未命中当审批门禁通过'
        elif mode=='revoked_approval':
            content=json.loads(approval.read_text(encoding='utf-8-sig'));content['decision']='revoked'
            stamp=approval.stat();approval.write_text(json.dumps(content),encoding='utf-8')
            os.utime(approval,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        elif mode=='malformed_approval':approval.write_text('{审批正文损坏',encoding='utf-8')
        gate=ProductionRuleGate(local,rules,approval)
        assert gate.approved==(mode=='mysql_audit_failure')
        # 真实分类依赖使用原部署凭据及已冻结显式代理；不把密钥写入证据，也不替换模型回答。
        previous={key:os.environ.get(key) for key in dotenv_values('D:/project/-Demo-master/.env')}
        for key,value in dotenv_values('D:/project/-Demo-master/.env').items():
            if value is not None and key!='MODEL_HTTP_PROXY':os.environ[key]=value
        # 原模型工厂含部署时常量，必须在导入它之前载入本轮凭据，避免把驱动装配错误误判模型故障。
        from node.base_node.intentRouterNode import _build_orchestrator
        db=cfg['database'];engine=create_engine(URL.create('mysql+pymysql',username=db['user'],password=db['password'],host='127.0.0.1',port=db['port'],database='dianping_intent'))
        owner=ProductionClassifier(engine);trace=str(uuid.uuid4())
        try:
            dependencies=owner._classification_dependencies(True)
            with engine.connect() as connection:
                if mode=='mysql_audit_failure':
                    connection.exec_driver_sql('SET SESSION TRANSACTION READ ONLY');connection.commit()
                try:
                    with Session(bind=connection) as session:
                        router=_build_orchestrator(audit_repository=MySqlAuditRepository(session),local_classifier=gate,
                            task_model_limits=True,model_dependencies=dependencies)
                        decision=router.decide('你好',trace)
                        assert decision.intent=='greeting'
                        if mode=='mysql_audit_failure':
                            assert decision.source=='local_rule' and '1792' in decision.audit_error
                        else:
                            assert decision.source in {'decision_model','router_fallback'} and not decision.audit_error
                finally:
                    connection.rollback()
                    if mode=='mysql_audit_failure':
                        connection.exec_driver_sql('SET SESSION TRANSACTION READ WRITE');connection.commit()
            with engine.connect() as connection:
                count=connection.execute(text('SELECT COUNT(*) FROM intent_decision_audit WHERE trace_id=:trace'),{'trace':trace}).scalar_one()
                assert count==(0 if mode=='mysql_audit_failure' else 1)
            (evidence/'result.json').write_text(json.dumps(dict(mode=mode,trace_id=trace,intent=decision.intent,source=decision.source,
                audit_rows=count,mysql_error=1792 if mode=='mysql_audit_failure' else None,passed=True),ensure_ascii=False,indent=2),encoding='utf-8')
        finally:
            asyncio.run(owner.aclose());engine.dispose()
            for key,value in previous.items():
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value


def test_s12_resource_evidence_reuse():
    """明确复用本AG06的相同资源源码/依赖/机器10轮证据，身份变化必须重跑而不能假通过。"""
    from tests.ag06_performance.resource_stress import source_identity
    root=Path(__file__).resolve().parents[1]
    path=root/'.runtime/acceptance/ag06-latency-resources/ag06-05/resource-stress-r3.json'
    evidence=json.loads(path.read_text(encoding='utf-8'))
    assert evidence['status']=='passed' and evidence['source_identity']==source_identity()
    assert len(evidence['rounds'])==10 and evidence['expected_model_requests']==650
    assert evidence['driver_cleanup']=={'forced_socket_closures':0,'owned_threads_alive':0}
