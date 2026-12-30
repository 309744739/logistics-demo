# 外部接口接入说明

## 备货需求与运单数量关联

领星同步只更新备货需求，不创建运输分配，也不把100件改写为每票数量。承运商下单后同步运单进入待关联列表，由操作员核对商品与每票实际运输数量。已确认记录重复同步只更新原始资料，不重复创建分配。多个SKU候选属于同一承运商同一运单时，后续确认补充到同一运输批次。

`store_waybill`的可选`quantity`仅接受经适配器验证的SKU级正整数数量；当前创展/火星接入尚无经真实授权验证的数量映射，因此保持空值，由人工填写。不用包裹数、总申报数或备货数量代替商品件数。匹配确认接口必须提交`allocations`及明确数量；已有可信数量时校验一致，不自动关联。

本次不新增第三方下单操作。外部系统仍负责下单，本系统读取运单并维护可回溯的关联。

## 创展国际 CZGJ / T6

- 环境变量：`T6_CODE`、`T6_TOKEN`。
- 运单列表：`POST https://czgj.t6soft.com/api/order/pageOrders`，`authorization`加`page.page/limit`及`datas.datatype/begcreatedate/endcreatedate`。当前同步最近30天修改的运单，每页100条，最多100页，超过上限报错。
- 轨迹：`POST https://czgj.t6soft.com/api/track`，使用 `datas.waybillnumber: ["运单号"]`，不按单号外观切换系统单号或客户参考号。
- 校验HTTP结果、业务code、匹配运单以及逐单errormsg。优先使用明确的 `trackdate_utc8`；缺少时进入人工处理，不猜测时区。
- 列表官方字段没有明确备货单＋SKU映射。保存参考号用于人工核对，不将customernumber1/2硬编码为备货单和SKU。待关联列表由操作员选择SKU订单和数量后确认。
- `subOrderTrackItems`只处理事先登记子单；不从有轨迹子单推断全部子单集合。

## 火星物流

- 环境变量：`HUOXING_TOKEN`；请求带Bearer授权。
- 列表：`POST https://szclkj.nextsls.com/api/v5/shipment/list`，`shipment.page/page_size/start_updated/end_updated`分页查询最近30天修改记录。
- 轨迹：`POST https://szclkj.nextsls.com/api/v5/shipment/get_tracking`，请求为 `{"shipment":{"shipment_id":"系统运单号","language":"zh"}}`。
- 业务状态必须为1，响应 `data.shipment.shipment_id`必须与查询号码一致。时间戳转UTC；文本时间仅接受明确时区。
- 从 `client_reference`取得客户参考备货单，从parcels.declarations提取SKU形成候选；候选需人工确认数量和线路，不自动创建批次。原始第三方包裹数据仅用于适配，不构成系统装箱流程。
- 原始status与标准轨迹节点分别展示，不根据“已签收”原始状态伪造签收事件。

## 领星授权网关

PRD给出的官方文档在本次读取时返回401。当前交付实现网关客户端和SKU拆单处理器，**没有臆造领星签名算法或直接API字段映射**。需由持有领星授权的一方将现有MCP或官方API包装为以下两个HTTPS端点。

环境变量为 `LINGXING_GATEWAY_URL`、`LINGXING_GATEWAY_TOKEN`，网关接收Bearer令牌：

`POST /inbound/list`

```json
{"page":1,"page_size":100,"include_cancelled":true}
```

返回：

```json
{"items":[{"stock_number":"BH001"}],"has_more":false}
```

`POST /inbound/detail`

```json
{"stock_number":"BH001"}
```

返回标准业务结构：

```json
{
  "stock_number":"BH001",
  "status":50,
  "cancelled":false,
  "origin":"深圳备货仓",
  "destination":"美国西部仓",
  "inbound_number":"FBA001",
  "platform":"Amazon",
  "items":[
    {"sku":"SKU-A","name":"产品A","quantity":100,"box_count":5,"weight":50,"length":40,"width":30,"height":20},
    {"sku":"SKU-B","name":"产品B","quantity":60,"box_count":3,"weight":30}
  ]
}
```

`weight`是当前SKU行的总毛重，不是单箱毛重。重复SKU行的数量、箱数、总重相加，基础资料和尺寸不一致时整张备货单进入待补全，不能生成部分SKU总数。缺少尺寸时体积为空。每轮最多100页，网关负责增量窗口和原始撤销状态的完整性。

可以在数据同步中心导入同样的标准JSON进行本地业务验证。此操作被审计；不表示已从领星实时获取。

上游撤销、已分配订单数量/线路变更、SKU删除或人工字段冲突保留异常，需先在订单和运输中确认处理，再补全资料。原始数据、人工修正、同步任务分别保存。

## 飞书登录

配置 `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_REDIRECT_URI`，在飞书开放平台登记精确回调地址，例如 `https://your-domain/api/auth/feishu/callback`。

系统使用授权页、v2 OAuth令牌交换和 `authen/v1/user_info`查询身份。管理员在账号页绑定同一应用下的 `open_id`，未绑定和停用用户不能进入。授权state保存哈希、10分钟过期、绑定HttpOnly Cookie并单次消费；回调通过60秒一次性交换码交给前端，不将访问令牌放入URL。

本地管理员登录作为备用。正式使用需飞书应用权限、回调域名和HTTPS配置齐全，并执行真实成功登录、未绑定、停用、state重放及授权失败验收。

## 凭据与验收边界

不读取、复制或输出用户本地技能目录里的凭据。所有连接均由部署环境显式配置。原始第三方响应保存在后端，不直接作为错误消息返回业务页面。页面“已配置”仅表示环境变量齐全，不能代替连接成功验证；实际结果以同步任务和成功时间为准。
