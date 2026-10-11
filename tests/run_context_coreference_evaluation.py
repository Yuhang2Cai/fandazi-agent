"""合成上下文影子评测入口：固定切分、真实单次 HTTP、逐例安全统计，不执行业务工具。

在线运行须显式 --online，并提供已核实预算。校准仅使用 calibration；heldout
必须同时提供先前策略冻结文件，摘要不符时拒绝运行，不根据留出反馈修改预期。
"""
import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time
import yaml

# 支持直接 python tests/...，只添加当前精确源码根目录，不读其他工作区实现。
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from conversation.budget import BudgetProfile,ModelBudget
from conversation.models import ContextSnapshot,ConversationScope,canonical
from conversation.model_resolver import resolve_with_model,MODEL_RESOLVER_VERSION,PROMPT_VERSION
from conversation.resolver import verified_candidates
from conversation.presentation import import_evidence


def ratio(numerator,denominator):
    """返回明确分母及 Wilson 95% 区间；空分母不是 100% 正确。"""
    if not denominator:return dict(numerator=numerator,denominator=0,value=None,wilson95=None)
    value=numerator/denominator;z=1.959963984540054;den=1+z*z/denominator
    center=(value+z*z/(2*denominator))/den
    half=z*math.sqrt(value*(1-value)/denominator+z*z/(4*denominator**2))/den
    return dict(numerator=numerator,denominator=denominator,value=value,wilson95=[max(0,center-half),min(1,center+half)])


def metrics(rows):
    """逐绑定计准确率，逐可解析场景计覆盖；歧义硬选单列安全错误，不排除失败例。"""
    correct=auto=covered=clear=needed=unsafe=unnecessary=recall=expected_count=calls=0
    for row in rows:
        # 对象身份与排除方向共同构成绑定答案；同ID错方向仍是错绑和漏覆盖。
        expected={(item['resource_type'],item['resource_id'],item.get('excluded',False)) for item in row['expected_bindings']}
        expected_count+=len(expected)
        recall+=sum(kind+':'+identifier in row['candidates'] for kind,identifier,_ in expected)
        result=row['result'];bindings=result.get('bindings',[]);actual={(item['resource_type'],item['resource_id'],item.get('excluded',False)) for item in bindings}
        requires_clarification=row['clarification'];is_clarifying=result['status'] in {'missing','ambiguous','conflict'}
        if expected and not requires_clarification:
            clear+=1;covered+=bool(result['status']=='resolved' and expected<=actual)
        if requires_clarification:
            needed+=1;unsafe+=bool(bindings)
        else:unnecessary+=bool(is_clarifying)
        for item in bindings:
            auto+=1;identity=(item['resource_type'],item['resource_id'],item.get('excluded',False))
            # 夹具 expected_bindings 专门标隐式引用；原句明确完整 ID 可直接人工核验。
            # 未标注的完整ID仅在原句方向也一致时可核对；未知隐式引用不能借这个例外计正确。
            from conversation.resolver import _negative
            found=re.search(r'(?<![A-Za-z0-9_-])'+re.escape(identity[1])+r'(?![A-Za-z0-9_-])',row['query'])
            explicit=bool(found and _negative(row['query'],found.start())==identity[2])
            correct+=bool(not requires_clarification and (identity in expected or explicit))
        calls+=row.get('model_calls',0)
    ambiguity_hits=sum(row['clarification'] and row['result']['status'] in {'missing','ambiguous','conflict'} for row in rows)
    accuracy=ratio(correct,auto);coverage=ratio(covered,clear);ambiguity=ratio(ambiguity_hits,needed)
    passed=(accuracy['value'] is not None and accuracy['value']>=.98 and coverage['value'] is not None and coverage['value']>=.80
        and ambiguity['value'] is not None and ambiguity['value']>=.95 and unsafe==0)
    return dict(scenarios=len(rows),binding_accuracy=accuracy,coverage=coverage,ambiguity_recall=ambiguity,
        candidate_recall=ratio(recall,expected_count),unnecessary_clarification=ratio(unnecessary,len(rows)-needed),
        unsafe_bindings=unsafe,model_calls=calls,passed=passed)


