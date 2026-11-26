"""AG08 F3 正式冻结构造器：固定候选、输入、进程和运行门槛后才允许正式采样。

本模块只读取候选与证据，不启动服务、不发送业务请求。冻结文件写入忽略的私有验收目录，
其中只保存文件摘要和进程身份，不保存账号、令牌或完整模型响应。
"""
import argparse
import hashlib
import json
from pathlib import Path

import psutil

from tests.knowledge.formal_newdoc import validate_inputs
from tests.knowledge.formal_scoring import declared_cases


# 规格和业务审校稿已经分别在 F0 与用户确认时固定；F3 只能核对，不能重新签名漂移内容。
SPEC_SHA256='f3c729f0d9bbe59f2d9f519af9b0a87935c88e7197373090abe020c84ed031cf'
CONTENT_REVIEW_SHA256='6c347b8e426ba8169c17f876cbcf81cafa236593bea2c0aafc1dcba9150c336b'
REQUIRED_GATES={
    'backend_package','backend_exclusions','agent_regression','service_smoke',
    'runtime_budget','resource_window','formal_driver_tests','ui_reuse',
}


def sha256(path):
    """返回文件的十六进制 SHA256；调用方据此拒绝 F3 后的任何字节漂移。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_performance_ids(declaration,selected):
    """核对 20 道性能题的固定分层：八个核心主题各两题，加全部四道复合题。"""
    quality=declared_cases(declaration)[:36]
    by_id={row['id']:row for row in quality}
    if len(selected)!=20 or len(set(selected))!=20 or any(case_id not in by_id for case_id in selected):
        raise ValueError('F3性能题必须是质量集中的20个唯一身份')
    core=[by_id[case_id] for case_id in selected if by_id[case_id].get('group')=='core']
    multi=[by_id[case_id] for case_id in selected if by_id[case_id].get('group')=='multi']
    topics={row['topic'] for row in quality if row.get('group')=='core'}
    if len(topics)!=8 or len(core)!=16 or any(sum(row['topic']==topic for row in core)!=2 for topic in topics):
        raise ValueError('F3性能题必须覆盖八个核心主题且每主题恰好两题')
    expected_multi={row['id'] for row in quality if row.get('group')=='multi'}
    if len(multi)!=4 or {row['id'] for row in multi}!=expected_multi:
        raise ValueError('F3性能题必须包含全部四道复合主题题')
    return list(selected)


def verify_process_roots(roots):
    """核对三项运行进程的 PID 与创建时刻，防止重启或 PID 复用后沿用旧冻结。"""
    if set(roots)!={'spring','agent','mysql'}:
        raise RuntimeError('F3必须登记Spring、Agent和MySQL三项进程身份')
    for name,row in roots.items():
        try:
            process=psutil.Process(int(row['pid']))
            actual=float(process.create_time())
            running=process.is_running()
        except (KeyError,TypeError,ValueError,psutil.Error) as error:
            raise RuntimeError(f'F3进程不可用：{name}') from error
        # Windows 创建时刻来自同一 psutil 接口；10毫秒容差只吸收JSON序列化，不接受重启。
        if not running or abs(actual-float(row['create_time']))>0.01:
            raise RuntimeError(f'F3进程身份漂移：{name}')
    return True


def capture_process_roots(pids):
    """从已完成健康冒烟的三个私有服务读取不可变进程身份，供后续每次正式动作复核。"""
    if set(pids)!={'spring','agent','mysql'}:
        raise ValueError('进程PID清单不完整')
    roots={name:dict(pid=int(pid),create_time=psutil.Process(int(pid)).create_time()) for name,pid in pids.items()}
    verify_process_roots(roots)
    return roots


def build(config_path,output_path):
    """依据私有预检配置生成一次性 F3；任何门槛、摘要或输入不符都拒绝写出。"""
    config=json.loads(Path(config_path).read_text('utf-8'))
    output=Path(output_path)
    if output.exists():raise RuntimeError('F3冻结文件已存在，禁止覆盖')
    identities=config.get('critical_identities',{})
    if sha256(identities.get('spec',''))!=SPEC_SHA256:raise RuntimeError('F0规格摘要漂移')
    if sha256(identities.get('content_review',''))!=CONTENT_REVIEW_SHA256:raise RuntimeError('用户认可审校稿摘要漂移')

    cases_path=Path(config['cases']).resolve();declaration=json.loads(cases_path.read_text('utf-8'))
    declared_cases(declaration)
    performance_ids=validate_performance_ids(declaration,config['performance_case_ids'])
    publication_path=Path(config['newdoc_publication']).resolve();newdoc_path=Path(config['newdoc_cases']).resolve()
    validate_inputs(json.loads(publication_path.read_text('utf-8')),json.loads(newdoc_path.read_text('utf-8')))

    gates=config.get('gate_results',{})
    if set(gates)!=REQUIRED_GATES or not all(value is True for value in gates.values()):
        raise RuntimeError('F3必需验收门槛未全部通过')
    budget=config.get('request_budget',{})
    if budget!={'agent_seconds':35,'spring_millis':35000}:
        raise RuntimeError('F3运行预算必须与已验收的35秒总预算一致')

    files=[Path(name).resolve() for name in config['files']]
    required={cases_path,Path(config['publication']).resolve(),publication_path,newdoc_path,
        Path(identities['spec']).resolve(),Path(identities['content_review']).resolve()}
    if not required.issubset(set(files)):raise RuntimeError('F3文件清单缺少正式输入或固定依据')
    digests={str(path):sha256(path) for path in files}
    for name,expected in config.get('expected_hashes',{}).items():
        resolved=str(Path(name).resolve())
        if digests.get(resolved)!=expected.lower():raise RuntimeError('候选或证据摘要不符：'+resolved)

    artifact=dict(config['spring_artifact'])
    artifact['java']=str(Path(artifact['java']).resolve());artifact['jar']=str(Path(artifact['jar']).resolve())
    if not Path(artifact['java']).is_file() or not Path(artifact['jar']).is_file():raise RuntimeError('Spring运行产物不完整')
    artifact['sha256']=sha256(artifact['jar'])
    apk=dict(config['apk']);apk['path']=str(Path(apk['path']).resolve())
    if sha256(apk['path'])!=str(apk['sha256']).lower():raise RuntimeError('复用APK身份漂移')
    roots=capture_process_roots(config['process_pids'])

    result=dict(stage='F3',ready=True,schema_version='ag08-f3/1',files=digests,
        cases=str(cases_path),publication=str(Path(config['publication']).resolve()),
        newdoc_publication=str(publication_path),newdoc_cases=str(newdoc_path),
        performance_case_ids=performance_ids,process_roots=roots,spring_artifact=artifact,
        apk=apk,request_budget=budget,candidate=config['candidate'],gate_results=gates)
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    return result


def main():
    """命令行入口只接受显式预检配置和新输出路径，避免隐式猜测正式候选。"""
    parser=argparse.ArgumentParser(description='生成AG08一次性F3正式冻结')
    parser.add_argument('--config',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();build(args.config,args.output)


if __name__=='__main__':main()
