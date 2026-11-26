"""展示证据模块：导入 Spring 已核验的有序公开引用，独立管理版本与客户端关联。

本模块不读取客户端候选数组、不证明视觉注意，也不授予业务工具操作权限。
范围隔离由 ConversationScope 账本及 Spring 的登记服务共同提供。
"""
import copy
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,field_validator


class PresentationEvidence(BaseModel):
    """仅接受 2.1 信封中的服务端证据；重复 ID 或多余字段不能改变列表语义。"""
    model_config=ConfigDict(extra="forbid",strict=True)
    presentationId:str=Field(min_length=1,max_length=100)
    version:int=Field(ge=1)
    resourceType:Literal["store","deal","order","voucher","coupon"]
    orderedIds:list[str]=Field(min_length=1,max_length=100)
    sourceMessageId:str=Field(min_length=1,max_length=100)

    @field_validator("orderedIds")
    @classmethod
    def unique_ids(cls,values):
        """顺序必须与最终卡片一致；空 ID、重复 ID 和非字符串均拒绝而非自动去重重排。"""
        if len(set(values))!=len(values) or any(not value or len(value)>100 for value in values):raise ValueError("展示 ID 无效")
        return values


class SelectionRef(BaseModel):
    """客户端仅提供身份、版本与可选序号；序号从一开始，不允许上传任意候选集合。"""
    model_config=ConfigDict(extra="forbid",strict=True)
    presentationId:str=Field(min_length=1,max_length=100)
    version:int=Field(ge=1)
    ordinal:int|None=Field(default=None,ge=1)


def import_evidence(evidence,association_source_id=None):
    """严格校验并复制服务端证据；关联只表示该轮客户端带回列表引用，不声称用户看见。"""
    row=PresentationEvidence.model_validate(evidence).model_dump()
    return dict(**row,associated_source_ids=[association_source_id] if association_source_id else [],
                visibility="client_associated" if association_source_id else "backend_sent")


def merge(existing,incoming):
    """同版同内容幂等合并关联，新版替代旧顺序；迟到旧版不覆盖当前记录，冲突拒绝。"""
    rows=copy.deepcopy(list(existing));item=copy.deepcopy(incoming)
    index=next((index for index,row in enumerate(rows) if row["presentationId"]==item["presentationId"]),None)
    if index is None:rows.append(item);return tuple(rows)
    previous=rows[index]
    if item["version"]<previous["version"]:return tuple(rows)
    if item["version"]==previous["version"]:
        if any(item[key]!=previous[key] for key in ("resourceType","orderedIds","sourceMessageId")):raise ValueError("同版本展示内容冲突")
        item["associated_source_ids"]=list(dict.fromkeys(previous["associated_source_ids"]+item["associated_source_ids"]))
        if item["associated_source_ids"]:item["visibility"]="client_associated"
    rows[index]=item
    return tuple(rows)


def select(presentation,reference):
    """从严格匹配的已登记版本取得公开资源；缺序号或错误引用抛 ValueError，不猜默认首项。"""
    ref=SelectionRef.model_validate(reference)
    if ref.presentationId!=presentation["presentationId"] or ref.version!=presentation["version"] or ref.ordinal is None or ref.ordinal>len(presentation["orderedIds"]):
        raise ValueError("展示引用过期或序号无效")
    return dict(resource_type=presentation["resourceType"],resource_id=presentation["orderedIds"][ref.ordinal-1],
                source_refs=[presentation["sourceMessageId"]],presentation_id=ref.presentationId,version=ref.version,ordinal=ref.ordinal)


def associated(presentations,source_id):
    """仅返回该轮明确关联的列表；多个关联留给解析器澄清，不按完成顺序静默选一份。"""
    return [copy.deepcopy(row) for row in presentations if source_id in row.get("associated_source_ids",[])]
