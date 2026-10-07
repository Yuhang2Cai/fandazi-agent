"""长期记忆状态与事务：主记录先提交、向量最终一致，所有召回复核归属和有效状态。"""

import json
import logging
import re
from contextlib import contextmanager
from functools import wraps
from threading import RLock
from weakref import WeakValueDictionary
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, delete, insert, select, update


# TTL 是业务有效期，不是数据库清理时间；过期记录即使留在索引也不得注入。
TTL = {"cuisine": 365, "taste": 365, "budget": 365, "party_size": 365, "distance": 365,
       "occasion": 90, "feedback": 180, "response_style": 180, "sort_order": 180,
       "health": 90, "allergy": 90, "religion": 90}
SENSITIVE = {"health", "allergy", "religion"}
log = logging.getLogger(__name__)


def forbidden_content(text):
    """确定性拒绝身份秘密、精确标识及实时交易事实，合法偏好标签不能绕过此边界。"""
    # 预算可以长期保存，但实际订单金额、库存和凭证不是偏好；URL也不是记忆字段。
    # 英文秘密常紧邻中文“是/记住”，用ASCII词界而非Unicode的\b，避免中英混排漏检。
    return bool(re.search(r"密码|口令|令牌|手机号|电话号码|身份证|订单(?:号|金额)|支付(?:金额|凭证)|库存|精确地址|价格|现价|售价|https?://|\b1[3-9]\d{9}\b|(?<![a-z])(?:password|secret|api[_ -]?key|jwt|token)(?![a-z])|(?:订单|支付|退款|团购券|优惠券).{0,8}(?:已|未|成功|失败|状态|到期|编号|完成)", text, re.IGNORECASE))


def sensitive_key(key, text):
    """内容敏感性不由候选标签单独决定，防止模型把过敏误标口味而绕过同意。"""
    if any(word in text for word in ("过敏", "过敏原")):
        return "allergy"
    if any(word in text for word in ("糖尿病", "疾病", "肾病", "高血压", "健康状况", "哮喘", "患有", "病史", "服药", "怀孕", "哺乳", "诊断")):
        return "health"
    if any(word in text for word in ("宗教", "清真", "穆斯林", "佛教", "基督教")):
        return "religion"
    return key


def stamp(value):
    """统一存储 UTC ISO 时间，避免 Java/Python 驱动的时区默认差异。"""
    return value.astimezone(timezone.utc).isoformat()


def owned_write(method):
    """同用户的状态变更串行化，跨进程使用MySQL命名锁，避免相反偏好同时生效。"""
    @wraps(method)
    def guarded(self, owner, *args, **kwargs):
        # 同进程先等待本地锁，避免相同用户占满连接池等待数据库锁。
        lock = self._locks.setdefault(owner, RLock())
        with lock, self.store.owner_lock(owner):
            return method(self, owner, *args, **kwargs)
    return guarded


