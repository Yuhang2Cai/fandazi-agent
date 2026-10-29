"""AG08合成账号重新登录：不重新注册，不输出凭据，不覆盖旧认证失败证据。"""

import json
import time
import httpx
from tests.knowledge.private_mysql import ROOT


def main():
    """旧访问凭据过期后用同一合成账号正常登录，新凭据仅保存本任务私有目录。"""
    target=ROOT/"test-user-r2-private.json"
    if target.exists():raise RuntimeError("新登录凭据已存在，不重复创建会话")
    private=json.loads((ROOT/"test-user-private.json").read_text("utf-8"))
    expired=time.time()*1000>private["auth"]["accessExpiresAtEpochMs"]
    with httpx.Client(trust_env=False,timeout=15) as client:
        response=client.post("http://127.0.0.1:19380/api/auth/login",json={key:private["credentials"][key] for key in ("username","password")})
    (ROOT/"login-renewal-r1.json").write_text(json.dumps(dict(previous_access_expired=expired,http=response.status_code)),"utf-8")
    response.raise_for_status()
    private["auth"]=response.json()
    target.write_text(json.dumps(private,ensure_ascii=False),"utf-8")
    print(json.dumps(dict(previous_access_expired=expired,http=response.status_code,private_saved=True)))


if __name__=="__main__":
    main()
