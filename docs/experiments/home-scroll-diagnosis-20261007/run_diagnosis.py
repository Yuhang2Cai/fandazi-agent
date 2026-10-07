"""定向排查宿主入口：固定专用设备、三批新进程和安全输出，不连接默认ADB或真实业务服务。"""
from pathlib import Path
import hashlib,json,subprocess,time,sys,urllib.request

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/home-scroll-diagnosis-20261007'
SNAPSHOT=ROOT/'.runtime/recyclerview-20261007/android-app'
ADB=['C:/Users/caid0/AppData/Local/Android/Sdk/platform-tools/adb.exe','-P','5041','-s','emulator-5580']

def call(*args,check=True):
    """设备目标不可省略；命令错误立即暴露，不将环境错误当成有效实验失败。"""
    result=subprocess.run([*ADB,*args],capture_output=True,text=True,encoding='utf-8',errors='replace')
    if check:assert result.returncode==0,result.stdout+result.stderr
    return result

def digest(path):
    """仅归档构建及脚本摘要，便于复核产物与冻结来源的一致性。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    """测量前核实AVD名称并冻结环境，按计划顺序完成三批，失败时保存已完成数据。"""
    assert 'RecyclerView_Perf_20261007' in call('emu','avd','name').stdout
    assert call('shell','getprop','sys.boot_completed').stdout.strip()=='1'
    # 上一轮已确认数字健康ANR会遮挡实验，本轮仅在专用AVD预先停止该包并记录处理。
    call('shell','am','force-stop','com.google.android.apps.wellbeing')
    apks=[SNAPSHOT/'app/build/outputs/apk/debug/app-debug.apk',SNAPSHOT/'app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk']
    evidence={'avd':'RecyclerView_Perf_20261007','adbPort':5041,'serial':'emulator-5580','conditioning':'force-stop com.google.android.apps.wellbeing on dedicated AVD',
              'apks':[{'path':str(p.relative_to(ROOT)),'sha256':digest(p),'bytes':p.stat().st_size} for p in apks],
              'testSha256':digest(Path(__file__).with_name('HomeScrollDiagnosisTest.kt')),'batches':[]}
    for package in ['com.fandazi.app','com.fandazi.app.test']:
        if call('shell','pm','path',package,check=False).stdout.strip():call('uninstall',package)
    for apk in apks:assert 'Success' in call('install',str(apk)).stdout
    for batch in range(1,4):
        call('shell','am','force-stop','com.fandazi.app')
        assert 'Success' in call('shell','pm','clear','com.fandazi.app').stdout
        call('shell','cmd','package','compile','--reset','com.fandazi.app')
        started=time.time()
        result=call('shell','am','instrument','-w','-r','-e','class','com.fandazi.app.experiment.HomeScrollDiagnosisTest','-e','batch',str(batch),'com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner',check=False)
        (RUN/f'instrument-{batch}.txt').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        pull=call('pull',f'/sdcard/Android/data/com.fandazi.app/files/performance/home-diagnosis-{batch}.json',str(RUN/f'batch-{batch}.json'),check=False)
        ok=result.returncode==0 and 'OK (1 test)' in result.stdout and pull.returncode==0
        record={'batch':batch,'exit':result.returncode,'passed':ok,'elapsedSeconds':time.time()-started}
        evidence['batches'].append(record)
        (RUN/'run-summary.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(record),flush=True)
        if not ok:print(result.stdout[-6000:],flush=True);sys.exit(1)
        data=json.loads((RUN/f'batch-{batch}.json').read_text(encoding='utf-8'))
        assert data['completed'] and len(data['samples'])==5
    call('shell','am','force-stop','com.fandazi.app')

if __name__=='__main__':main()
