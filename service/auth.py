"""内部 JWT 鉴权：使用标准库实现验证，绑定请求身份并限制有效窗口。"""

import time

import jwt
from fastapi import HTTPException


def verify(authorization: str | None, secret: str) -> dict:
    """验证 HS256 签名和 exp/sub；缺配置拒绝请求，不退回静态令牌或无鉴权模式。"""
    if not secret or len(secret.encode()) < 32 or not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "缺少有效内部凭据")
    try:
        claims = jwt.decode(authorization[7:], secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
        # 内部令牌只用于当前调用，不接受长期登录令牌或异常布尔时间值。
        expiry = claims["exp"]
        if isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or expiry > time.time() + 120:
            raise ValueError("内部令牌有效窗口不合法")
        return claims
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise HTTPException(401, "内部凭据无效或已过期") from exc
