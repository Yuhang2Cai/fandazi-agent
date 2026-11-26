"""专属内核启动守卫测试；仅检查参数，不启动容器或虚拟机。"""
import importlib.util
import tempfile
import unittest
from pathlib import Path


class GuestEnvironmentTests(unittest.TestCase):
    """确保配置变化不能把guest观察变成共享宿主观察。"""

    def setUp(self):
        """先用指定断言建立守卫缺失的红测试。"""
        self.assertIsNotNone(importlib.util.find_spec('tests.ag06_performance.guest_environment'),
                             'E8KE 必须拒绝客体环境的共享内核透传')
        from tests.ag06_performance import guest_environment
        self.module = guest_environment

    def test_exact_arguments(self):
        """核对无网络/无额外能力和纯TCG参数，防止默认为KVM或共享目录。"""
        with tempfile.TemporaryDirectory() as folder:
            commands = self.module.commands('sha256:' + '1' * 64, Path(folder))
            self.module.validate(commands, 'sha256:' + '1' * 64, Path(folder))
            self.assertIn('none', commands['docker'])
            self.assertIn('q35,accel=tcg', commands['qemu'])
            self.assertNotIn('-enable-kvm', commands['qemu'])
            self.assertNotIn('--cap-add', commands['docker'])

    def test_modified_scope_rejected(self):
        """拒绝权限、网络、设备、磁盘、共享文件与QMP端口注入。"""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = 'sha256:' + '2' * 64
            for key, extra in [('docker', ['--privileged']), ('docker', ['--device', '/dev/kvm']),
                               ('docker', ['--cap-add', 'BPF']), ('docker', ['--network', 'host']),
                               ('qemu', ['-virtfs', 'local,path=/']), ('qemu', ['-drive', 'file=host.img']),
                               ('qemu', ['-qmp', 'tcp:0.0.0.0:4444,server']), ('qemu', ['-enable-kvm'])]:
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    data = self.module.commands(image, root)
                    data[key].extend(extra)
                    self.module.validate(data, image, root)

    def test_image_and_path_binding(self):
        """标签不是冻结镜像身份，外部目录也不能替换绑定的任务输入。"""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                self.module.commands('python:latest', root)
            image = 'sha256:' + '3' * 64
            data = self.module.commands(image, root)
            with self.assertRaises(ValueError):
                self.module.validate(data, image, root / 'different')


if __name__ == '__main__':
    unittest.main()
