"""记忆内部 API：身份只取短期 JWT 的 sub，Spring 不能传入任意 owner 覆盖。"""

import asyncio
import os

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from service.auth import verify


class MemoryEdit(BaseModel):
    """纠正请求只接受文本和乐观版本，拒绝身份、状态和到期时间注入。"""
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=256)
    version: int = Field(ge=1)


class MemoryConfirm(BaseModel):
    """敏感同意不做字符串/数字强制转换，默认拒绝敏感保存。"""
    model_config = ConfigDict(extra="forbid")
    sensitive: StrictBool = False
    version: int = Field(ge=1)


def memory_router(ensure_engine, secret_override):
    """复用服务依赖和鉴权策略；响应不包含数据库连接或跨用户索引内容。"""
    router = APIRouter(prefix="/internal/v1/agent/memories")

    async def call(authorization, method, *args):
        """先确定调用者身份，再执行归属政策；网络和私密异常统一为安全503。"""
        claims = verify(authorization, secret_override if secret_override is not None else os.getenv("AGENT_INTERNAL_TOKEN", ""))
        engine = await ensure_engine()
        manager = getattr(engine, "memory", None)
        if manager is None:
            raise HTTPException(503, "记忆服务未配置")
        try:
            return await asyncio.to_thread(getattr(manager, method), claims["sub"], *args)
        except KeyError as error:
            raise HTTPException(404, "记忆不存在") from error
        except ValueError as error:
            raise HTTPException(409, "内容或状态已变化，请重新加载") from error
        except Exception as error:
            raise HTTPException(503, "记忆服务暂不可用") from error

    @router.get("")
    async def listing(authorization: str | None = Header(default=None)):
        """只读取本人管理视图，游客没有记忆入口。"""
        return {"items": await call(authorization, "list")}

    @router.put("/{memory_id}")
    async def edit(memory_id: str, body: MemoryEdit, authorization: str | None = Header(default=None)):
        """实际纠正通过版本比较，不允许客户端覆盖状态与来源。"""
        return await call(authorization, "edit", memory_id, body.value, body.version)

    @router.post("/{memory_id}/confirm")
    async def confirm(memory_id: str, body: MemoryConfirm, authorization: str | None = Header(default=None)):
        """确认候选与敏感授权分别校验。"""
        return await call(authorization, "confirm", memory_id, body.sensitive, body.version)

    @router.delete("/{memory_id}")
    async def remove(memory_id: str, authorization: str | None = Header(default=None)):
        """主记录删除立即生效；索引补偿未完成在响应单独标识。"""
        return await call(authorization, "delete", memory_id)

    @router.delete("")
    async def clear(authorization: str | None = Header(default=None)):
        """只清空 JWT 所属用户，不接受 owner 查询参数。"""
        return await call(authorization, "clear")

    return router