class MemoryStore:
    """线程安全连接池上的权威仓储；每次操作独立事务，不复用请求级 Session。"""

    def __init__(self, engine):
        """使用生产装配的 MySQL 连接池；单元测试可注入临时 SQL 引擎。"""
        self.engine = engine
        metadata = MetaData()
        self.items = Table("memory_items", metadata,
            Column("id", String(36), primary_key=True), Column("user_id", String(128), nullable=False, index=True),
            Column("key", String(32), nullable=False), Column("value", String(256), nullable=False),
            Column("status", String(32), nullable=False), Column("source", String(32), nullable=False),
            Column("evidence", Text, nullable=False), Column("confidence", String(16), nullable=False),
            Column("updated_at", String(40), nullable=False), Column("expires_at", String(40), nullable=False),
            Column("version", Integer, nullable=False))
        self.observations = Table("memory_observations", metadata,
            Column("id", String(64), primary_key=True), Column("user_id", String(128), index=True),
            Column("key", String(32)), Column("value", String(256)), Column("run_id", String(128)),
            Column("created_at", String(40)))
        self.outbox = Table("memory_index_outbox", metadata, Column("id", String(36), primary_key=True),
                            Column("memory_id", String(36), nullable=False), Column("version", Integer, nullable=False))
        metadata.create_all(engine)

    @contextmanager
    def owner_lock(self, owner):
        """生产MySQL锁随连接释放；临时SQL单测只使用上层线程锁，不模拟生产锁结论。"""
        if self.engine.dialect.name != "mysql":
            yield
            return
        import hashlib
        from sqlalchemy import text
        key = "memory:" + hashlib.sha256(owner.encode()).hexdigest()[:48]
        with self.engine.connect() as conn:
            if conn.execute(text("SELECT GET_LOCK(:key, 3)"), {"key": key}).scalar_one() != 1:
                raise ValueError("记忆正在变化，请重试")
            try:
                yield
            finally:
                conn.execute(text("SELECT RELEASE_LOCK(:key)"), {"key": key})

    def list(self, owner, include_deleted=False):
        """管理页仅返回本人记录；默认隐藏删除墓碑但保留其索引补偿依据。"""
        with self.engine.connect() as conn:
            query = select(self.items).where(self.items.c.user_id == owner)
            if not include_deleted:
                query = query.where(self.items.c.status != "deleted")
            return [dict(row) for row in conn.execute(query.order_by(self.items.c.updated_at.desc())).mappings()]

    def get(self, memory_id):
        """索引补偿读取最新主记录，不使用旧 outbox 文本快照。"""
        with self.engine.connect() as conn:
            row = conn.execute(select(self.items).where(self.items.c.id == memory_id)).mappings().first()
            return dict(row) if row else None

    def put(self, row, previous_version=None):
        """乐观版本校验与 outbox 同事务提交；并发纠正不能丢失更新。"""
        with self.engine.begin() as conn:
            if previous_version is None:
                conn.execute(insert(self.items).values(**row))
            else:
                result = conn.execute(update(self.items).where(self.items.c.id == row["id"],
                    self.items.c.user_id == row["user_id"], self.items.c.version == previous_version).values(**row))
                if result.rowcount != 1:
                    raise ValueError("记忆已变化，请重新加载")
            conn.execute(insert(self.outbox).values(id=str(uuid4()), memory_id=row["id"], version=row["version"]))

    def observe(self, owner, key, value, run_id, now):
        """同一 run 重试不增加证据次数，超出30天的重复表达不形成建议。"""
        import hashlib
        identity = hashlib.sha256(json.dumps([owner, key, value, run_id], ensure_ascii=False).encode()).hexdigest()
        with self.engine.begin() as conn:
            # 观察证据只保留30天，避免把一次表达无限期保存为影子长期记忆。
            conn.execute(delete(self.observations).where(self.observations.c.created_at <= stamp(now - timedelta(days=30))))
            if not conn.execute(select(self.observations.c.id).where(self.observations.c.id == identity)).first():
                conn.execute(insert(self.observations).values(id=identity, user_id=owner, key=key, value=value,
                    run_id=run_id, created_at=stamp(now)))
            rows = conn.execute(select(self.observations.c.run_id).where(self.observations.c.user_id == owner,
                self.observations.c.key == key, self.observations.c.value == value,
                self.observations.c.created_at > stamp(now - timedelta(days=30)))).all()
            return len({r[0] for r in rows})

    def forget_observations(self, owner, key=None):
        """删除后同时清理重复表达证据，历史计数不能立即再次生成同一建议。"""
        with self.engine.begin() as conn:
            query = delete(self.observations).where(self.observations.c.user_id == owner)
            if key is not None:
                query = query.where(self.observations.c.key == key)
            conn.execute(query)

    def clear_owned(self, owner, now):
        """清空主记录和观察证据同事务提交，失败时不留下半清空的管理状态。"""
        with self.engine.begin() as conn:
            rows = conn.execute(select(self.items).where(self.items.c.user_id == owner,
                self.items.c.status != "deleted")).mappings().all()
            conn.execute(delete(self.observations).where(self.observations.c.user_id == owner))
            for row in rows:
                version = row["version"] + 1
                conn.execute(update(self.items).where(self.items.c.id == row["id"]).values(
                    status="deleted", value="", evidence="", confidence="0", version=version, updated_at=stamp(now)))
                conn.execute(insert(self.outbox).values(id=str(uuid4()), memory_id=row["id"], version=version))

    def jobs(self):
        """限量重试，避免单次索引故障导致请求线程长期占用。"""
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(select(self.outbox).limit(100)).mappings()]

    def done(self, job_id):
        """只确认成功的那条补偿；新增版本的补偿不会一起被误删。"""
        with self.engine.begin() as conn:
            conn.execute(delete(self.outbox).where(self.outbox.c.id == job_id))

    def pending_count(self):
        """测试和健康审计使用计数，不公开私人记忆内容。"""
        from sqlalchemy import func
        with self.engine.connect() as conn:
            return conn.execute(select(func.count()).select_from(self.outbox)).scalar_one()