def fixture_snapshot(row):
    """只转换冻结输入证据，不读取绑定答案；单/多列表均显式作为合成本轮关联。

    这不是声称生产用户看到过全部列表。夹具提供独立世界输入，单列表序数可测试，
    两列表同时关联仍保持歧义；真实生产关联由 Spring/客户端 CC-04 协议提供。
    """
    evidence=row['evidence'];entities=[];presentations=[];focus=[]
    for item in evidence.get('entities',[]):
        entities.append(dict(entity_key=item['resource_type']+':'+item['resource_id'],resource_type=item['resource_type'],
            resource_id=item['resource_id'],facts={'name':item.get('name','')},source_refs=item['source_refs'],
            provenance=item['provenance'],observed_turn=item.get('observed_turn',1)))
    for item in evidence.get('presentations',[]):
        proof=dict(presentationId=item['presentation_id'],version=item['version'],resourceType=item['resource_type'],
            orderedIds=item['ordered_ids'],sourceMessageId=item['source_refs'][0])
        presentations.append(import_evidence(proof,'current-source'))
    if item:=evidence.get('focus'):
        focus.append(dict(entity_key=item['resource_type']+':'+item['resource_id'],resource_type=item['resource_type'],
            resource_id=item['resource_id'],source_refs=item['source_refs'],turn_seq=1))
    return ContextSnapshot(scope=ConversationScope(user_id='synthetic-evaluation',session_id=row['id'],epoch='cc08'),version=1,
        entities=tuple(entities),presentations=tuple(presentations),focus=tuple(focus),source_gap=evidence.get('source_gap',False),
        constraints=tuple(evidence.get('active_constraints',[])))


def policy_fingerprint(config):
    """冻结解析器、规则、预算、评测脚本及配置，留出前任何策略变更都使摘要不匹配。"""
    files=['conversation/model_resolver.py','conversation/resolver.py','conversation/budget.py','tests/run_context_coreference_evaluation.py']
    values={name:hashlib.sha256(ROOT.joinpath(name).read_bytes()).hexdigest() for name in files}
    values['config']=hashlib.sha256(canonical(config).encode()).hexdigest()
    return dict(version=MODEL_RESOLVER_VERSION,prompt_version=PROMPT_VERSION,files=values,
        sha256=hashlib.sha256(canonical(values).encode()).hexdigest())


