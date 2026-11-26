"""登记 AG08 正式轮次目录，避免不同候选覆盖同一批原始样本。

正式驱动只接受这里列出的目录。``formal-r1`` 与 ``formal-r2`` 保留两次首败，
``formal-r3`` 保留安全召回首败，``formal-r4`` 保留外部模型连接首败，
``formal-r5`` 保留 FAQ 预准入首败，``formal-r6`` 保留修复后质量通过和新文档
评分驱动首败，``formal-r7`` 保留重复发布身份首败，``formal-r8`` 用全新发布身份
复验新文档并保留性能证据身份误评分首败，``formal-r9`` 在修复评分驱动后只重跑
正式性能矩阵；新增轮次必须先建立新冻结。
"""


REGISTERED_FORMAL_FOLDERS = frozenset({
    "formal-r1",
    "formal-r2",
    "formal-r3",
    "formal-r4",
    "formal-r5",
    "formal-r6",
    "formal-r7",
    "formal-r8",
    "formal-r9",
})


def require_formal_folder(folder_name: str) -> str:
    """返回已登记目录名；未知目录立即失败，防止命令拼写产生无约束采样。"""

    if folder_name not in REGISTERED_FORMAL_FOLDERS:
        raise ValueError("未登记正式轮次")
    return folder_name