class MemoryService:
    """执行授权和召回政策；索引异常不会将已删除偏好重新交给模型。"""

    def __init__(self, store, index, extractor=None):
        """注入仓储、向量索引和候选抽取器；抽取器不能自行授权保存。"""
        self.store, self.index, self.extractor = store, index, extractor
        self._locks = WeakValueDictionary()
        self.clock = lambda: datetime.now(timezone.utc)

    def list(self, owner):
        """返回管理页真实状态，包含过期标识和服务器字段，不暴露其他用户。"""
        now = stamp(self.clock())
        return [self.public({**r, "status": "expired" if r["expires_at"] <= now else r["status"]})
                for r in self.store.list(owner)]

    @staticmethod
    def public(row):
        """协议统一使用驼峰时间字段，证据仅为用户片段/来源，不含完整会话。"""
        return dict(id=row["id"], key=row["key"], value=row["value"], status=row["status"], source=row["source"],
                    confidence=float(row["confidence"]), evidence=row["evidence"], updatedAt=row["updated_at"],
                    expiresAt=row["expires_at"], version=row["version"], sensitive=row["key"] in SENSITIVE)

    def _owned(self, owner, memory_id):
        """不存在、其他用户或墓碑统一404，避免枚举用户记忆身份。"""
        row = self.store.get(memory_id)
        if not row or row["user_id"] != owner or row["status"] == "deleted":
            raise KeyError("记忆不存在")
        return row

    @owned_write
    def observe(self, owner, run_id, query, candidates):
        """明确授权保存普通偏好；重复稳定表达只能待确认，敏感信息另行确认。"""
        # 保守否定与一次性用餐需求排除；候选模型不能覆盖这些授权边界。
        if re.search(r"不要记|别记|不必记|不用记|忘掉|忘记|今晚|今天|这次|本次|明天|(?:不|没|无).{0,12}(?:记住|记下|保存|记录)", query, re.DOTALL):
            return []
        # 原文同样参与排除，防止模型把“我的密码…”缩短成没有秘密标签的证据。
        if forbidden_content(query):
            return []
        explicit = bool(re.search(r"记住|记下|保存.{0,6}偏好", query))
        results = []
        for candidate in candidates[:5]:
            key, value = candidate.get("key"), candidate.get("value", "")
            evidence = candidate.get("evidence", "")
            confidence = candidate.get("confidence", 0)
            # 模型只提供白名单偏好，必须有原文证据；价格、库存、ID和支付永不入库。
            if key not in TTL or not isinstance(value, str) or not value.strip() or len(value) > 256:
                continue
            if not isinstance(evidence, str) or not evidence or evidence not in query or len(evidence) > 120:
                continue
            # 候选文案和原文证据均须通过隐私/实时事实检查，不能信任模型提供的标签。
            if forbidden_content(value + evidence):
                continue
            if not candidate.get("stable") or not isinstance(confidence, (int, float)) or not .8 <= confidence <= 1:
                continue
            # 原文含敏感背景时宁可将候选转入待敏感确认，也不因模型截短证据直接生效。
            key = sensitive_key(key, value + evidence + query)
            now = self.clock()
            if not explicit and self.store.observe(owner, key, value, run_id, now) < 2:
                continue
            existing = [r for r in self.store.list(owner) if r["key"] == key and r["expires_at"] > stamp(now)]
            if any(r["value"] == value and r["status"] in {"confirmed", "pending", "pending_sensitive"} for r in existing):
                continue
            # 相反偏好成为冲突状态，停止旧值召回；新建议仍必须遵守确认门槛。
            for row in existing:
                self._update(row, status="conflict")
            status = "pending_sensitive" if key in SENSITIVE else "confirmed" if explicit else "pending"
            row = dict(id=str(uuid4()), user_id=owner, key=key, value=value.strip(), status=status,
                source="explicit" if explicit else "repeated", evidence=evidence, confidence=str(confidence),
                updated_at=stamp(now), expires_at=stamp(now + timedelta(days=TTL[key])), version=1)
            self.store.put(row)
            results.append(self.public(row))
        self.sync()
        return results

    def _update(self, row, **changes):
        """所有变更递增版本并入补偿队列，旧索引版本不能越过权威校验。"""
        version = row["version"]
        row = {**row, **changes, "version": version + 1, "updated_at": stamp(self.clock())}
        self.store.put(row, version)
        return row

    def _conflict_other_values(self, owner, key, keep_id):
        """同用户锁内停用同类其他有效值；确认和编辑不能复活两个相反的偏好。"""
        for other in self.store.list(owner):
            if other["id"] != keep_id and other["key"] == key and other["status"] == "confirmed":
                self._update(other, status="conflict")

    @owned_write
    def confirm(self, owner, memory_id, sensitive, version):
        """确认本人未过期建议；敏感确认必须显式布尔授权，不能默认为同意。"""
        row = self._owned(owner, memory_id)
        if row["version"] != version or row["expires_at"] <= stamp(self.clock()) or row["status"] not in {"pending", "pending_sensitive"}:
            raise ValueError("状态已变化，请重新加载")
        if row["key"] in SENSITIVE and sensitive is not True:
            raise ValueError("需要单独确认敏感信息")
        self._conflict_other_values(owner, row["key"], row["id"])
        result = self._update(row, status="confirmed", source="user_confirmed")
        self.sync()
        return self.public(result)

    @owned_write
    def edit(self, owner, memory_id, value, version):
        """管理入口的纠正也是明确授权；敏感新值重新进入待敏感确认状态。"""
        row = self._owned(owner, memory_id)
        if row["version"] != version or not isinstance(value, str) or not value.strip() or len(value) > 256 or forbidden_content(value):
            raise ValueError("内容或版本不合法")
        key = sensitive_key(row["key"], value)
        # 编辑是明确纠正，应取代同类已有值；新敏感值仍等待独立同意，不偷偷继承原授权。
        self._conflict_other_values(owner, key, row["id"])
        result = self._update(row, value=value.strip(), evidence="用户在记忆管理页纠正", source="user_edit",
            key=key, confidence="1", status="pending_sensitive" if key in SENSITIVE else "confirmed",
            expires_at=stamp(self.clock() + timedelta(days=TTL[key])))
        self.sync()
        return self.public(result)

    @owned_write
    def delete(self, owner, memory_id):
        """主记录立即墓碑化并擦除文本；索引失败只留补偿，不影响删除的权威事实。"""
        row = self._owned(owner, memory_id)
        self.store.forget_observations(owner, row["key"])
        self._update(row, status="deleted", value="", evidence="", confidence="0")
        self.sync()
        return {"deleted": True, "indexPending": self.store.pending_count() > 0}

    @owned_write
    def clear(self, owner):
        """只清空本人全部非删除记录，不碰业务订单、会话及其他用户。"""
        self.store.clear_owned(owner, self.clock())
        self.sync()
        return {"deleted": True, "indexPending": self.store.pending_count() > 0}

    def sync(self):
        """持久补偿按最新主状态处理；过时 upsert 任务不会复活已删除或过期记录。"""
        for job in self.store.jobs():
            try:
                row = self.store.get(job["memory_id"])
                if row and row["status"] == "confirmed" and row["expires_at"] > stamp(self.clock()):
                    self.index.upsert(row)
                else:
                    self.index.delete(job["memory_id"])
                self.store.done(job["id"])
            except Exception as error:
                log.warning("记忆索引补偿待重试 memoryId=%s type=%s", job["memory_id"], type(error).__name__)
                break

    def recall(self, owner, query, budget=512):
        """小型稳定画像加上下文TopK，UTF-8字节上界保守限制注入，不全量塞入模型。"""
        active = {r["id"]: r for r in self.store.list(owner) if r["status"] == "confirmed" and r["expires_at"] > stamp(self.clock())}
        # 已确认饮食安全限制先于普通喜好，不能因TopK距离或普通画像占满预算被静默漏掉。
        stable = [r["id"] for r in active.values() if r["key"] in SENSITIVE]
        stable += [r["id"] for r in active.values() if r["key"] in {"cuisine", "taste", "budget", "party_size", "distance"}][:5]
        try:
            ranked = self.index.search(owner, query, 3)
        except Exception as error:
            log.warning("记忆检索不可用 type=%s", type(error).__name__)
            ranked = []
        # 预算包含完整JSON列表括号和条目分隔符，而不是只累加对象正文。
        result, used = [], 2
        for memory_id in dict.fromkeys(stable + ranked):
            row = active.get(memory_id)
            if not row:
                continue
            item = {"key": row["key"], "value": row["value"]}
            size = len(json.dumps(item, ensure_ascii=False).encode("utf-8")) + (2 if result else 0)
            if used + size <= budget:
                result.append(item)
                used += size
        return result

    async def prepare(self, request):
        """聊天层只抽取稳定偏好候选，IO移出事件循环；失败不伪称保存成功。"""
        import asyncio
        candidates = await self.extractor(request.query) if self.extractor else []
        saved = await asyncio.to_thread(self.observe, request.user_id, request.run_id, request.query, candidates)
        recalled = await asyncio.to_thread(self.recall, request.user_id, request.query)
        return saved, recalled
