"""AG07有界演练的真实Docker/MySQL备份适配；只能用于已登记的六个自有容器。

本模块不创建、启动或删除容器。父驱动先完成正常停写和资源登记，再将本适配组合到
发布后端；命令失败立即传播，容器内残余操作须由父驱动按完整ID清理并记录。
"""
from contextlib import contextmanager
import copy
import json
from pathlib import Path
import re
import tarfile
import time
import uuid
from tests.ag07_operations.command_stream import stream_command


def validate_records(sources,fresh):
    """连接前检查两组三角色、端口及源/新目标完全独立，不能把inspect结果反填期望。"""
    roles=('agent','spring','chroma');ids=set();volumes=set();names=set()
    if any(not isinstance(group,dict) or set(group)!=set(roles) for group in (sources,fresh)):
        raise ValueError('backup_roles_incomplete')
    for group,ports in ((sources,(13371,13372,18071)),(fresh,(13373,13374,18072))):
        for role,port in zip(roles,ports):
            row=group[role]
            fields={'id','name','image','owner','port','container_port','volume','database'}
            if (not isinstance(row,dict) or set(row)!=fields or row['port']!=port
                    or row['owner']!='ag07-20261027' or row['container_port']!=('8000/tcp' if role=='chroma' else '3306/tcp')
                    or not isinstance(row['id'],str) or re.fullmatch('[a-f0-9]{64}',row['id']) is None
                    or row['id'] in ids or row['volume'] in volumes or row['name'] in names
                    or any(not isinstance(row[key],str) or re.fullmatch('ag07-[a-z0-9-]+',row[key]) is None for key in ('name','volume'))
                    or not isinstance(row['image'],str) or re.fullmatch('sha256:[0-9a-f]{64}',row['image']) is None):
                raise ValueError('backup_target_scope_invalid')
            expected={'agent':'dianping_intent','spring':'fandazi_ag07','chroma':'index'}[role]
            if group is fresh:expected='ag07_restore_'+role
            if row['database']!=expected:raise ValueError('backup_database_scope_invalid')
            if group is fresh and row['image']!=sources[role]['image']:raise ValueError('backup_image_mismatch')
            ids.add(row['id']);volumes.add(row['volume']);names.add(row['name'])


