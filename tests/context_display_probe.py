"""CC-04 专用展示传输探针：真实 Spring 只读目录和真实 Android，模型端为显式合成边界。

只用于验证最终卡片登记、进程恢复和客户端引用往返，不进行意图分类或自动指代绑定，
不能将此探针结果计入 CC-08/10 在线模型质量或完整 Agent 业务完成率。
"""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
import jwt
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import Response
from service.contracts import Contracts
from service.models import RunRequest
from service.spring_client import SpringToolClient
from service.streaming import EventStream
from service.engine import RunEngine


def build_probe():
    """仅允许显式合成部署，所有秘密经环境注入；缺配置拒绝启动，服务绑定由启动器限定本机。"""
    if os.environ.get("CONTEXT_DISPLAY_PROBE")!="1":raise ValueError("展示探针仅限显式合成验收")
    secret=os.environ["AGENT_INTERNAL_TOKEN"]
    output=Path(os.environ["CONTEXT_DISPLAY_PROBE_OUTPUT"])
    contracts=Contracts();client=SpringToolClient("http://127.0.0.1:8083",secret)
    card_factory=SimpleNamespace(contracts=contracts,_action=RunEngine._action)
    app=FastAPI()

    @app.post("/internal/v2/agent/runs")
    async def run(incoming:Request):
        """校验身份与严格 2.1 信封，仅首次列出真实目录，后续只确认引用已完整传输。"""
        raw=await incoming.json();contracts.request(raw);request=RunRequest.model_validate(raw)
        try:
            claims=jwt.decode(incoming.headers.get("Authorization","").removeprefix("Bearer "),secret,algorithms=["HS256"])
            if claims["sub"]!=request.user_id:raise ValueError("身份不匹配")
        except Exception as error:raise HTTPException(401,"内部身份无效") from error
        if request.schema_version!="2.1":raise HTTPException(400,"探针只接受 2.1")
        queue=asyncio.Queue();stream=EventStream(request,contracts,queue)
        await stream.emit("run_started",{})
        reference=request.context.get("selectionRef")
        if reference is None:
            result=await client.invoke("search_stores",{},request,"cc04-display-search")
            for row in result["stores"][:3]:await stream.emit("card",{"card":RunEngine._card(card_factory,"store",row,"open_store")})
            message="展示引用验收：目录来自真实后端。"
        else:
            # 这里只校验传输关联，绝不把“第二个”改成具体对象或赋予操作权限。
            evidence=request.context.get("presentationEvidence",[])
            if len(evidence)!=1 or evidence[0]["presentationId"]!=reference["presentationId"] or evidence[0]["version"]!=reference["version"]:
                raise HTTPException(400,"缺少对应展示证据")
            output.parent.mkdir(parents=True,exist_ok=True)
            with output.open("a",encoding="utf-8") as file:
                file.write(json.dumps(dict(session_id=request.session_id,trace_id=request.trace_id,query=request.query,
                    selection_ref=reference,evidence=evidence,visual_attention_proven=False),ensure_ascii=False)+"\n")
            message="展示引用已传回，列表顺序保持不变。"
        await stream.emit("text_delta",{"delta":message})
        await stream.emit("run_completed",{"message":message},"succeeded")
        chunks=[]
        while not queue.empty():chunks.append(await queue.get())
        return Response(b"".join(chunks),media_type="application/x-ndjson")
    return app
