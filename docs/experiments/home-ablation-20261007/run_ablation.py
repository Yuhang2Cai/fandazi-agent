"""五批首页消融执行器：专用设备安装冻结APK，逐批落盘；任何无效实验立即保留证据并退出。"""
from pathlib import Path
import hashlib,json,subprocess,time,sys

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/home-ablation-20261007'
APP=RUN/'android-app'
ADB=['C:/Users/caid0/AppData/Local/Android/Sdk/platform-tools/adb.exe','-P','5041','-s','emulator-5580']

def call(*args,check=True):
    """始终指定隔离ADB/设备，不自动切换到默认设备；返回完整错误供归档。"""
    result=subprocess.run([*ADB,*args],capture_output=True,text=True,encoding='utf-8',errors='replace')
    if check:assert result.returncode==0,result.stdout+result.stderr
    return result

def digest(path):
    """记录实际安装字节，防止把旧APK结果当成本轮消融产物。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    """校验来源及专用设备后执行五批；测试失败退出1，即使am instrument外层返回0也不会误报成功。"""
    assert 'RecyclerView_Perf_20261007' in call('emu','avd','name').stdout
    assert call('shell','getprop','sys.boot_completed').stdout.strip()=='1'
    manifest=json.loads((RUN/'source-manifest.json').read_text(encoding='utf-8'))
    assert all(digest(APP/r['path'])==r['sha256'] for r in manifest)
    call('shell','am','force-stop','com.google.android.apps.wellbeing')
    apks=[APP/'app/build/outputs/apk/debug/app-debug.apk',APP/'app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk']
    result={'apks':[{'path':str(p.relative_to(ROOT)),'sha256':digest(p),'bytes':p.stat().st_size} for p in apks],
            'sourceManifestSha256':digest(RUN/'source-manifest.json'),'batches':[],'adbPort':5041,'serial':'emulator-5580'}
    for package in ['com.fandazi.app','com.fandazi.app.test']:
        if call('shell','pm','path',package,check=False).stdout.strip():call('uninstall',package)
    for apk in apks:assert 'Success' in call('install',str(apk)).stdout
    for batch in range(1,6):
        call('shell','am','force-stop','com.fandazi.app')
        assert 'Success' in call('shell','pm','clear','com.fandazi.app').stdout
        call('shell','cmd','package','compile','--reset','com.fandazi.app')
        started=time.time()
        run=call('shell','am','instrument','-w','-r','-e','class','com.fandazi.app.experiment.HomeAblationTest','-e','batch',str(batch),'com.fandazi.app.test/androidx.test.runner.AndroidJUnitRunner',check=False)
        (RUN/f'instrument-{batch}.txt').write_text(run.stdout+'\n'+run.stderr,encoding='utf-8')
        pull=call('pull',f'/sdcard/Android/data/com.fandazi.app/files/performance/home-ablation-{batch}.json',str(RUN/f'batch-{batch}.json'),check=False)
        ok=run.returncode==0 and 'OK (1 test)' in run.stdout and pull.returncode==0
        record={'batch':batch,'passed':ok,'instrumentExit':run.returncode,'pullExit':pull.returncode,'elapsedSeconds':time.time()-started}
        result['batches'].append(record)
        (RUN/'run-summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(record),flush=True)
        if not ok:print(run.stdout[-7000:],flush=True);sys.exit(1)
        raw=json.loads((RUN/f'batch-{batch}.json').read_text(encoding='utf-8'))
        assert raw['completed'] and len(raw['samples'])==7
    call('shell','am','force-stop','com.fandazi.app')

if __name__=='__main__':main()
