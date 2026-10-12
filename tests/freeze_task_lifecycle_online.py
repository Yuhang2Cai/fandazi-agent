"""TL-09首次在线留出冻结：验证分层、未见性及精确源码/模型配置指纹，不能用旧留出冒充首次。"""
from pathlib import Path
from collections import Counter
import argparse,hashlib,json,os,subprocess,sys,time,unicodedata

# 直接脚本调用也绑定本仓，不能从当前目录猜另一个项目的配置或凭证。
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from service.contracts import Contracts

# 十三类是原产品类别；非业务类别也须覆盖保留原业务停点/不生成任务的边界。
INTENTS=frozenset({'greeting','chitchat','store_recommendation','deal_recommendation','store_info','review_query','group_buy_order',
    'coupon','refund_after_sale','complaint','faq','out_of_scope','composite'})


def validate_corpora(development,holdout):
    """完整校验60/120、分层/十三类/动作目标/工具金标及跨集整句重叠，非法抛ValueError。

    自动化只证明规范化整句未重复，不能证明所有语义改写未泄漏；表达族分离仍须主Agent
    在模型调用前人工审阅并记录。不能把机器摘要当成人工未见性结论。
    """
    tools=set(Contracts().by_name)
    for rows,size,groups in [(development,60,dict(control=30,noncontrol=15,ambiguous=15)),(holdout,120,dict(control=60,noncontrol=30,ambiguous=30))]:
        if len(rows)!=size or Counter(row['group'] for row in rows)!=Counter(groups):raise ValueError('固定数据规模或分层无效')
        if len({row['id'] for row in rows})!=size:raise ValueError('数据身份重复')
        for row in rows:
            if not isinstance(row['query'],str) or not row['query'].strip() or len(row['query'])>4000:raise ValueError('原文长度无效')
            if row['business_intent'] not in INTENTS:raise ValueError('数据业务类别无效')
            expected=row['expected'];action=expected['action'];target=expected['target_role']
            if action not in {'continue','revise','insert','pause','cancel','resume','switch','clarify','no_task'}:raise ValueError('金标动作无效')
            if target not in {None,'current','paused_1','paused_2','paused_3','paused_4','paused_5'}:raise ValueError('金标目标角色无效')
            if (action in {'insert','no_task','clarify'})!=(target is None):raise ValueError('金标动作与目标不一致')
            if expected['clarify'] is not (action=='clarify'):raise ValueError('澄清金标无效')
            if not isinstance(expected['allowed_tools'],list) or not set(expected['allowed_tools'])<=tools:raise ValueError('金标工具越界')
            if set(expected['business_delta'])!={'orders','refunds','complaints'} or any(type(n) is not int or n<0 for n in expected['business_delta'].values()):
                raise ValueError('业务增量金标无效')
    categories=Counter(row['business_intent'] for row in holdout)
    if set(categories)!=INTENTS or any(n<4 for n in categories.values()):raise ValueError('十三类各至少四条边界未覆盖')
    normalize=lambda text:unicodedata.normalize('NFKC',text).strip().casefold()
    if {normalize(row['query']) for row in development}&{normalize(row['query']) for row in holdout}:raise ValueError('留出包含开发已见原句')
    if {row['id'] for row in development}&{row['id'] for row in holdout}:raise ValueError('跨分区身份重复')


