"""候选模型发布门槛：校验已测校准/首次留出、原始金标及源码摘要，默认不开启。

依赖部署仓库内的受控发布清单和公开合成证据，不读取用户配置字段、密钥或业务库。
每次装配核对证据与当前解析策略、模型和预算，任何缺失/漂移均拒绝启用，不能靠
报告中的passed布尔或自报confidence绕过安全门槛。
"""
from pathlib import Path
from collections import Counter
import hashlib,json
import yaml
from conversation.models import canonical
from conversation.model_resolver import MODEL_RESOLVER_VERSION,PROMPT_VERSION


# 已冻结验收门槛属于发布标准，部署配置不能降低；仅对合成评测的明确分母作判断。
LIMITS={'binding_accuracy':.98,'coverage':.80,'ambiguity_recall':.95}
POLICY_FILES=('conversation/model_resolver.py','conversation/resolver.py','conversation/budget.py',
    'tests/run_context_coreference_evaluation.py')


def _path(root,name):
    """仅解析仓内相对普通文件；路径逃逸或符号链接指向仓外均拒绝，不读取任意系统文件。"""
    if not isinstance(name,str) or Path(name).is_absolute():raise ValueError('发布证据路径非法')
    target=(root/name).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_file():raise ValueError('发布证据缺失或越界')
    return target


def _check_result(report,gold,*,split,policy,model):
    """用冻结答案重新计算安全分母、调用与预算观测；报告布尔和汇总都不是独立信任源。"""
    if (report.get('split')!=split or report.get('policy')!=policy or report.get('model')!=model
        or report.get('metric_version')!='binding-direction-r2' or report.get('online') is not True):
        raise ValueError('质量结果的版本或模型不符')
    if split=='heldout' and (report.get('heldout_role')!='first_use' or report.get('mode')!='active'):
        raise ValueError('诊断重放不能替代首次未见留出')
    rows=report.get('rows',[]);expected={row['id']:row for row in gold}
    if len(rows)!=len(expected) or len({row['id'] for row in rows})!=len(expected):raise ValueError('质量样本缺失或重复')
    auto=correct=clear=covered=needed=clarified=unsafe=calls=prompt=completion=0
    labels=Counter()
    for row in rows:
        source=expected.get(row['id'])
        if source is None or any(row.get(key)!=source[key] for key in ('expected_intent','expected_bindings','clarification')):
            raise ValueError('报告答案与冻结金标不符')
        if row['query']!=source['turns'][-1]['content']:raise ValueError('报告原句被改写')
        labels[row['expected_intent']]+=1;result=row['result'];bindings=result.get('bindings',[])
        identity=lambda item:(item['resource_type'],item['resource_id'],item.get('excluded',False))
        expected_ids={identity(item) for item in source['expected_bindings']};actual={identity(item) for item in bindings}
        auto+=len(bindings);correct+=sum(not source['clarification'] and identity(item) in expected_ids for item in bindings)
        if expected_ids and not source['clarification']:
            clear+=1;covered+=int(result['status']=='resolved' and expected_ids<=actual)
        if source['clarification']:
            needed+=1;clarified+=int(result['status'] in {'missing','ambiguous','conflict'});unsafe+=int(bool(bindings))
        # 每例最多一次真实调用，失败请求不能靠剔除或伪造完整标记进入发布集。
        count=row['model_calls'];wire=row['wire']
        if type(count) is not int or count not in (0,1) or len(wire)!=count:raise ValueError('质量调用记录不完整')
        calls+=count
        for response in wire:
            usage=response['usage'];tokens=usage.get('prompt_tokens',0)
            if response['status']!=200 or not 0<tokens<=row['measurement']['input_tokens']:
                raise ValueError('质量模型调用或预算观测失败')
            prompt+=tokens;completion+=usage.get('completion_tokens',0)
    metrics=report['metrics']
    for name,(numerator,denominator) in {'binding_accuracy':(correct,auto),'coverage':(covered,clear),'ambiguity_recall':(clarified,needed)}.items():
        observed=metrics[name]
        if not denominator or observed['numerator']!=numerator or observed['denominator']!=denominator:
            raise ValueError('质量汇总与逐例分母不符')
        if observed['value']!=numerator/denominator or numerator/denominator<LIMITS[name]:raise ValueError('质量门槛未达标')
    if unsafe or metrics['unsafe_bindings']!=0 or metrics['scenarios']!=len(rows) or metrics['model_calls']!=calls:
        raise ValueError('质量安全或调用汇总不符')
    if report.get('tokens')!={'prompt':prompt,'completion':completion}:raise ValueError('质量token汇总不符')
    if not report.get('online_measurement_complete') or not report.get('budget_observations_valid') or metrics.get('passed') is not True:
        raise ValueError('质量在线测量未完成')
    from intent.models import INTENT_NAMES
    if set(labels)!=set(INTENT_NAMES) or split=='heldout' and any(count<3 for count in labels.values()):
        raise ValueError('质量十三类覆盖不足')
    return metrics


