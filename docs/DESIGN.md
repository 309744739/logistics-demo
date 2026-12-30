# 跨境物流管理系统设计与权限

## 业务模型

业务链路为：领星备货需求 → SKU商品明细 → 按数量分配 → 运单/运输批次 → 轨迹事件 → 节点与预警。承运商下单前只记录备货数量；下单后再关联实际运单和每票数量。保留无实体箱、无装箱流程的边界。

```mermaid
erDiagram
    RAW_RECORD ||--o{ SKU_ORDER : splits
    SKU_ORDER ||--o{ ALLOCATION : allocates_quantity
    SHIPMENT ||--|{ ALLOCATION : carries
    CARRIER ||--o{ SHIPMENT : transports
    SHIPMENT ||--o{ TRACK : records
    SHIPMENT ||--o{ ALERT : monitors
    RULE ||--o{ TRACK : recognizes
    USER ||--o{ SESSION : authenticates
    USER ||--o{ AUDIT : performs
```

备货单原始记录按提供方＋外部ID去重；商品明细按来源＋备货单＋SKU去重，数量必须为正整数。流水号通过数据库UPSERT原子增长。沿用现有orders、shipments、allocations，不改历史ID或备货数量，无需结构迁移；备货主单采用来源系统＋备货单号逻辑分组。关联表保存每次运输数量，同一商品可以分配到多个运单，累计有效数量不超过备货数量。同一运单同一商品不可重复关联。取消只标记批次，释放占用并保留历史。箱数和重量属于商品资料，统计按商品去重，不沿分配重复累加。

分配状态分别为待关联运单、部分关联、全部关联；有效数量超备货量或非正历史数量提示待核对。到仓数量按有效运单承运数量累计；部分到仓显示部分到仓，全部到仓才完成。订单列表单独展示物流轨迹状态：以有效运单较后的实际节点汇总，节点不一致时显示部分发出、部分到港、部分清关或部分到仓；节点一致时显示对应完整状态，如已到港、已清关。全部到仓仍要求覆盖全部备货数量。商品行使用logistics_state，备货单汇总行使用stock_logistics_state（以当前筛选结果汇总）。已取消运单不参与计算；原有state及预警口径保留。取消订单须先解除有效运输关联。

订单页默认按备货单汇总当前筛选结果，展开查看商品，再展开查看运单；明确显示备货、已关联、待关联、已到仓数量及运单数。来源系统不同的同号备货单分开展示。商品详情提供关联运单入口，可新建运输或选择已有运单。匹配候选数量未知时留空待填写，不按备货数量或包裹数推断。

后续结算以运单内部ID关联，沿allocations回溯商品和备货单，运单号仅作查询展示。本次不实现费用录入、付款及费用分摊。

预警只判断批次当前未完成的发出、到港、到仓节点。后续节点完成或批次取消时解除提醒。仅T>E+G（G为配置的宽限天数）超时，T=E+G不超时；删除临期逻辑。缺少预计时间单独提示。G范围0–720自然天，支持小数，首次默认0；已有小时配置除24迁移。不发送外部消息。

轨迹保留来源、原文、位置和标准节点，指纹去重；规则按优先级、专属范围、ID排序。重算先预览，并以摘要校验预览是否失效；人工确认节点和实际时间受保护。主单到仓或全部登记子单的首次到仓时间中最晚者完成批次，空子单集合不完成批次。

## 页面与交互

奶油白、湖蓝及柔和彩色卡片工作台包括主页、订单、物流追踪、承运商、资费规划、节点规则、数据同步、财务只读和系统设置。订单及批次采用独立哈希路由，刷新保留详情；筛选条件可保存在URL，预警传递订单集合和预警类别。

列表具有空状态、加载与失败重试；保存失败保留表单。手机下侧栏收起并保留可访问名称，宽表格在容器内滚动。业务时间显示北京时间，所有数值注明单位。

## API与权限矩阵

全部API前缀 `/api`，除登录、OAuth及health外需Bearer会话。会话12小时，退出立即撤销，停用立即拒绝。