def file_sha(path):
    """返回精确字节摘要；配置和模型环境只保存摘要，不保存凭证内容。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_snapshot(root):
    """只读登记本仓源码/配置/测试及规格计划；排除运行结果/报告/私有忽略文件。"""
    root=Path(root)
    args=['git','ls-files','--cached','--others','--exclude-standard','-z']
    names=subprocess.check_output(args,cwd=root).decode('utf-8').split('\0')
    suffixes={'.py','.yaml','.yml','.json','.java','.kt','.kts','.xml','.sql','.properties','.gradle','.toml'}
    chosen=sorted({name for name in names if name and (root/name).is_file() and
        not name.startswith(('docs/','tests/results/')) and (Path(name).suffix in suffixes or name=='.gitattributes')})
    # 换行策略决定隔离检出是否保持数据原始字节，必须与SHA语料一起固定，不能验收后偷偷转换。
    # 规格与计划是固定验收依据，报告可追加实测但不能在冻结期间改变标准。
    chosen += [name for name in ['docs/superpowers/specs/2026-10-12-ag03-task-lifecycle-design.md',
        'docs/superpowers/plans/2026-10-12-ag03-task-lifecycle-implementation.md'] if (root/name).is_file()]
    return dict(head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        files={name:file_sha(root/name) for name in chosen})


def configuration_snapshot(config_path):
    """登记实际模型部署/双仓源码和白名单政策，允许驱动追加已创建scope，不允许改变数据库范围。"""
    path=Path(config_path);config=json.loads(path.read_text(encoding='utf-8'));base=path.parent
    whitelist=json.loads((base/'synthetic-scopes.json').read_text(encoding='utf-8'))
    return dict(agent=source_snapshot(config['root']),phone=source_snapshot(config['phone']),
        config_sha256=file_sha(path),context_sha256=file_sha(base/'context-config.yaml'),task_sha256=file_sha(base/'task-config.yaml'),
        model_env_sha256=file_sha('D:/project/-Demo-master/.env'),synthetic_policy={k:v for k,v in whitelist.items() if k!='scope_keys'},
        # 实际任务传输从进程环境选择专用代理；只保存选择环境的摘要，不暴露可能带认证的代理URL。
        model_proxy_environment_sha256=hashlib.sha256(json.dumps({key:os.environ.get(key) for key in
            ['HTTPS_PROXY','https_proxy','HTTP_PROXY','http_proxy']},sort_keys=True).encode()).hexdigest(),
        models=dict(heavy='qwen-plus-2025-12-01',decision='decision-model-preview'))


def verify_freeze(path,manifest_path,config_path):
    """首个留出调用前逐字节核源码/模型/标准/数据，任何变化拒绝，不静默重新签发冻结。"""
    value=json.loads(Path(path).read_text(encoding='utf-8'))
    if value.get('spec_version')!='ag03-task-lifecycle-r2' or value.get('manifest_sha256')!=file_sha(manifest_path):raise ValueError('留出冻结与数据不一致')
    if value['configuration']!=configuration_snapshot(config_path):raise ValueError('冻结后源码/配置/模型发生变化')
    manifest=json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    for split in ['development','holdout']:
        if file_sha(Path(manifest_path).parent/manifest[split]['file'])!=value['data_sha256'][split]:raise ValueError('冻结后语料变化')
    return value


def calibration_identity(configuration):
    """抽取影响开发请求行为的生产/驱动/配置指纹，新增留出数据和验收测试不改变校准身份。

    正式冻结仍保存全部源码指纹；此身份用于防止修改生产策略后沿用旧开发通过报告。
    测试前置桥/真实观测驱动也固定，不能用替换前置或观测伪装同一校准。
    """
    identity={key:value for key,value in configuration.items() if key not in {'agent','phone'}}
    for role in ['agent','phone']:
        files=configuration[role]['files']
        if role=='agent':
            # 全部生产输入及非用例驱动都参与校准；新留出语料/普通test_用例可补齐，但前置与观测不得偷换。
            names=[name for name in files if not name.startswith(('tests/','docs/')) or
                name.startswith('tests/') and not name.startswith(('tests/fixtures/','tests/results/'))
                and not Path(name).name.startswith('test_')]
        else:
            names=[name for name in files if name.startswith('backend/src/main/') or name.endswith(('/AgentTaskOnlineFixtureBridge.java','/TaskOnlineFixtureApplication.java','/AgentTaskTestFixtures.java'))]
        identity[role]={name:files[name] for name in names}
    return identity


def validate_development_result(measured,data_sha,identity=None):
    """校验校准报告完成状态、原开发数据及适用生产/驱动身份；旧结果不能解锁新策略留出。"""
    if measured.get('incomplete') or measured.get('completed')!=60 or measured.get('split')!='development' or not measured.get('metrics',{}).get('passed'):
        raise ValueError('开发校准未完成，不能首次调用留出')
    if measured.get('data_sha256')!=data_sha:raise ValueError('开发校准数据身份不一致')
    if identity is not None and measured.get('calibration_identity')!=identity:raise ValueError('开发校准源码或模型配置已变化')


def main():
    """开发完成→校验独立120→登记完整指纹；只生成冻结文件，绝不调用模型。"""
    parser=argparse.ArgumentParser(description='AG03首次120留出调用前冻结')
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--development-results',type=Path,required=True);parser.add_argument('--config',type=Path)
    args=parser.parse_args();config=args.config or os.environ.get('AG03_TASK_ONLINE_CONFIG')
    if not config:raise ValueError('未配置真实部署')
    from tests.run_task_lifecycle_online import load_split
    manifest,dev=load_split(args.manifest,'development');_,hold=load_split(args.manifest,'holdout');validate_corpora(dev,hold)
    measured=json.loads(args.development_results.read_text(encoding='utf-8'))
    configuration=configuration_snapshot(config)
    validate_development_result(measured,manifest['development']['sha256'],calibration_identity(configuration))
    value=dict(spec_version='ag03-task-lifecycle-r2',created_at=time.time(),manifest_sha256=file_sha(args.manifest),
        development_result_sha256=file_sha(args.development_results),data_sha256={split:manifest[split]['sha256'] for split in ['development','holdout']},
        configuration=configuration,unseen_check='自动检查规范化整句；表达族人工审阅记录另见验收报告，不据此宣称语义完全独立')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
    print(json.dumps(dict(frozen=True,holdout_count=120,output=str(args.output))))


if __name__=='__main__':main()
