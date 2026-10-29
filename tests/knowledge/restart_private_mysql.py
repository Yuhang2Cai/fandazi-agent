"""恢复已存在的AG08私有MySQL目录，不初始化、清库或改凭据；保存重启与历史事实检查证据。"""
import json
import socket
import subprocess
import time
from pathlib import Path
import psutil
import pymysql
from tests.knowledge.private_mysql import ROOT, MYSQL_BIN


def main():
    """仅当原数据目录无存活实例且19336空闲才启动；就绪后核对目录及原失败订单，不重发任何交易。"""
    target=ROOT/'mysql-process-r4.json'
    if target.exists():raise RuntimeError('已有重启身份，拒绝重复操作')
    data=(ROOT/'mysql-data').resolve();exe=(MYSQL_BIN/'mysqld.exe').resolve()
    if not data.is_relative_to(ROOT.resolve()) or not (data/'auto.cnf').is_file():raise RuntimeError('原数据目录不存在')
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',19336))==0:raise RuntimeError('端口已有实例')
    # 避免原实例在恢复中尚未监听；只检查同目录的mysqld，不终止任何进程。
    for process in psutil.process_iter(['name','cmdline']):
        if (process.info['name'] or '').lower()=='mysqld.exe' and any(str(data).lower() in str(arg).lower() for arg in process.info['cmdline'] or []):
            raise RuntimeError('原数据目录仍有存活进程')
    args=[str(exe),'--no-defaults',f'--datadir={data}','--port=19336','--bind-address=127.0.0.1',
        '--mysqlx=0','--skip-name-resolve','--innodb-buffer-pool-size=67108864','--console']
    with (ROOT/'mysql-server-r4.log').open('xb') as log:
        process=subprocess.Popen(args,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
    identity=dict(launcherPid=process.pid,processes=[],executable=str(exe),datadir=str(data),port=19336,generation=4)
    target.write_text(json.dumps(identity,indent=2),'utf-8')
    private=json.loads((ROOT/'mysql-private.json').read_text('utf-8'));started=time.monotonic();connection=None
    while time.monotonic()-started<45:
        if process.poll() is not None:raise RuntimeError('私有MySQL重启退出，保留日志')
        try:
            connection=pymysql.connect(host='127.0.0.1',port=19336,user=private['username'],password=private['password'],
                database='fandazi_ai',connect_timeout=2,autocommit=True,cursorclass=pymysql.cursors.DictCursor)
            break
        except pymysql.MySQLError:time.sleep(.5)
    if connection is None:raise RuntimeError('私有MySQL未按时就绪')
    with connection.cursor() as cursor:
        cursor.execute('SELECT @@datadir AS datadir,@@port AS port,VERSION() AS version');server=cursor.fetchone()
        if Path(server['datadir']).resolve()!=data or server['port']!=19336:raise RuntimeError('数据库身份不匹配')
        cursor.execute('SELECT public_id,status FROM group_buy_orders WHERE public_id IN (%s,%s)',
            ('2c97b29c-67ad-4894-9164-b6244a00ebfb','a8eca271-4e13-4483-a8d7-87fab9f17630'));orders=cursor.fetchall()
    connection.close()
    observed=[psutil.Process(process.pid),*psutil.Process(process.pid).children(recursive=True)]
    identity['processes']=[dict(pid=p.pid,createTime=p.create_time()) for p in observed if Path(p.exe()).name.lower()=='mysqld.exe']
    target.write_text(json.dumps(identity,indent=2),'utf-8')
    with (ROOT/'mysql-restart-r4-readback.json').open('x',encoding='utf-8') as stream:json.dump(dict(server=server,orders=orders),stream,indent=2)
    assert {row['public_id']:row['status'] for row in orders}=={
        '2c97b29c-67ad-4894-9164-b6244a00ebfb':'PENDING_PAYMENT','a8eca271-4e13-4483-a8d7-87fab9f17630':'PAID'}
    print(json.dumps(dict(ready=True,port=19336,retained_failure_orders=len(orders))))


if __name__=='__main__':main()