| 能力 | 管理员 | 物流操作 | 财务 | 只读 |
|---|---|---|---|---|
| 主页、订单、批次、承运商、规则读取 | 是 | 是 | 是 | 是 |
| 订单、数量分配关联、轨迹与规则维护 | 是 | 是 | 否 | 否 |
| 同步任务、ERP补全、运单关联 | 是 | 是 | 否 | 否 |
| Excel订单导出 | 是 | 是 | 是 | 是 |
| Excel订单导入 | 是 | 是 | 否 | 否 |
| 财务只读字段 | 是 | 否 | 是 | 否 |
| 阈值修改、账号与飞书绑定、日志 | 是 | 否 | 否 | 否 |
| 已发出批次取消 | 是 | 否 | 否 | 否 |

主要接口：

- `GET/POST /orders`、`GET/PUT /orders/{id}`、`POST /orders/{id}/cancel`；`GET /orders/export`和`POST /orders/import`。
- `GET/POST /shipments`、`GET /shipments/{id}`、`POST /shipments/{id}/cancel`；创建请求使用 `allocations:[{order_id,quantity}]`。兼容旧 `order_ids:[id]` 的整单数量语义，两种字段不可同时使用。不接受box_ids。
- `POST /shipments/{id}/allocations` 按数量补充商品；重复关联409，数量超限409，零/负数/小数或缺数量422。整批原子提交，锁定商品后核算累计数量。
- `GET/POST /shipments/{id}/tracks`、`PATCH /tracks/{id}`、`PATCH /shipments/{id}/milestones`、`POST /shipments/{id}/reprocess`。
- `GET/POST /node-rules`、`PUT /node-rules/{id}`、`POST /node-rules/test`。
- `GET /dashboard`、`GET /alerts`，共用日期、承运商、平台、运输方式、发货仓及目的仓口径。
- `GET /integrations`、`GET/POST /sync-jobs`、`GET /sync-jobs/{id}`，创建任务返回ID，不阻塞浏览器。
- `GET /raw-records`、`GET /raw-records/{id}`、`POST /raw-records/import`、`POST /raw-records/{id}/resolve`。
- `GET /waybill-matches`、`POST /waybill-matches/{id}/confirm`。
- `GET /expenses`仅管理员和财务可访问，首期返回字段定义和空列表；无费用写入API。
- `POST /login`、`POST /logout`、`GET /me`；飞书 `/auth/feishu/start`、`callback`、`exchange`。
- `GET/POST /users`、`PATCH /users/{id}`、`GET/PUT /settings`、`GET /audit-logs`。

完整请求类型及响应查看运行实例的 `/docs`。字段校验422、权限403、登录401、唯一键/数量冲突409，错误统一返回detail。Excel错误额外返回行号及原因，整批失败不入库。

## 验收重点

按SKU拆单和重复合并、100件按60/40分批关联、多商品及跨备货单合运、取消释放及历史回溯、并发防超量、重复同步不重复分配、线路兼容、部分到仓、唯一流水、预警去重、主子单到仓、轨迹去重、规则及人工保护、Excel原子校验、权限、OAuth和同步失败保留数据。


### 时效维护 V1.1

运输方即承运商；当前每个承运商下以国家地区＋物流方式＋清关方式作为唯一配置组合，允许同一清关方式配置不同地区及物流方式。国家地区使用美国西部、美国中部、美国东部、墨西哥；物流方式使用美森快船、美森加班、普船、以星快船、空运经济、空运快线、经济普船、限时达、空运。历史海运、铁路、陆运、快递记录保留用于兼容，缺少地区显示待补充，表单编辑时要求填写地区。服务名称由地区、物流方式及清关方式组合生成，避免运单选错同名配置。四段时效不依赖发货仓或目的仓；合运线路兼容仍根据商品资料判断。运输创建时保存地区及服务时效快照，修改档案不改写已有运单预计时间。

订单及物流列表把系统单号、备货单号、运单号、运输批次、SKU、品名、仓库、数量、订单数、同步状态和最后同步时间分别展示为独立列。运单参考号也分别展示。订单导出增加运单号。


### V1.3 时效与配置接口

四段时效字段改为 departure_days、transit_days、clearance_days、delivery_days；计算使用timedelta(days=value)。GET/PUT /settings使用overdue_days，超时列表返回deadline、grace_days、overdue_days，不再返回hours或upcoming状态。1天按24小时连续计时。历史数据仅换算单位，预计/实际节点保持UTC时间存储及北京时间展示。