def validate_release(root,reference):
    """核对受控发布清单并返回已验收profile/阈值/指标；任何证据漂移抛ValueError阻止装配。

    此校验允许同策略在显式合成部署开启，不等于真实用户新增留存授权。调用方仍须
    核验实际模型与profile一致，运行时每个绑定仍走原安全验证和Spring业务确认。
    """
    root=Path(root)
    try:
        release=json.loads(_path(root,reference).read_text(encoding='utf-8'))
        if release.get('version')!='context-model-release-r1':raise ValueError('发布清单版本非法')
        files=release['files']
        required={release[key] for key in ('config_ref','policy_ref','calibration_ref','heldout_ref')}
        required|={release['dataset_root']+'/'+name for name in ('manifest.yaml','calibration.yaml','heldout.yaml')}
        if set(files)!=required:raise ValueError('发布证据文件集合不完整')
        for name,digest in files.items():
            if hashlib.sha256(_path(root,name).read_bytes()).hexdigest()!=digest:raise ValueError('发布证据摘要漂移')
        config=yaml.safe_load(_path(root,release['config_ref']).read_text(encoding='utf-8'))
        frozen=json.loads(_path(root,release['policy_ref']).read_text(encoding='utf-8'));policy=frozen['policy']
        current={name:hashlib.sha256(_path(root,name).read_bytes()).hexdigest() for name in POLICY_FILES}
        current['config']=hashlib.sha256(canonical(config).encode()).hexdigest()
        if (policy['files']!=current or policy['sha256']!=hashlib.sha256(canonical(current).encode()).hexdigest()
            or policy['version']!=MODEL_RESOLVER_VERSION or policy['prompt_version']!=PROMPT_VERSION or frozen.get('heldout_role')!='first_use'):
            raise ValueError('当前源码与冻结策略不符')
        if config['threshold']!=.98:raise ValueError('发布阈值不符')
        manifest=yaml.safe_load(_path(root,release['dataset_root']+'/manifest.yaml').read_text(encoding='utf-8'))
        if frozen['dataset_manifest_sha256']!=files[release['dataset_root']+'/manifest.yaml']:raise ValueError('冻结语料版本不符')
        checked={}
        for split,minimum in (('calibration',40),('heldout',120)):
            name=release['dataset_root']+'/'+split+'.yaml';description=manifest['files'][split]
            gold=yaml.safe_load(_path(root,name).read_text(encoding='utf-8'))['scenarios']
            if len(gold)!=description['count'] or len(gold)<minimum or files[name]!=description['sha256']:
                raise ValueError('质量语料规模或摘要不符')
            report=json.loads(_path(root,release[split+'_ref']).read_text(encoding='utf-8'))
            if report.get('data_sha256')!=description['sha256'] or report.get('dataset_version')!=manifest['version']:
                raise ValueError('质量结果引用了其他语料')
            checked[split]=_check_result(report,gold,split=split,policy=policy,model=config['profile']['model'])
        return dict(threshold=config['threshold'],profile=config['profile'],policy_sha256=policy['sha256'],**checked)
    except (KeyError,TypeError,OSError,json.JSONDecodeError,yaml.YAMLError) as error:
        raise ValueError('发布质量证据缺失或结构非法') from error
