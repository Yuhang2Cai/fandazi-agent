"""AG06 专属诊断内核启动参数：宿主无观察能力，仅允许无透传的TCG客体。

本模块不启动任何进程。调用者在离线验证并冻结输入后使用固定命令，
再核对实际Docker配置和客体输出；参数正确不等于环境或连续来源已验证。
"""
import re
from pathlib import Path


def commands(image, case):
    """生成固定外层容器及QEMU命令；镜像须为摘要，case须为本任务目录。

    返回两个参数列表，无shell字符串；只允许case目录只读绑定。实际
    目录归属、输入文件摘要和生命周期由调用者在创建前核对，不接受额外参数。
    """
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image):
        raise ValueError('image_not_frozen')
    # 解析目录后固定唯一输入挂载，避免后续偷偷替换另一宿主路径。
    root = Path(case).resolve()
    docker = ['docker', 'create', '--name', 'ag06-e8ke-guest', '--label', 'ag06.diagnostic=E8KE-guest',
              '--user', '65534:65534', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
              '--network', 'none', '--read-only', '--cpus', '0.5', '--memory', '512m',
              '--pids-limit', '32', '--mount', 'type=bind,source=' + str(root) + ',target=/case,readonly',
              '--entrypoint', 'python', image, '-I', '-S', '-B', '/case/run_guest.py']
    # 明确关闭默认设备、网络与交互端口；不能依赖QEMU可能变化的默认行为。
    qemu = ['/usr/bin/qemu-system-x86_64', '-machine', 'q35,accel=tcg', '-cpu', 'max',
            '-smp', '1', '-m', '256M', '-nodefaults', '-no-reboot', '-display', 'none',
            '-monitor', 'none', '-serial', 'stdio', '-nic', 'none',
            '-kernel', '/case/kernel', '-initrd', '/case/initramfs.cpio',
            '-append', 'console=ttyS0 rdinit=/init panic=-1 maxcpus=1']
    return {'docker': docker, 'qemu': qemu}


def validate(value, image, case):
    """只接受精确固定参数；所有网络、权限、设备或路径变化均抛ValueError。"""
    expected = commands(image, case)
    # 采用完整比较而非危险选项黑名单，防止通过另一个同义参数引入透传。
    if value != expected:
        raise ValueError('guest_scope_changed')
    return {'scope': 'dedicated_tcg_guest', 'host_probe_allowed': False,
            'continuous_source_verified': False, 'runtime_verified': False}
