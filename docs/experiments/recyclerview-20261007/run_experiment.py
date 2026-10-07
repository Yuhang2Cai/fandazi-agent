"""在独立ADB/模拟器执行固定三批实验；只安装本次冻结APK，保存退出码、原始指标和安全环境信息。"""
from pathlib import Path
import hashlib,json,subprocess,time,urllib.request,sys

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/recyclerview-20261007'
ADB=['C:/Users/caid0/AppData/Local/Android/Sdk/platform-tools/adb.exe','-P','5041','-s','emulator-5580']

def call(*args,check=True):
    """每条设备命令固定专用ADB和设备序列号，异常时保留诊断，不切换默认设备。"""
    result=subprocess.run([*ADB,*args],capture_output=True,text=True,encoding='utf-8',errors='replace')
    if check:assert result.returncode==0,result.stderr+result.stdout
    return result

def metrics():
    """只读本实验图片服务计数，不读取业务接口或其他会话私有数据。"""
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:18189/metrics') as response:return json.load(response)

def main():
    """按已冻结测试运行三批；任一失败立即保留证据退出，不把跳过样本并入成功统计。"""
    apps=[RUN/'android-app/app/build/outputs/apk/debug/app-debug.apk',RUN/'android-app/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk']
    evidence={'apks':[{ 'path':str(p.relative_to(ROOT)), 'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in apps],
        'adbPort':5041,'serial':'emulator-5580','batches':[]}
    # 新AVD仅用于本实验；精确卸载目标旧包，不影响默认ADB或其他模拟器。
    for package in ['com.fandazi.app','com.fandazi.app.test','com.dirror.music']:
        if call('shell','pm','path',package,check=False).stdout.strip():call('uninstall',package)
    for apk in apps:assert 'Success' in call('install',str(apk)).stdout
    for key in ['ro.build.version.release','ro.build.version.sdk','ro.product.cpu.abi']:
        evidence[key]=call('shell','getprop',key).stdout.strip()
    evidence['display']=call('shell','dumpsys','display').stdout
    for batch in range(1,4):
        call('shell','am','force-stop','com.fandazi.app')
        assert 'Success' in call('shell','pm','clear','com.fandazi.app').stdout
        call('shell','cmd','package','compile','--reset','com.fandazi.app')
        before=metrics();start=time.time()
        result=call('shell','am','instrument','-w','-r','-e','class','com.fandazi.app.experiment.RecyclerPerformanceExperiment','-e','batch',str(batch),'com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner',check=False)
        (RUN/f'instrument-batch-{batch}.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        output=RUN/f'batch-{batch}.json'
        pull=call('pull',f'/sdcard/Android/data/com.fandazi.app/files/performance/recycler-experiment-{batch}.json',str(output),check=False)
        ok=result.returncode==0 and 'OK (1 test)' in result.stdout and pull.returncode==0
        evidence['batches'].append({'batch':batch,'exit':result.returncode,'passed':ok,'elapsedSeconds':time.time()-start,'imageBefore':before,'imageAfter':metrics()})
        (RUN/'run-summary.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(evidence['batches'][-1],ensure_ascii=False),flush=True)
        if not ok:print(result.stdout[-5000:],flush=True);sys.exit(1)
        data=json.loads(output.read_text(encoding='utf-8'))
        assert data['completed'] and len(data['samples'])==6
    call('shell','am','force-stop','com.fandazi.app')

if __name__=='__main__':main()
