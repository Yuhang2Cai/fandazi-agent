"""自有映射生命周期的离线反例；不扫描进程、不安装探针。"""
import copy
import importlib
import importlib.util
import unittest
from tests.test_ag06_preinstall import fixture as preinstall_fixture


def fixture():
    """手工冻结七状态预期；额外别名属于必须保留的负例。"""
    expected={'pid':10,'start_ticks':100,'file':[0,1,700],'page_size':4096}
    primary={'start':4096,'end':8192,'perms':'r-xp','offset':0}
    alias=dict(primary,start=12288,end=16384)
    names=['created','sealed','mapped','extra_mapping','alias_closed','preinstall','released']
    maps=[[],[],[primary],[primary,alias],[primary],[primary],[]]
    rows=[dict(phase=name,ns=i+1,pid=10,start_ticks=100,file=[0,1,700],threads=[10],
               maps_eof=True,maps=copy.deepcopy(entries)) for i,(name,entries) in enumerate(zip(names,maps))]
    return rows,expected


class OwnedLifecycleTests(unittest.TestCase):
    """拒绝把末态、同名路径或离线协议当作连续隔离和真实安装许可。"""
    def module(self):
        """缺实现须命中指定断言，避免把环境错误当作红测试。"""
        name='tests.ag06_performance.owned_lifecycle'
        self.assertIsNotNone(importlib.util.find_spec(name),'必须提供自有映射生命周期关联器')
        return importlib.import_module(name)

    def test_complete_controlled_sequence_keeps_install_blocked(self):
        """正常七状态只证明受控操作记录；不得宣称内核连续源。"""
        rows,expected=fixture(); result=self.module().validate_lifecycle(rows,expected)
        self.assertTrue(result['owned_sequence_observed'])
        self.assertFalse(result['live_install_allowed'])
        self.assertFalse(result['continuous_kernel_coverage'])

    def test_map_parser_uses_device_inode_not_name(self):
        """相同文件名不同inode不能误纳；目标多别名必须全部保留。"""
        raw=b'1000-2000 r-xp 00000000 00:01 700 /memfd:same (deleted)\n3000-4000 r-xp 00000000 00:01 701 /memfd:same (deleted)\n5000-6000 r-xp 00000000 00:01 700 /different\n'
        rows=self.module().parse_maps(raw,[0,1,700],True)
        self.assertEqual([v['start'] for v in rows],[4096,20480])
        for bad,eof in [(raw,False),(raw[:-1],True),(b'broken\n',True),(b'',True),(b'x'*(8*1024*1024+1),True)]:
            with self.subTest(size=len(bad),eof=eof):
                with self.assertRaises(ValueError):self.module().parse_maps(bad,[0,1,700],eof)

    def test_extra_alias_is_refused_before_install(self):
        """即使随后释放别名，额外映射当时不能获得安装前认可。"""
        rows,_=fixture()
        with self.assertRaisesRegex(ValueError,'^mapping_not_single$'):self.module().check_single_mapping(rows[3],4096)
        self.module().check_single_mapping(rows[2],4096)

    def test_mutations_cannot_hide_lifecycle_gaps(self):
        """缺阶段、换代次、错误权限及地址漂移等均不能被最终零映射掩盖。"""
        for fault in ['missing','order','clock','bool','pid','start','inode','thread','eof','address','offset','permission','release','alias','size']:
            rows,x=fixture()
            if fault=='missing':rows.pop(3)
            elif fault=='order':rows[1]['phase']='mapped'
            elif fault=='clock':rows[2]['ns']=1
            elif fault=='bool':rows[2]['pid']=True
            elif fault=='pid':rows[2]['pid']=11
            elif fault=='start':rows[2]['start_ticks']=101
            elif fault=='inode':rows[2]['file'][2]=701
            elif fault=='thread':rows[2]['threads']=[10,11]
            elif fault=='eof':rows[2]['maps_eof']=False
            elif fault=='address':rows[4]['maps'][0]['start']=0
            elif fault=='offset':rows[2]['maps'][0]['offset']=4096
            elif fault=='permission':rows[2]['maps'][0]['perms']='rw-p'
            elif fault=='release':rows[-1]['maps']=rows[2]['maps']
            elif fault=='alias':rows[3]['maps'].pop()
            elif fault=='size':rows[2]['maps'][0]['end']=12288
            with self.subTest(fault=fault):
                with self.assertRaises(ValueError):self.module().validate_lifecycle(rows,x)

    def test_cumulative_budget_counts_backend_preflight(self):
        """七个观测之外必须计原后端前置，超上限在启动前拒绝，不消费预算。"""
        module=self.module()
        self.assertTrue(hasattr(module,'validate_read_budget'),'必须合计后端前置线程读取')
        with self.assertRaisesRegex(ValueError,'^thread_read_budget$'):
            module.validate_read_budget(7,{'maps':7,'stat':7,'threads':7})
        self.assertEqual(module.validate_read_budget(6,{'maps':7,'stat':7,'threads':7}),
                         {'maps':6,'stat':6,'threads':7})
        for count in [True,-1,8]:
            with self.subTest(count=count):
                with self.assertRaises(ValueError):module.validate_read_budget(count,{'maps':7,'stat':7,'threads':7})

    def test_original_guard_is_called_and_failure_propagates(self):
        """原账本缺口必须原样拒绝；完整合成协议仍无真实安装许可。"""
        rows,x=fixture();ledger,evidence,expected=preinstall_fixture()
        joined=self.module().associate_preinstall(rows,x,ledger,evidence,expected)
        self.assertFalse(joined['live_install_allowed'])
        ledger['rows'][1]['error']={'stage':'maps','errno':3}
        with self.assertRaisesRegex(ValueError,'^process_unproven$'):
            self.module().associate_preinstall(rows,x,ledger,evidence,expected)
        with self.assertRaisesRegex(ValueError,'^ledger_version$'):
            self.module().associate_preinstall(rows,x,{'enumerated':436,'scanned':434,'vanished':[5504,5510]},None,None)


if __name__=='__main__':unittest.main()
