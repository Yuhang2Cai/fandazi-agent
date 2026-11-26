"""实际购买回执同时带门店、套餐和订单身份；目标摘要必须使用资源本身的公开ID。"""
import pytest
from service.goal_runtime import _resource


@pytest.mark.parametrize('kind,field',[('order','orderId'),('store','storeId'),('deal','dealId'),('voucher','voucherId'),('coupon','couponId')])
def test_resource_identity_is_selected_by_resource_kind(kind,field):
    """防止按字段遍历顺序把门店ID冒作订单ID；完整关联字段同时出现时仍须保持类型。"""
    row=dict(storeId='store-own',dealId='deal-own',orderId='order-own',voucherId='voucher-own',couponId='coupon-own')
    assert _resource(kind,row)['resource_id']==row[field]


def test_order_without_order_id_does_not_borrow_store_identity():
    """缺失订单身份时拒绝摘要，不能从关联对象或内部主键猜测成功订单。"""
    assert _resource('order',dict(storeId='store-only',id=123)) is None
