"""AG07动作入口：尚未实现的阶段明确阻塞，禁止用清单合法替代业务通过。"""
import argparse
import json

from tests.ag07_operations.manifest import GROUPS


def main(argv=None):
    """解析固定动作ID；00仅建立登记，后续步骤逐项接入实际执行器。"""
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['action'])
    parser.add_argument('--id', required=True, choices=sorted('ag07.' + group for group in GROUPS))
    args = parser.parse_args(argv)
    # 阶段尚未闭合时必须非零退出，不能产生成功占位证据或调用未来动作。
    print(json.dumps({'action_id': args.id, 'status': 'blocked',
                      'reason': 'implementation_not_ready', 'model_sends': 0}))
    return 3


if __name__ == '__main__':
    raise SystemExit(main())
