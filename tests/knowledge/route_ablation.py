"""AG08决策模型输入对照：隔离长正反例目录的影响，不修改生产模板或第一层规则。"""

import hashlib
import json
import os
import time
from pathlib import Path
from dotenv import dotenv_values
from tests.knowledge.private_mysql import ROOT
from tests.knowledge.route_probe import CASES


def main(experiment="criteria"):
    """预先冻结同模型同阈值两臂16题；全部响应留存，不经第三层修补第二层比较结果。"""
    if experiment not in {"criteria", "state", "aliases"}:
        raise ValueError("未知的预登记对照")
    prefix = {"criteria":"route-ablation-r1", "state":"route-state-ablation-r1", "aliases":"route-alias-ablation-r1"}[experiment]
    output = ROOT / (prefix + ".jsonl")
    freeze = ROOT / (prefix + "-freeze.json")
    if output.exists() or freeze.exists():
        raise RuntimeError("对照证据已存在")
    from intent.template_loader import load_intent_template
    from intent.decision_model_adapter import build_decision_state, validate_scores
    from typesafe_sdk import TypeSafeClient, RetryPolicy
    repository = Path(__file__).resolve().parents[2]
    template = load_intent_template(repository / "config/intent_templates.yaml")
    # 一次只改变criteria的例句展开；说明、13标签、state、模型、超时和请求顺序保持一致。
    complete = template.to_choice_question()
    compact = {**complete, "criteria": {item.name: item.description for item in template.intents}}
    cases = CASES + [("你好", "greeting"), ("附近有什么火锅店", "store_recommendation"),
                     ("查看我已购买的团购券", "group_buy_order"), ("帮我修电脑", "out_of_scope")]
    arms = {"complete": complete, "description_only": compact}
    candidate_name = "description_only"
    if experiment == "state":
        # 上轮删例句没有收益。本轮只把被判断的state改成用户原文，完整规则仍在questions中。
        # 官方接口将state定义为待判断内容；这里检验背景指令是否被一起当作用户的多目标请求。
        arms = {"complete": complete, "query_only": complete}
        candidate_name = "query_only"
    aliases = dict(greeting="问候身份介绍",chitchat="日常闲聊",store_recommendation="门店推荐",
        deal_recommendation="团购套餐推荐与详情",store_info="门店资料查询",review_query="评价查询发布",
        group_buy_order="购买与本人团购订单券",coupon="本人优惠券事实查询",refund_after_sale="本人退款申请进度",
        complaint="具体投诉准备提交进度",faq="平台规则与操作方法说明",out_of_scope="不支持的需求",composite="多个独立目标")
    if experiment == "aliases":
        # 只改变供应商选择项的显示名称，职责/例句仍原样；输出反向映射供同一金标比较。
        # 检验英文短标签是否压过业务描述；这不是正式协议变更，也不自动采用到产品。
        instructions=complete["instructions"]
        for label in sorted(aliases,key=len,reverse=True):
            instructions=instructions.replace(label,aliases[label])
        renamed={**complete,"instructions":instructions,"criteria":{aliases[key]:value for key,value in complete["criteria"].items()}}
        arms={"complete":complete,"semantic_names":renamed};candidate_name="semantic_names"
    freeze.write_text(json.dumps(dict(cases=cases, arms=arms, state_format=build_decision_state("待填入原问题"),
        purpose="开发集因果对照，不是正式质量集或服务端到端",
        candidate_state="仅用户原文" if experiment == "state" else "保持完整背景state",
        alias_mapping=aliases if experiment == "aliases" else None,
        gate="候选须至少15/16正确，四个方法问题全部正确，业务及控制题不低于完整臂；未达门槛不采用",
        timeout=8, retries=0, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()), ensure_ascii=False, indent=2), "utf-8")
    model = dotenv_values("D:/project/-Demo-master/.env")
    rows = []
    with TypeSafeClient(api_key=model.get("DASHSCOPE_API_KEY") or os.environ["DASHSCOPE_API_KEY"],
        base_url="https://ws-9h27jfsn38izuj2y.cn-beijing.maas.aliyuncs.com/compatible-mode",
        timeout=8, retry=RetryPolicy(max_retries=0)) as client, output.open("x", encoding="utf-8") as stream:
        for index, (query, expected) in enumerate(cases, 1):
            # 逐题交替先后顺序减弱连接预热偏差，仍为单主Agent顺序请求，不叠加其它负载。
            for arm in (list(arms) if index % 2 else list(reversed(arms))):
                row = dict(id=index, arm=arm, query=query, expected=expected)
                started = time.perf_counter()
                try:
                    state = query if arm == "query_only" else build_decision_state(query)
                    answer = client.system_one(model="decision-model-preview", state=state, questions={"intent": arms[arm]}).choices["intent"]
                    choice, probabilities=answer.choice,answer.probabilities
                    if arm == "semantic_names":
                        inverse={value:key for key,value in aliases.items()}
                        row["provider_choice"]=choice
                        choice=inverse[choice];probabilities={inverse[key]:value for key,value in probabilities.items()}
                    row.update(predicted=choice, confidence=answer.confidence,
                               scores=validate_scores(choice, answer.confidence, probabilities))
                except Exception as error:
                    row["error_type"] = type(error).__name__
                row["elapsed_ms"] = round((time.perf_counter()-started)*1000, 2)
                row["correct"] = row.get("predicted") == expected
                stream.write(json.dumps(row, ensure_ascii=False)+"\n"); stream.flush(); rows.append(row)
                print(json.dumps({key: row.get(key) for key in ("id", "arm", "predicted", "correct")}), flush=True)
    summary = {arm: dict(total=16, correct=sum(row["correct"] for row in rows if row["arm"] == arm),
                        failed=[row["id"] for row in rows if row["arm"] == arm and not row["correct"]]) for arm in arms}
    candidate=summary[candidate_name]
    summary["adoptable"] = candidate["correct"] >= 15 and not set(candidate["failed"]).intersection(range(1,5)) and all(
        not before["correct"] or next(after for after in rows if after["arm"]==candidate_name and after["id"]==before["id"])["correct"]
        for before in rows if before["arm"]=="complete" and before["id"]>=5)
    (ROOT / (prefix + "-summary.json")).write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    return 0 if summary["adoptable"] else 2


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser(description="独立编号的criteria或state对照，不覆盖既有证据")
    parser.add_argument("--experiment",choices=("criteria","state","aliases"),default="criteria")
    raise SystemExit(main(parser.parse_args().experiment))