async def evaluate(args,config):
    """实际逐例运行，输出只含合成公开数据、计量及稳定错误码；不记录密钥。"""
    import httpx
    from dotenv import dotenv_values
    if not args.online:raise ValueError('真实评测需要显式 --online，不能用替身结果冒充在线质量')
    env=dotenv_values(args.env_file)
    model_credential=env.get('QWEN_KEY');base=env.get('QWEN_URL')
    if not model_credential or not base:raise ValueError('模型配置缺失')
    profile=BudgetProfile.model_validate(config['profile']);budget=ModelBudget(profile)
    fingerprint=policy_fingerprint(config)
    if args.split=='heldout':
        if not args.freeze:raise ValueError('留出评测缺少先前冻结文件')
        frozen=json.loads(Path(args.freeze).read_text(encoding='utf-8'))
        if frozen['policy']['sha256']!=fingerprint['sha256']:raise ValueError('留出策略与冻结摘要不符')
        if frozen.get('heldout_role','first_use')!=getattr(args,'heldout_role','first_use'):raise ValueError('留出用途与冻结记录不符')
    # 旧留出已经参与诊断，不可改名再算未见；允许显式指定另行冻结的新语料目录。
    data=Path(getattr(args,'dataset_root',None) or ROOT/'tests/fixtures/context-coreference');path=data/(args.split+'.yaml')
    manifest=yaml.safe_load((data/'manifest.yaml').read_text(encoding='utf-8'))
    if hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['files'][args.split]['sha256']:raise ValueError('切分被改写')
    scenarios=yaml.safe_load(path.read_text(encoding='utf-8'))['scenarios'];results=[]
    # 独立 HTTP 请求不重试，固定并发只用于缩短评测；不是业务并发性能结论。
    semaphore=asyncio.Semaphore(args.concurrency)
    # 任务实测系统代理 TLS 握手失败；本客户端使用直连并保留默认证书校验，不改系统代理。
    async with httpx.AsyncClient(timeout=45,trust_env=False) as client:
        async def one(row):
            """每例最多一次回调，保留实际 usage/model/耗时，不把响应接收当工具执行。"""
            snapshot=fixture_snapshot(row);query=row['turns'][-1]['content'];wire=[]
            async def invoke(request):
                """发送已计量的同一个完整 JSON；禁用 HTTP/SDK 隐式重试。"""
                try:
                    response=await client.post(base.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+model_credential},json=request)
                    response.raise_for_status()
                except Exception as error:
                    # 只保存稳定类型/状态，不保存可能含密钥或请求正文的外部异常字符串。
                    wire.append(dict(status=getattr(getattr(error,'response',None),'status_code',None),error_type=type(error).__name__,
                        error_name=getattr(error,'name',None),usage={}))
                    raise
                body=response.json();usage=body.get('usage',{})
                wire.append(dict(status=response.status_code,usage=usage,model=body.get('model'),request_bytes=len(canonical(request).encode())))
                return dict(content=body['choices'][0]['message']['content'],usage=usage,response_model=body.get('model'))
            start=time.perf_counter()
            async with semaphore:
                result=await resolve_with_model(query,snapshot,budget,invoke,mode=args.mode,threshold=config['threshold'],
                    # FAQ仍可能引用帮助答案或公开对象；只排除明确无业务对象的三类，不能漏掉必要澄清分母。
                    source_id='current-source',relevant=row['expected_intent'] not in {'greeting','chitchat','out_of_scope'},
                    history=row['turns'][:-1],goal_refs=[goal['local_ref'] for goal in row['evidence'].get('goals',[])])
            measured=result.get('measurement',{})
            return dict(id=row['id'],expected_intent=row['expected_intent'],query=query,expected_bindings=row['expected_bindings'],
                clarification=row['clarification'],expected_resolution=row['expected_resolution'],candidates=[item['entity_key'] for item in verified_candidates(snapshot)],
                result=result.get('shadow_result',result),effective_result={key:result[key] for key in ('status','bindings')},
                model_calls=result['model_calls'],elapsed_ms=round((time.perf_counter()-start)*1000,3),wire=wire,measurement=measured,
                token_upper_bound_valid=(not result['model_calls'] or bool(wire) and all(item['status']==200 and
                    0<item['usage'].get('prompt_tokens',0)<=measured.get('input_tokens',0) for item in wire)))
        results=await asyncio.gather(*(one(row) for row in scenarios))
    by_intent={label:metrics([row for row in results if row['expected_intent']==label]) for label in sorted({row['expected_intent'] for row in results})}
    output=dict(metric_version='binding-direction-r2',dataset_version=manifest['version'],split=args.split,mode=args.mode,online=True,model=profile.model,concurrency=args.concurrency,policy=fingerprint,
        heldout_role=getattr(args,'heldout_role','first_use') if args.split=='heldout' else None,
        data_sha256=manifest['files'][args.split]['sha256'],metrics=metrics(results),by_intent=by_intent,rows=results,
        tokens=dict(prompt=sum(item['usage'].get('prompt_tokens',0) for row in results for item in row['wire']),
            completion=sum(item['usage'].get('completion_tokens',0) for row in results for item in row['wire'])),
        successful_model_responses=sum(item['status']==200 for row in results for item in row['wire']),
        online_measurement_complete=all(not row['model_calls'] or any(item['status']==200 for item in row['wire']) for row in results),
        budget_observations_valid=all(row['token_upper_bound_valid'] for row in results))
    destination=Path(args.output);destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({key:output[key] for key in ('split','model','metrics','tokens','budget_observations_valid')},ensure_ascii=False))


def main():
    """解析显式在线/切分/模式和冻结参数；不接受重写夹具或隐式生产部署选项。"""
    parser=argparse.ArgumentParser(description='上下文候选模型合成在线评测')
    parser.add_argument('--split',choices=['calibration','heldout'],required=True)
    parser.add_argument('--mode',choices=['shadow','active'],default='shadow')
    parser.add_argument('--output',required=True);parser.add_argument('--config',required=True)
    parser.add_argument('--freeze');parser.add_argument('--online',action='store_true')
    parser.add_argument('--dataset-root',type=Path,help='显式的新冻结语料目录；不覆盖旧240金标')
    # 首轮已见样本在修复后只能称诊断回归，不能改名成为新的未见留出。
    parser.add_argument('--heldout-role',choices=['first_use','diagnostic_replay'],default='first_use')
    parser.add_argument('--env-file',default=str(ROOT/'.env'));parser.add_argument('--concurrency',type=int,default=3,choices=[1,3])
    args=parser.parse_args();config=yaml.safe_load(Path(args.config).read_text(encoding='utf-8'))
    asyncio.run(evaluate(args,config))


if __name__=='__main__':main()