class DockerBackupIO:
    """仅持有受信登记及内存凭据；64条命令/12次事实快照，每种导出/导入最多一次。"""
    def __init__(self,docker,sources,fresh,credentials,private_root):
        """校验本机工具和私有输出目录，不在构造时inspect或查询数据库。"""
        from operations.local_files import verify_private
        validate_records(sources,fresh)
        if not Path(docker).is_absolute() or not Path(docker).is_file():raise ValueError('docker_executable_required')
        self.docker=str(docker);self.sources=copy.deepcopy(sources);self.fresh=copy.deepcopy(fresh)
        self.credentials=copy.deepcopy(credentials);self.private=Path(private_root);verify_private(self.private)
        if set(credentials)!={'source_agent','source_spring','fresh_agent','fresh_spring'} or any(
                not isinstance(v,dict) or set(v)!={'password'} or not isinstance(v['password'],str) or not v['password']
                for v in credentials.values()):raise ValueError('private_database_credentials_required')
        self.commands=0;self.fact_reads=0;self.dumped=set();self.restored=set()

    @staticmethod
    def clock():
        """编排共用单调时钟，不能使用墙钟调整扩大窗口。"""
        return time.monotonic()

    def _command(self,args,*,max_bytes=1024*1024,timeout=15,input_path=None):
        """每个已冻结命令先消费预算；不记录inspect的Env或数据库错误原文。"""
        if self.commands>=64:raise ValueError('docker_command_budget')
        self.commands+=1
        yield from stream_command([self.docker,*args],timeout=timeout,max_bytes=max_bytes,input_path=input_path)

    def _container(self,role,*,fresh=False):
        """每次有副作用前重新inspect完整ID及隔离配置，不依赖可能过期的名称。"""
        from scripts.operations.targets import validate_container
        record=(self.fresh if fresh else self.sources)[role]
        actual=json.loads(b''.join(self._command(['inspect',record['id']])))
        if not isinstance(actual,list) or len(actual)!=1:raise ValueError('docker_inspect_incomplete')
        result=validate_container({k:v for k,v in record.items() if k!='database'},actual[0],require_stopped=role=='chroma')
        if role!='chroma' and not result['running']:raise ValueError('database_not_running')
        return {key:record[key] for key in ('id','owner','database','image')}

    def observe_sources(self):
        """来源必须实际匹配；索引写者保持停止，两库仍运行以支持只读快照与dump。"""
        return {role:self._container(role) for role in ('agent','spring','chroma')}

    @contextmanager
    def _connection(self,role,*,fresh=False,select_database=True):
        """只连接登记字面端口，秘密不进入URL/日志；连接与所有游标始终有界关闭。"""
        import pymysql
        record=(self.fresh if fresh else self.sources)[role]
        password=self.credentials[('fresh_' if fresh else 'source_')+role]['password']
        connection=pymysql.connect(host='127.0.0.1',port=record['port'],user='root',password=password,
            database=record['database'] if select_database else None,charset='utf8mb4',autocommit=True,
            connect_timeout=3,read_timeout=10,write_timeout=10)
        try:yield connection
        finally:connection.close()

    @contextmanager
    def _index_copy(self,*,fresh=False,deadline):
        """Docker cp支持已停容器；只读源卷流入私有临时文件，退出只删本次自建副本。"""
        self._container('chroma',fresh=fresh)
        record=(self.fresh if fresh else self.sources)['chroma']
        path=self.private/('ag07-index-snapshot-'+uuid.uuid4().hex+'.tar')
        try:
            with path.open('xb') as output:
                for chunk in self._command(['cp',record['id']+':/data/.','-'],max_bytes=256*1024*1024,
                                           timeout=min(120,max(.001,deadline-self.clock()))):output.write(chunk)
            if self.clock()>=deadline:raise TimeoutError('index_copy_deadline')
            yield path
        finally:path.unlink(missing_ok=True)

    def _facts(self,*,fresh=False,deadline):
        """双库全表与索引本体分别取证，任何一部分未知都不能返回完整facts。"""
        from scripts.operations.backup_facts import database_facts,index_facts
        if self.fact_reads>=12:raise ValueError('backup_fact_read_budget')
        self.fact_reads+=1;result={};records=self.fresh if fresh else self.sources
        for role in ('agent','spring'):
            self._container(role,fresh=fresh)
            with self._connection(role,fresh=fresh) as connection:
                result[role]=database_facts(connection,role,records[role]['database'],deadline)
        with self._index_copy(fresh=fresh,deadline=deadline) as path:
            result['chroma']=index_facts(path,self.private,deadline)
        return result

    def snapshot_sources(self):
        """单次读取最多30秒；上层仍核停写凭证总120秒，不能以局部重置延长期限。"""
        return self._facts(deadline=self.clock()+30)

    def dump_chunks(self,role):
        """每库一次受信mysqldump；提前关闭生成器或失败不退额度、不自动第二份导出。"""
        from scripts.operations.backup import mysql_command
        if role not in ('agent','spring') or role in self.dumped:raise ValueError('dump_once_required')
        target=self._container(role);self.dumped.add(role)
        command=mysql_command(self.docker,target)
        yield from self._command(command[1:],timeout=60,max_bytes=256*1024*1024)

    def index_chunks(self):
        """索引只归档一次，写者须已停；各次事实摘要读取不伪装额外可恢复备份集。"""
        if 'chroma' in self.dumped:raise ValueError('dump_once_required')
        target=self._container('chroma');self.dumped.add('chroma')
        yield from self._command(['cp',target['id']+':/data/.','-'],timeout=60,max_bytes=256*1024*1024)

    def observe_fresh(self,requested):
        """真实查询新库不存在、索引卷无文件；源ID/卷已在静态登记排除，绝不覆盖。"""
        result={}
        for role in ('agent','spring','chroma'):
            result[role]={**self._container(role,fresh=True),'exists':False}
            if role=='chroma':
                with self._index_copy(fresh=True,deadline=self.clock()+15) as path,tarfile.open(path) as archive:
                    result[role]['exists']=any(member.isfile() or member.issym() or member.islnk() for member in archive)
            else:
                with self._connection(role,fresh=True,select_database=False) as connection,connection.cursor() as cursor:
                    cursor.execute('SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s',(self.fresh[role]['database'],))
                    result[role]['exists']=cursor.fetchone()[0]!=0
        return result

    def restore_file(self,role,path,target,deadline):
        """只恢复已核新的自有目标；源库不写，不开放入口。失败后的目标须留痕清理。"""
        from scripts.operations.backup import mysql_command
        if role not in self.fresh or role in self.restored:raise ValueError('restore_once_required')
        expected={**self._container(role,fresh=True),'exists':False}
        if target!=expected:raise ValueError('restore_target_changed')
        if self.clock()>=deadline:raise TimeoutError('restore_deadline')
        self.restored.add(role)
        if role=='chroma':
            args=['cp','-',target['id']+':/data']
        else:
            # CREATE DATABASE不带IF NOT EXISTS：若外部已创建则拒绝，不接管或清空。
            with self._connection(role,fresh=True,select_database=False) as connection,connection.cursor() as cursor:
                cursor.execute('CREATE DATABASE `'+target['database']+'` CHARACTER SET utf8mb4')
            # 命令生成器同时接收原逻辑库名以防重定向；实际容器ID仍是新目标。
            command_target={k:v for k,v in target.items() if k!='exists'}
            command_target['database']=self.sources[role]['database']
            args=mysql_command(self.docker,command_target,restore_database=target['database'])[1:]
        for _ in self._command(args,timeout=min(120,max(.001,deadline-self.clock())),max_bytes=1024*1024,input_path=path):pass
        if self.clock()>=deadline:raise TimeoutError('restore_deadline')

    def verify_restored(self,targets,deadline):
        """三类恢复都执行后再读完整事实；成功不代表业务服务回读，后者由父驱动另核。"""
        if self.restored!={'agent','spring','chroma'}:raise ValueError('restore_incomplete')
        return self._facts(fresh=True,deadline=deadline)
