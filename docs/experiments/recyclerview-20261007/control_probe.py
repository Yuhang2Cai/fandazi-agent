"""仅在专用模拟器补测系统设置列表，作为环境参考；不同应用和帧采集路径不能充当产品优化基线。"""
from pathlib import Path
import subprocess,json,time,math

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'.runtime/recyclerview-20261007'
ADB=['C:/Users/caid0/AppData/Local/Android/Sdk/platform-tools/adb.exe','-P','5041','-s','emulator-5580']

def call(*args):
    """固定设备且检查退出码，失败不尝试其他设备。"""
    result=subprocess.run([*ADB,*args],capture_output=True,text=True,encoding='utf-8',errors='replace')
    assert result.returncode==0,result.stderr+result.stdout
    return result.stdout

def swipe(index):
    """交替上下滚动同一个设置列表，不点击或更改任何系统设置。"""
    start,end=(1900,700) if index%2==0 else (700,1900)
    call('shell','input','swipe','540',str(start),'540',str(end),'500')

call('shell','am','start','-a','android.settings.SETTINGS')
time.sleep(3)
for index in range(4):swipe(index)
call('shell','dumpsys','gfxinfo','com.android.settings','reset')
for index in range(10):swipe(index)
time.sleep(1)
raw=call('shell','dumpsys','gfxinfo','com.android.settings','framestats')
(RUN/'settings-control-framestats.txt').write_text(raw,encoding='utf-8')
durations=[]
header=None
for line in raw.splitlines():
    cells=line.strip().rstrip(',').split(',')
    if cells and cells[0]=='Flags' and 'FrameCompleted' in cells:
        header=cells;continue
    if header and len(cells)==len(header) and cells[0].isdigit():
        row=dict(zip(header,cells))
        if int(row['Flags'])!=0:continue
        nanos=int(row['FrameCompleted'])-int(row['IntendedVsync'])
        if 0<nanos<60_000_000_000:durations.append(nanos/1e6)
assert durations,'系统设置帧样本为空，环境参考不可用'
durations.sort()
result={'scope':'系统设置列表环境参考；非相同UI，非FrameMetrics同口径正式对照','samples':len(durations),
        'p50Ms':durations[math.ceil(len(durations)*.5)-1],'p95Ms':durations[math.ceil(len(durations)*.95)-1],
        'p99Ms':durations[math.ceil(len(durations)*.99)-1],'over16_67Ratio':sum(x>16.666667 for x in durations)/len(durations),'durationsMs':durations}
(RUN/'settings-control.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='durationsMs'},ensure_ascii=False))
