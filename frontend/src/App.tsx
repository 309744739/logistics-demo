import { useEffect, useState, useCallback, useRef } from "react";
import type { ReactNode } from "react";
import {
  App as AntApp,
  Alert,
  Avatar,
  Button,
  Card,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Progress,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tabs,
  Tag,
  Timeline,
  Tooltip,
  Upload,
} from "antd";
import {
  AppstoreOutlined,
  ArrowDownOutlined,
  ArrowRightOutlined,
  ArrowUpOutlined,
  BellOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  CloudSyncOutlined,
  ControlOutlined,
  DollarOutlined,
  ExportOutlined,
  FileTextOutlined,
  GlobalOutlined,
  InboxOutlined,
  LinkOutlined,
  LogoutOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
  SettingOutlined,
  TruckOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import { api, bj, download, go, parseRoute, token } from "./api";
import type { Row } from "./api";
const NODES: Row = {
  received: "已收货",
  departure: "已发出",
  arrival: "已到港/到站",
  clearance: "清关完成",
  warehouse: "已到仓",
};
const configOptions = (config: Row | null, key: string) =>
  (config?.[key] || [])
    .filter((v: Row) => v.active)
    .map((v: Row) => ({ value: v.name, label: v.name }));
const PROVIDERS: Row = {
  lingxing: "领星 ERP",
  czgj: "创展国际",
  huoxing: "火星物流",
  manual: "人工维护",
};
const ROLES: Row = {
  admin: "管理员",
  operator: "物流操作",
  finance: "财务",
  viewer: "只读",
};
const STATES = [
  "待关联运单",
  "部分关联",
  "待发出",
  "运输中",
  "已到港/到站",
  "清关完成",
  "历史关联待核对",
  "全部到仓",
  "部分到仓",
  "已取消",
];
const opts = (v: string[]) =>
  v.map((x) => ({ label: x === "待关联运单" ? "待下单" : x, value: x }));
const nodeOptions = Object.entries(NODES).map(([value, label]) => ({
  value,
  label,
}));
const stateColor = (s: string) =>
  s === "全部到仓"
    ? "success"
    : s === "历史关联待核对" || s.startsWith("部分")
      ? "warning"
      : s === "运输中"
        ? "processing"
        : s === "已取消"
          ? "default"
          : s === "待关联运单"
            ? "default"
            : "blue";
const status = (s: string) => (
  <Tag color={stateColor(s)}>{s === "待关联运单" ? "待下单" : s}</Tag>
);
const exceptionStatus = (s: string) => (
  <Tag
    color={s === "超时" ? "error" : s === "待补充时效" ? "warning" : "default"}
  >
    {s || "—"}
  </Tag>
);
const num = (v: unknown) =>
  typeof v === "number" ? v.toLocaleString("zh-CN") : "—";
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

function useData(path: string) {
  const generation = useRef(0);
  const [data, setData] = useState<any>(null),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  const reload = useCallback(() => {
    const requestId = ++generation.current;
    setLoading(true);
    setError("");
    api(path)
      .then((v) => {
        if (requestId === generation.current) setData(v);
      })
      .catch((e) => {
        if (requestId === generation.current) setError(errorText(e));
      })
      .finally(() => {
        if (requestId === generation.current) setLoading(false);
      });
  }, [path]);
  useEffect(reload, [reload]);
  return { data, error, loading, reload };
}
function Load({
  state,
  children,
}: {
  state: ReturnType<typeof useData>;
  children: ReactNode;
}) {
  return state.error ? (
    <Alert
      type="error"
      showIcon
      message="数据加载失败"
      description={state.error}
      action={<Button onClick={state.reload}>重试</Button>}
    />
  ) : state.loading && !state.data ? (
    <div className="loading">
      <Spin tip="正在加载业务数据…">
        <div style={{ height: 80 }} />
      </Spin>
    </div>
  ) : (
    <>{children}</>
  );
}
function PageHead({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow: string;
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      <Space wrap>{actions}</Space>
    </div>
  );
}
function Field({
  name,
  label,
  required = false,
  children,
}: {
  name: any;
  label: string;
  required?: boolean;
  children?: ReactNode;
}) {
  return (
    <Form.Item
      name={name}
      label={label}
      rules={required ? [{ required: true, message: "请填写" + label }] : []}
    >
      {children || <Input />}
    </Form.Item>
  );
}
function FilterBar({
  values,
  onChange,
  carriers = [],
  simple = false,
}: {
  values: Row;
  onChange: (v: Row) => void;
  carriers?: Row[];
  simple?: boolean;
}) {
  const businessConfig = useData("/business-config");
  const set = (key: string, value: unknown) =>
    onChange({ ...values, [key]: value || "" });
  return (
    <div className="filter-bar">
      {!simple && (
        <>
          <div>
            <label>创建日期（北京时间）</label>
            <div className="date-pair">
              <input
                aria-label="开始日期"
                type="date"
                value={values.start || ""}
                onChange={(e) => set("start", e.target.value)}
              />
              <span>—</span>
              <input
                aria-label="结束日期"
                type="date"
                value={values.end || ""}
                onChange={(e) => set("end", e.target.value)}
              />
            </div>
          </div>
          <div>
            <label>承运商</label>
            <Select
              allowClear
              placeholder="全部承运商"
              value={values.carrier_id || undefined}
              options={carriers.map((c) => ({
                value: String(c.id),
                label: c.name,
              }))}
              onChange={(v) => set("carrier_id", v)}
            />
          </div>
        </>
      )}
      <div>
        <label>平台</label>
        <Select
          allowClear
          placeholder="全部平台"
          value={values.platform || undefined}
          options={opts(["Amazon", "TikTok", "Shopify", "美多客"])}
          onChange={(v) => set("platform", v)}
        />
      </div>
      {!simple && (
        <div>
          <label>物流方式</label>
          <Select
            allowClear
            placeholder="全部方式"
            value={values.mode || undefined}
            options={(businessConfig.data?.modes || []).map((v: Row) => ({
              value: v.name,
              label: v.name,
            }))}
            onChange={(v) => set("mode", v)}
          />
        </div>
      )}
      <div>
        <label>发货仓</label>
        <Input
          allowClear
          placeholder="全部发货仓"
          value={values.origin || ""}
          onChange={(e) => set("origin", e.target.value)}
        />
      </div>
      <div>
        <label>目的仓</label>
        <Input
          allowClear
          placeholder="全部目的仓"
          value={values.destination || ""}
          onChange={(e) => set("destination", e.target.value)}
        />
      </div>
      <Button
        aria-label="重置筛选"
        icon={<ReloadOutlined aria-hidden="true" />}
        onClick={() => onChange({})}
      >
        重置
      </Button>
    </div>
  );
}
function query(v: Row) {
  return new URLSearchParams(
    Object.entries(v)
      .filter(([, v]) => v !== "" && v !== undefined)
      .map(([k, v]) => [k, String(v)]),
  ).toString();
}

export default function App() {
  const [user, setUser] = useState<Row | null>(null),
    [ready, setReady] = useState(false),
    [route, setRoute] = useState(parseRoute);
  const { message } = AntApp.useApp();
  useEffect(() => {
    const change = () => setRoute(parseRoute());
    window.addEventListener("hashchange", change);
    const expired = () => {
      setUser(null);
      message.warning("登录已过期，请重新登录");
    };
    window.addEventListener("session-expired", expired);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("session-expired", expired);
    };
  }, [message]);
  useEffect(() => {
    const exchange = parseRoute().params.get("exchange");
    const request = exchange
      ? api("/auth/feishu/exchange", "POST", { code: exchange }).then((r) => {
          sessionStorage.setItem("crossborder_token", r.token);
          window.location.hash = "/dashboard";
          return r.user;
        })
      : token()
        ? api("/me")
        : Promise.resolve(null);
    request
      .then(setUser)
      .catch((e) => {
        sessionStorage.removeItem("crossborder_token");
        message.error(errorText(e));
      })
      .finally(() => setReady(true));
  }, [message]);
  if (!ready)
    return (
      <div className="loading">
        <Spin />
      </div>
    );
  if (!user) return <Login onLogin={setUser} />;
  const op = ["admin", "operator"].includes(user.role),
    fin = ["admin", "finance"].includes(user.role);
  const menu = [
    { key: "/dashboard", label: "主页概览", icon: <AppstoreOutlined /> },
    { key: "/orders", label: "订单管理", icon: <FileTextOutlined /> },
    { key: "/shipments", label: "物流追踪", icon: <TruckOutlined /> },
    { key: "/carriers", label: "承运商管理", icon: <GlobalOutlined /> },
    ...(op
      ? [
          {
            key: "/business-config",
            label: "业务配置",
            icon: <ControlOutlined />,
          },
        ]
      : []),
    { key: "/rates", label: "物流资费", icon: <DollarOutlined /> },
    { key: "/rules", label: "节点配置", icon: <ControlOutlined /> },
    ...(fin
      ? [{ key: "/finance", label: "财务管理", icon: <DollarOutlined /> }]
      : []),
    { key: "/settings", label: "系统设置", icon: <SettingOutlined /> },
  ];
  const section = "/" + route.path.split("/")[1],
    title = menu.find((m) => m.key === section)?.label || "工作台";
  let page: ReactNode;
  if (route.path.startsWith("/orders/"))
    page = <OrderDetail ident={Number(route.path.split("/")[2])} op={op} />;
  else if (route.path.startsWith("/shipments/"))
    page = <ShipmentDetail ident={Number(route.path.split("/")[2])} op={op} />;
  else if (section === "/orders")
    page = <Orders op={op} params={route.params} />;
  else if (section === "/shipments") page = <Shipments op={op} />;
  else if (section === "/carriers") page = <Carriers op={op} />;
  else if (section === "/business-config")
    page = op ? (
      <BusinessConfig />
    ) : (
      <Alert type="error" message="无访问权限" />
    );
  else if (section === "/rules") page = <Rules op={op} />;
  else if (section === "/finance")
    page = fin ? <Finance /> : <Alert type="error" message="无财务权限" />;
  else if (section === "/rates")
    page = (
      <>
        <PageHead
          eyebrow="CARRIER SERVICES"
          title="物流资费"
          description="统一维护承运商报价的预留入口"
        />
        <Card>
          <Empty description="物流资费规划中，本期不开放编辑" />
        </Card>
      </>
    );
  else if (section === "/settings") page = <Settings user={user} />;
  else page = <Dashboard />;
  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="#/dashboard">
          <div className="brand-mark">
            <GlobalOutlined />
          </div>
          <div>
            <strong>跨境物流</strong>
            <span>跨境物流管理系统</span>
          </div>
        </a>
        <div className="nav-caption">
          工作空间 <span>WORKSPACE</span>
        </div>
        <nav>
          {menu.map((m) => (
            <a
              key={m.key}
              href={"#" + m.key}
              className={section === m.key ? "active" : ""}
              aria-label={m.label}
            >
              {m.icon}
              <span>{m.label}</span>
              {section === m.key && <i />}
            </a>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="company-mark">CB</div>
          <div>
            <b>内部业务工作台</b>
            <small>单公司 · 北京时间 UTC+8</small>
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <Space size={20}>
            <span className="breadcrumb">
              工作空间 <span>/</span> <b>{title}</b>
            </span>
          </Space>
          <Space size={18}>
            <span className="timezone">
              <ClockCircleOutlined /> 北京时间
            </span>
            <Button
              type="text"
              aria-label="查看预警"
              icon={<BellOutlined aria-hidden="true" />}
              onClick={() => go("/dashboard")}
            />
            <div className="user">
              <Avatar style={{ background: "#E4F3FB", color: "#247FAF" }}>
                {user.name.slice(0, 1)}
              </Avatar>
              <div>
                <b>{user.name}</b>
                <small>{ROLES[user.role]}</small>
              </div>
            </div>
            <Button
              type="text"
              aria-label="退出登录"
              icon={<LogoutOutlined aria-hidden="true" />}
              onClick={async () => {
                try {
                  await api("/logout", "POST");
                } finally {
                  sessionStorage.removeItem("crossborder_token");
                  setUser(null);
                }
              }}
            />
          </Space>
        </header>
        <main key={route.path}>{page}</main>
        <footer>
          跨境物流管理系统{" "}
          <span>业务时间统一以北京时间展示 · 重量 kg · 尺寸 cm · 体积 m³</span>
        </footer>
      </div>
    </div>
  );
}

function Login({ onLogin }: { onLogin: (u: Row) => void }) {
  const [error, setError] = useState(""),
    [loading, setLoading] = useState(false);
  return (
    <div className="login-page">
      <div className="login-story">
        <div className="login-logo">
          <GlobalOutlined /> CROSSBORDER LOGISTICS
        </div>
        <div className="orbit one" />
        <div className="orbit two" />
        <div className="story-content">
          <span className="eyebrow">连接业务与每一段旅程</span>
          <h1>
            让跨境运输
            <br />
            每一步，都清晰。
          </h1>
          <p>
            从海外备货到目的仓签收
            <br />
            订单、运输、轨迹与预警，在一个工作台协同。
          </p>
          <div className="route-graphic">
            <span>深圳</span>
            <i />
            <TruckOutlined />
            <i />
            <span>世界各地</span>
          </div>
        </div>
        <small>跨境物流管理系统 · 内部业务工作空间</small>
      </div>
      <div className="login-panel">
        <div className="login-box">
          <div className="brand-mark">
            <GlobalOutlined />
          </div>
          <h2>欢迎登录</h2>
          <p>跨境物流管理系统</p>
          {error && (
            <Alert
              type="error"
              showIcon
              message={error}
              style={{ marginBottom: 20 }}
            />
          )}
          <Form
            layout="vertical"
            onFinish={async (values) => {
              setLoading(true);
              setError("");
              try {
                const result = await api("/login", "POST", values);
                sessionStorage.setItem("crossborder_token", result.token);
                onLogin(result.user);
              } catch (e) {
                setError(errorText(e));
              } finally {
                setLoading(false);
              }
            }}
          >
            <Field name="username" label="账号" required>
              <Input
                size="large"
                autoComplete="username"
                placeholder="请输入内部账号"
              />
            </Field>
            <Field name="password" label="密码" required>
              <Input.Password
                size="large"
                autoComplete="current-password"
                placeholder="请输入密码"
              />
            </Field>
            <Button
              block
              type="primary"
              size="large"
              htmlType="submit"
              loading={loading}
            >
              登录工作台 <ArrowRightOutlined />
            </Button>
          </Form>
          <div className="login-divider">企业账号登录</div>
          <Button
            size="large"
            block
            icon={<LinkOutlined aria-hidden="true" />}
            onClick={() => {
              window.location.href = "/api/auth/feishu/start";
            }}
          >
            飞书免密登录
          </Button>
          <small>飞书账号需由管理员绑定后使用</small>
        </div>
      </div>
    </div>
  );
}

function Dashboard() {
  const [filters, setFilters] = useState<Row>(() =>
    Object.fromEntries(parseRoute().params.entries()),
  );
  useEffect(() => {
    window.history.replaceState(
      null,
      "",
      window.location.pathname +
        window.location.search +
        "#/dashboard?" +
        query(filters),
    );
  }, [filters]);
  const data = useData("/dashboard?" + query(filters)),
    cs = useData("/carriers");
  const d = data.data;
  const drill = (state: string) =>
    go("/orders?" + query({ ...filters, state }));
  return (
    <>
      <PageHead
        eyebrow="OPERATIONS OVERVIEW"
        title="物流运营概览"
        description="从备货到签收，掌握每一笔跨境运输的进度。"
        actions={
          <>
            <span className="live-label">
              <i /> 业务实时汇总
            </span>
            <Button
              icon={<ReloadOutlined aria-hidden="true" />}
              onClick={data.reload}
            >
              刷新数据
            </Button>
          </>
        }
      />
      <FilterBar
        values={filters}
        onChange={setFilters}
        carriers={cs.data || []}
      />
      <Load state={data}>
        {d && (
          <>
            <div className="metrics">
              {[
                {
                  label: "有效订单总数",
                  value: d.total,
                  icon: <FileTextOutlined />,
                  hint: "按 SKU 订单去重统计",
                  color: "blue",
                  click: () => go("/orders?" + query(filters)),
                },
                {
                  label: "运输中订单",
                  value: d.in_transit,
                  icon: <TruckOutlined />,
                  hint: "已发出 · 尚未到港",
                  color: "purple",
                  click: () => drill("运输中"),
                },
                {
                  label: "超时预警订单",
                  value: d.overdue,
                  icon: <WarningOutlined />,
                  hint: "需要优先关注的运输",
                  color: "red",
                  click: () =>
                    go(
                      "/orders?" +
                        query({
                          ...filters,
                          ids:
                            [
                              ...new Set(
                                d.alerts
                                  .filter((a: Row) => a.state === "overdue")
                                  .flatMap((a: Row) => a.order_ids),
                              ),
                            ].join(",") || "0",
                          alert_state: "overdue",
                        }),
                    ),
                },
                {
                  label: "全部到仓订单",
                  value: d.completed,
                  icon: <CheckCircleOutlined />,
                  hint: "整单货品已到仓",
                  color: "green",
                  click: () => drill("全部到仓"),
                },
              ].map((m) => (
                <button
                  className={"metric " + m.color}
                  key={m.label}
                  onClick={m.click}
                >
                  <div className="metric-top">
                    <span>{m.label}</span>
                    <i>{m.icon}</i>
                  </div>
                  <strong>
                    {num(m.value)}
                    <small>单</small>
                  </strong>
                  <div className="metric-foot">
                    {m.hint}
                    <ArrowRightOutlined />
                  </div>
                </button>
              ))}
            </div>
            <div className="chart-grid">
              <Card
                title={
                  <>
                    <span className="card-title">订单新增趋势</span>
                    <small className="card-sub">近14个北京时间自然日</small>
                  </>
                }
                extra={<Tag bordered={false}>每日新增</Tag>}
              >
                <Trend data={d.trend} />
              </Card>
              <Card
                title="订单流转分布"
                extra={<span className="muted">共 {d.total} 单</span>}
              >
                <div className="state-list">
                  {d.states.map((s: Row, i: number) => (
                    <button key={s.state} onClick={() => drill(s.state)}>
                      <span>
                        <i
                          style={{
                            background: [
                              "#B0C8D5",
                              "#A2D1E9",
                              "#6DB7DD",
                              "#4999BD",
                              "#7EADC2",
                              "#4E9C8C",
                              "#D2A26A",
                            ][i],
                          }}
                        />
                        {s.state}
                      </span>
                      <div>
                        <Progress
                          percent={d.total ? (s.count / d.total) * 100 : 0}
                          showInfo={false}
                          size="small"
                          strokeColor={
                            [
                              "#B0C8D5",
                              "#A2D1E9",
                              "#6DB7DD",
                              "#4999BD",
                              "#7EADC2",
                              "#4E9C8C",
                              "#D2A26A",
                            ][i]
                          }
                        />
                        <b>{s.count}</b>
                      </div>
                    </button>
                  ))}
                </div>
              </Card>
            </div>
            <div className="cargo-strip">
              <div>
                <InboxOutlined />
                <span>当前筛选货量</span>
              </div>
              <p>
                <b>{num(d.quantity)}</b> 件货品
              </p>
              <p>
                <b>{num(d.weight)}</b> kg 总毛重
              </p>
              <p>
                <b>{num(d.volume)}</b> m³ 总体积
              </p>
              <small>资料缺失时显示 —，不展示不完整合计</small>
            </div>
            <div className="section-heading">
              <div>
                <h2>超时预警</h2>
                <p>按运单当前应完成节点判断，及时处理运输风险</p>
              </div>
              <Tag color="orange" bordered={false}>
                <ClockCircleOutlined /> 超时宽限天数可在系统设置调整
              </Tag>
            </div>
            <div className="alert-grid">
              {["departure", "arrival", "clearance", "warehouse"].map((node) => (
                <AlertPanel
                  key={node}
                  node={node}
                  alerts={d.alerts.filter((a: Row) => a.node === node)}
                />
              ))}
            </div>
            {d.missing.length > 0 && (
              <Card
                className="missing-card"
                title={
                  <Space>
                    <FileTextOutlined />
                    待补充预计时间 <Tag>{d.missing.length}</Tag>
                  </Space>
                }
              >
                <div className="missing-list">
                  {d.missing.map((m: Row) => (
                    <a
                      key={m.shipment_id}
                      href={"#/shipments/" + m.shipment_id}
                    >
                      {m.number}
                      <span>{NODES[m.node]} · 缺少预计时间</span>
                      <ArrowRightOutlined />
                    </a>
                  ))}
                </div>
              </Card>
            )}
          </>
        )}
      </Load>
    </>
  );
}
function Trend({ data }: { data: Row[] }) {
  const max = Math.max(1, ...data.map((x) => x.count));
  return (
    <div className="trend">
      <div className="trend-y">
        {[max, Math.round(max / 2), 0].map((n, i) => (
          <span key={i}>{n}</span>
        ))}
      </div>
      <div className="trend-plot">
        <div className="grid-lines">
          <i />
          <i />
          <i />
        </div>
        <svg
          viewBox="0 0 800 150"
          preserveAspectRatio="none"
          role="img"
          aria-label="近14日订单新增趋势"
        >
          <defs>
            <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#6DB7DD" stopOpacity=".2" />
              <stop offset="100%" stopColor="#6DB7DD" stopOpacity="0" />
            </linearGradient>
          </defs>
          <polygon
            points={
              "0,150 " +
              data
                .map(
                  (d, i) => `${(i * 800) / 13},${140 - (d.count / max) * 120}`,
                )
                .join(" ") +
              " 800,150"
            }
            fill="url(#area)"
          />
          <polyline
            points={data
              .map((d, i) => `${(i * 800) / 13},${140 - (d.count / max) * 120}`)
              .join(" ")}
            fill="none"
            stroke="#459DC9"
            strokeWidth="2.5"
            vectorEffect="non-scaling-stroke"
          />
          {data.map((d, i) => (
            <circle
              key={d.day}
              cx={(i * 800) / 13}
              cy={140 - (d.count / max) * 120}
              r="3.8"
              fill="white"
              stroke="#459DC9"
              strokeWidth="2"
            >
              <title>
                {d.day}：{d.count}单
              </title>
            </circle>
          ))}
        </svg>
        <div className="trend-labels">
          {data
            .filter((_, i) => i % 2 === 0 || i === 13)
            .map((d) => (
              <span key={d.day}>{d.day.slice(5).replace("-", "/")}</span>
            ))}
        </div>
      </div>
    </div>
  );
}
function AlertPanel({ node, alerts }: { node: string; alerts: Row[] }) {
  const rows = alerts.filter((a) => a.state === "overdue");
  return (
    <Card
      className="alert-panel"
      title={
        <Space>
          <span className={"node-icon " + node}>
            {node === "departure" ? (
              <ExportOutlined />
            ) : node === "arrival" ? (
              <GlobalOutlined />
            ) : node === "clearance" ? (
              <CheckCircleOutlined />
            ) : (
              <InboxOutlined />
            )}
          </span>
          {node === "departure"
            ? "发出超时"
            : node === "arrival"
              ? "到港 / 到站超时"
              : node === "clearance"
                ? "清关超时"
                : "到仓超时"}
        </Space>
      }
    >
      <div className="overdue-count">
        超时运单 <Tag color="error">{rows.length}</Tag>
      </div>
      {rows.length ? (
        rows.slice(0, 6).map((a) => (
          <button
            className="alert-item"
            key={a.shipment_id}
            onClick={() =>
              go(
                "/orders?" +
                  query({
                    ids: a.order_ids.join(","),
                    alert_node: node,
                    alert_state: "overdue",
                  }),
              )
            }
          >
            <div>
              <strong>{a.waybill || "待补充运单号"}</strong>
              <Tag color="error">
                超时{" "}
                {a.overdue_days > 0 && a.overdue_days < 0.01
                  ? "<0.01"
                  : Number(a.overdue_days.toFixed(2))}{" "}
                天
              </Tag>
            </div>
            <span>
              {a.carrier_name} <small>{a.order_ids.length} 个SKU订单</small>
            </span>
            <div className="alert-time">
              触发时间 {bj(a.deadline)}
              <ArrowRightOutlined />
            </div>
          </button>
        ))
      ) : (
        <div className="clear-state">
          <CheckCircleOutlined />
          <span>暂无超时预警</span>
        </div>
      )}
    </Card>
  );
}

function OrderAllocations({ order }: { order: Row }) {
  return order.allocations?.length ? (
    <Table<Row>
      rowKey="shipment_id"
      size="small"
      pagination={false}
      dataSource={order.allocations}
      columns={[
        {
          title: "运单号",
          render: (_, r) => (
            <a href={"#/shipments/" + r.shipment_id}>
              {r.waybill || "待补充运单号"}
            </a>
          ),
        },
        { title: "承运商", dataIndex: "carrier_name" },
        { title: "本次运输数量", dataIndex: "quantity", render: num },
        { title: "物流进度", dataIndex: "state", render: status },
      ]}
    />
  ) : (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description="暂无关联运单，待承运商下单后同步或手动关联。"
    />
  );
}

function Orders({ op, params }: { op: boolean; params: URLSearchParams }) {
  const initial = Object.fromEntries(params.entries());
  const [filters, setFilters] = useState<Row>(initial),
    [editor, setEditor] = useState<Row | null>(null),
    [transport, setTransport] = useState<Row | null>(null),
    [selected, setSelected] = useState<React.Key[]>([]);
  const state = useData(
      "/orders?" +
        query(
          Object.fromEntries(
            Object.entries(filters).filter(([k]) => !k.startsWith("alert_")),
          ),
        ),
    ),
    carriers = useData("/carriers");
  const { message, modal } = AntApp.useApp();
  useEffect(() => {
    setFilters(Object.fromEntries(params.entries()));
  }, [params.toString()]);
  useEffect(() => {
    window.history.replaceState(
      null,
      "",
      window.location.pathname +
        window.location.search +
        "#/orders?" +
        query(filters),
    );
  }, [filters]);
  const act = async (f: () => Promise<unknown>) => {
    try {
      await f();
      message.success("操作成功");
      state.reload();
    } catch (e) {
      modal.error({
        title: "操作未完成",
        content: <pre className="error-pre">{errorText(e)}</pre>,
      });
    }
  };
  const detailColumns = [
    {
      title: "物流轨迹状态",
      dataIndex: "logistics_state",
      width: 140,
      fixed: "left" as const,
      render: status,
    },
    {
      title: "系统单号",
      dataIndex: "number",
      width: 205,
      render: (v: string, r: Row) => (
        <a className="order-number" href={"#/orders/" + r.id}>
          {v}
        </a>
      ),
    },
    { title: "备货单号", dataIndex: "stock_number", width: 180 },
    {
      title: "运单号",
      dataIndex: "waybill",
      width: 225,
      render: (_: string, r: Row) =>
        r.allocations?.length ? (
          <Space direction="vertical">
            {r.allocations.map((a: Row) => (
              <a key={a.shipment_id} href={"#/shipments/" + a.shipment_id}>
                {a.waybill || "待补充运单号"} · {a.quantity}件
              </a>
            ))}
          </Space>
        ) : (
          <span className="muted">待承运商下单后关联</span>
        ),
    },
    {
      title: "承运商",
      dataIndex: "carrier_name",
      width: 160,
      render: (value: string) => value || "—",
    },
    { title: "SKU", dataIndex: "sku", width: 170 },
    { title: "品名", dataIndex: "name", width: 180 },
    {
      title: "异常状态",
      dataIndex: "exception_state",
      width: 120,
      render: exceptionStatus,
    },
    { title: "备货数量", dataIndex: "quantity", width: 110, render: num },
    { title: "待下单数量", dataIndex: "unallocated", width: 110, render: num },
    { title: "负责人", dataIndex: "owner", width: 90 },
    {
      title: "操作",
      width: 240,
      fixed: "right" as const,
      render: (_: unknown, r: Row) => (
        <Space>
          <Button
            type="link"
            size="small"
            onClick={() => go("/orders/" + r.id)}
          >
            详情
          </Button>
          {op && (
            <Button
              type="link"
              size="small"
              disabled={
                !r.unallocated || r.state === "已取消" || r.legacy_conflict
              }
              onClick={() => setTransport({ order_id: r.id })}
            >
              关联运单
            </Button>
          )}
          {op && (
            <Button
              type="link"
              size="small"
              disabled={r.state === "已取消"}
              onClick={() => setEditor(r)}
            >
              编辑
            </Button>
          )}
        </Space>
      ),
    },
  ];
  const data: Row[] = state.data || [];
  const stockRows = Object.values(
    data.reduce((acc: Record<string, Row>, r: Row) => {
      const key = `${r.source_system}:${r.stock_number}`;
      const stock = (acc[key] ??= {
        id: key,
        stock_number: r.stock_number,
        source: r.source,
        logistics_state: r.stock_logistics_state,
        rows: [],
        quantity: 0,
        allocated: 0,
        unallocated: 0,
        delivered: 0,
        shipment_ids: [],
        origins: [],
        destinations: [],
        carriers: [],
        platforms: [],
        exception_state: "—",
      });
      stock.rows.push(r);
      stock.platforms = [
        ...new Set([...stock.platforms, r.platform].filter(Boolean)),
      ];
      stock.origins = [
        ...new Set([...stock.origins, r.origin].filter(Boolean)),
      ];
      stock.destinations = [
        ...new Set([...stock.destinations, r.destination].filter(Boolean)),
      ];
      stock.carriers = [
        ...new Set(
          [
            ...stock.carriers,
            ...(r.allocations || []).map((a: Row) => a.carrier_name),
          ].filter(Boolean),
        ),
      ];
      stock.exception_state = stock.rows.some(
        (o: Row) => o.exception_state === "超时",
      )
        ? "超时"
        : stock.rows.some((o: Row) => o.exception_state === "待补充时效")
          ? "待补充时效"
          : stock.rows.some((o: Row) => o.exception_state === "正常")
            ? "正常"
            : "—";
      for (const field of ["quantity", "allocated", "unallocated", "delivered"])
        stock[field] += r[field] || 0;
      stock.shipment_ids = [
        ...new Set([...stock.shipment_ids, ...r.shipment_ids]),
      ];
      return acc;
    }, {}),
  );
  return (
    <>
      <PageHead
        eyebrow="SKU ORDERS"
        title="订单管理"
        description="先同步备货需求，承运商下单后按实际数量关联运单，持续追踪分批运输进度。"
        actions={
          <>
            <Button
              icon={<ExportOutlined aria-hidden="true" />}
              onClick={() =>
                act(() =>
                  download("/orders/export?" + query(filters), "SKU订单.xlsx"),
                )
              }
            >
              导出
            </Button>
            {op && (
              <>
                <Button
                  type="primary"
                  icon={<PlusOutlined aria-hidden="true" />}
                  onClick={() => setEditor({})}
                >
                  新建订单
                </Button>
              </>
            )}
          </>
        }
      />
      <FilterBar
        values={filters}
        onChange={setFilters}
        carriers={carriers.data || []}
      />
      {filters.ids && (
        <Alert
          closable
          onClose={() => setFilters({ ...filters, ids: "" })}
          showIcon
          type="warning"
          message={
            "正在查看预警关联订单" +
            (filters.alert_node ? " · " + NODES[filters.alert_node] : "") +
            (filters.alert_state === "overdue" ? " · 超时" : "")
          }
          style={{ marginBottom: 16 }}
        />
      )}
      <Card className="table-card">
        <div className="table-toolbar">
          <Space wrap>
            <Input
              allowClear
              prefix={<SearchOutlined />}
              placeholder="搜索单号、备货单、SKU、品名、运单号"
              value={filters.q || ""}
              onChange={(e) => setFilters({ ...filters, q: e.target.value })}
              style={{ width: 290 }}
            />
            <Select
              allowClear
              placeholder="全部状态"
              value={filters.state || undefined}
              options={opts(STATES)}
              onChange={(v) => setFilters({ ...filters, state: v || "" })}
              style={{ width: 140 }}
            />
            <Select
              allowClear
              placeholder="全部来源"
              value={filters.source || undefined}
              options={opts(["手工创建", "ERP同步"])}
              onChange={(v) => setFilters({ ...filters, source: v || "" })}
              style={{ width: 130 }}
            />
            <Input
              allowClear
              placeholder="负责人"
              value={filters.owner || ""}
              onChange={(e) =>
                setFilters({ ...filters, owner: e.target.value })
              }
              style={{ width: 110 }}
            />
            <Input
              allowClear
              placeholder="精确SKU"
              value={filters.sku || ""}
              onChange={(e) => setFilters({ ...filters, sku: e.target.value })}
              style={{ width: 130 }}
            />
          </Space>
          <Space wrap>
            <Button
              icon={<ReloadOutlined aria-hidden="true" />}
              onClick={state.reload}
              aria-label="刷新订单列表"
            />
          </Space>
        </div>
        {op && (
          <div className="import-tools">
            <Space wrap>
              <Button
                type="text"
                size="small"
                onClick={() =>
                  act(() =>
                    download(
                      "/orders/export?template=true",
                      "订单导入模板.xlsx",
                    ),
                  )
                }
              >
                下载导入模板
              </Button>
              <Upload
                accept=".xlsx"
                showUploadList={false}
                beforeUpload={(file) => {
                  const form = new FormData();
                  form.append("file", file);
                  act(() => api("/orders/import", "POST", form));
                  return false;
                }}
              >
                <Button type="text" size="small">
                  Excel 导入
                </Button>
              </Upload>
              <Button
                type="text"
                size="small"
                disabled={!selected.length}
                onClick={() =>
                  act(async () => {
                    const ids = [
                      ...new Set(
                        data
                          .filter((o) => selected.includes(o.id))
                          .flatMap((o) => o.shipment_ids),
                      ),
                    ];
                    if (!ids.length) throw new Error("所选订单尚未关联运单");
                    const shipments: Row[] = await api("/shipments");
                    for (const p of ["czgj", "huoxing"]) {
                      const matched = shipments
                        .filter((s) => ids.includes(s.id) && s.provider === p)
                        .map((s) => s.id);
                      if (matched.length)
                        await api("/sync-jobs", "POST", {
                          provider: p,
                          kind: "tracks",
                          shipment_ids: matched,
                        });
                    }
                  })
                }
              >
                批量查询轨迹（已选 {selected.length}）
              </Button>
            </Space>
          </div>
        )}
        <Load state={state}>
          <Table<Row>
            rowKey="id"
            dataSource={stockRows}
            tableLayout="fixed"
            scroll={{ x: 2150 }}
            columns={[
              {
                title: "物流轨迹状态",
                dataIndex: "logistics_state",
                width: 140,
                fixed: "left" as const,
                render: status,
              },
              {
                title: "备货单号",
                dataIndex: "stock_number",
                width: 240,
                ellipsis: true,
                render: (v) => <b>{v}</b>,
              },
              {
                title: "订单来源",
                dataIndex: "source",
                width: 120,
                render: (v) => (
                  <Tag
                    bordered={false}
                    color={v === "ERP同步" ? "blue" : "default"}
                  >
                    {v}
                  </Tag>
                ),
              },
              {
                title: "发出仓库",
                width: 150,
                render: (_, r) => r.origins.join("、") || "—",
              },
              {
                title: "平台",
                width: 130,
                render: (_, r) => r.platforms.join("、") || "—",
              },
              {
                title: "收货仓库",
                width: 150,
                render: (_, r) => r.destinations.join("、") || "—",
              },
              {
                title: "承运商",
                width: 180,
                render: (_, r) => r.carriers.join("、") || "—",
              },
              {
                title: "异常状态",
                dataIndex: "exception_state",
                width: 120,
                render: exceptionStatus,
              },
              { title: "SKU数", width: 90, render: (_, r) => r.rows.length },
              ...[
                ["备货数量", "quantity"],
                ["待下单数量", "unallocated"],
              ].map(([title, dataIndex]) => ({
                title,
                dataIndex,
                width: 120,
                render: num,
              })),
              {
                title: "关联运单",
                width: 110,
                render: (_, r) => `${r.shipment_ids.length}票`,
              },
              {
                title: "分配状态",
                width: 130,
                render: (_, r) => (
                  <Tag>
                    {r.rows.some((o: Row) => o.legacy_conflict)
                      ? "待核对"
                      : r.rows.every((o: Row) => o.state === "已取消")
                        ? "已取消"
                        : r.allocated === 0
                          ? "待下单"
                          : r.unallocated > 0
                            ? "部分关联"
                            : "全部关联"}
                  </Tag>
                ),
              },
              {
                title: "到仓进度",
                width: 160,
                render: (_, r) => `${num(r.delivered)} / ${num(r.quantity)}件`,
              },
            ]}
            expandable={{
              expandedRowRender: (stock) => (
                <Table<Row>
                  rowKey="id"
                  dataSource={stock.rows}
                  columns={detailColumns}
                  pagination={false}
                  scroll={{ x: 2100 }}
                  expandable={{
                    expandedRowRender: (order) => (
                      <OrderAllocations order={order} />
                    ),
                  }}
                  rowSelection={
                    op
                      ? {
                          selectedRowKeys: selected,
                          onChange: (keys) =>
                            setSelected([
                              ...selected.filter(
                                (id) =>
                                  !stock.rows.some((r: Row) => r.id === id),
                              ),
                              ...keys,
                            ]),
                        }
                      : undefined
                  }
                />
              ),
            }}
            pagination={{
              defaultPageSize: 15,
              showSizeChanger: true,
              showTotal: (n) => `共 ${n} 张备货单（按当前筛选结果汇总）`,
            }}
          />
        </Load>
      </Card>
      {transport && (
        <Editor
          kind="shipment"
          initial={transport}
          onClose={() => setTransport(null)}
          onSaved={() => {
            setTransport(null);
            state.reload();
          }}
        />
      )}
      {editor && (
        <Editor
          kind="order"
          initial={editor}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function OrderTransport({ order }: { order: Row }) {
  return (
    <Card title="本单运输" className="order-transport">
      {order.legacy_conflict && (
        <Alert
          showIcon
          type="warning"
          message="历史运输关联待核对"
          description="关联数量异常，请核实历史运单及运输数量。"
          style={{ marginBottom: 16 }}
        />
      )}
      {order.shipments.length ? (
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          {order.shipments.map((shipment: Row) => (
            <Card
              key={shipment.id}
              size="small"
              type="inner"
              className="order-waybill"
              title={
                <a href={"#/shipments/" + shipment.id}>
                  {shipment.waybill || "待补充运单号"}
                </a>
              }
              extra={status(shipment.state)}
            >
              <p className="muted">
                {shipment.carrier_name} · 本商品运输{" "}
                {num(shipment.order_quantity)} 件
              </p>
              {shipment.sync_error && (
                <Alert
                  showIcon
                  type="warning"
                  message="最近同步失败"
                  description={shipment.sync_error}
                  style={{ marginBottom: 16 }}
                />
              )}
              {shipment.tracks.length ? (
                <Timeline
                  items={shipment.tracks.map((track: Row) => ({
                    color: track.node ? "blue" : "gray",
                    children: (
                      <div className="track-content">
                        <span className="muted">
                          {bj(track.time)} · {track.location || "位置未提供"}
                        </span>
                        <p>{track.text}</p>
                        <Space wrap>
                          {track.node && <Tag>{NODES[track.node]}</Tag>}
                          <Tag>
                            {track.source === "manual"
                              ? "人工录入"
                              : PROVIDERS[track.source] || track.source}
                          </Tag>
                        </Space>
                      </div>
                    ),
                  }))}
                />
              ) : (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="暂无物流轨迹，可前往运单详情同步轨迹。"
                />
              )}
            </Card>
          ))}
        </Space>
      ) : (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="暂无关联运单，待承运商下单后关联。"
        />
      )}
    </Card>
  );
}

function OrderDetail({ ident, op }: { ident: number; op: boolean }) {
  const state = useData("/orders/" + ident),
    [edit, setEdit] = useState(false),
    [transport, setTransport] = useState(false),
    [reason, setReason] = useState(""),
    [cancel, setCancel] = useState(false);
  const d = state.data;
  const { message } = AntApp.useApp();
  return (
    <>
      <Button type="link" onClick={() => go("/orders")}>
        ← 返回订单列表
      </Button>
      <Load state={state}>
        {d && (
          <>
            <PageHead
              eyebrow="ORDER DETAIL"
              title={d.number}
              description={`${d.stock_number} / ${d.sku}`}
              actions={
                <>
                  {status(d.state)}
                  {op && (
                    <>
                      <Button
                        type="primary"
                        disabled={
                          !d.unallocated ||
                          d.state === "已取消" ||
                          d.legacy_conflict
                        }
                        onClick={() => setTransport(true)}
                      >
                        关联运单
                      </Button>
                      <Button
                        disabled={d.state === "已取消"}
                        onClick={() => setEdit(true)}
                      >
                        编辑订单
                      </Button>
                      <Button
                        danger
                        disabled={
                          d.shipment_ids.length > 0 || d.state === "已取消"
                        }
                        onClick={() => setCancel(true)}
                      >
                        取消订单
                      </Button>
                    </>
                  )}
                </>
              }
            />
            <div className="detail-grid">
              <Card title="订单资料">
                <Descriptions
                  column={2}
                  items={[
                    ["备货单号", d.stock_number],
                    ["SKU", d.sku],
                    ["品名", d.name],
                    ["订单来源", d.source],
                    ["平台", d.platform || "—"],
                    ["负责人", d.owner || "—"],
                    ["发货仓", d.origin],
                    ["目的仓", d.destination],
                    ["入库单号", d.inbound_number || "—"],
                    ["备货单状态", d.stock_status || "—"],
                    ["数量", d.quantity + " 件"],
                    ["已关联数量", d.allocated + " 件"],
                    ["待关联数量", d.unallocated + " 件"],
                    ["已到仓数量", d.delivered + " 件"],
                    [
                      "分配状态",
                      d.allocation_state === "待关联运单"
                        ? "待下单"
                        : d.allocation_state,
                    ],
                    ["箱数（资料）", d.box_count],
                    ["总毛重", num(d.weight) + " kg"],
                    [
                      "尺寸（资料）",
                      [d.length, d.width, d.height].every((v) => v)
                        ? `${d.length} × ${d.width} × ${d.height} cm`
                        : "—",
                    ],
                    ["总体积", num(d.volume) + " m³"],
                    ["备注", d.notes || "—"],
                  ].map(([label, children]) => ({
                    key: label,
                    label,
                    children,
                  }))}
                />
              </Card>
              <OrderTransport order={d} />
            </div>
            {transport && (
              <Editor
                kind="shipment"
                initial={{ order_id: ident }}
                onClose={() => setTransport(false)}
                onSaved={() => {
                  setTransport(false);
                  state.reload();
                }}
              />
            )}
            {edit && (
              <Editor
                kind="order"
                initial={d}
                onClose={() => setEdit(false)}
                onSaved={() => {
                  setEdit(false);
                  state.reload();
                }}
              />
            )}
            <Modal
              open={cancel}
              title="取消订单"
              onCancel={() => setCancel(false)}
              onOk={async () => {
                try {
                  await api(`/orders/${ident}/cancel`, "POST", { reason });
                  setCancel(false);
                  state.reload();
                } catch (e) {
                  message.error(errorText(e));
                }
              }}
            >
              <Input.TextArea
                aria-label="取消原因"
                placeholder="填写取消原因"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Modal>
          </>
        )}
      </Load>
    </>
  );
}

function Shipments({ op }: { op: boolean }) {
  const state = useData("/shipments"),
    [open, setOpen] = useState(false),
    [q, setQ] = useState(""),
    [s, setS] = useState("");
  return (
    <>
      <PageHead
        eyebrow="SHIPMENT TRACKING"
        title="物流追踪"
        description="按实际数量关联备货商品，支持分批运输与多商品合运，追踪每票物流进度。"
        actions={
          op && (
            <Button
              type="primary"
              icon={<PlusOutlined aria-hidden="true" />}
              onClick={() => setOpen(true)}
            >
              关联运单
            </Button>
          )
        }
      />
      <Card className="table-card">
        <div className="table-toolbar">
          <Space>
            <Input
              placeholder="搜索运单号或备货单"
              prefix={<SearchOutlined />}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <Select
              placeholder="全部状态"
              allowClear
              options={opts(STATES.filter((s) => s !== "待关联运单"))}
              value={s || undefined}
              onChange={(v) => setS(v || "")}
              style={{ width: 150 }}
            />
          </Space>
          <Button
            icon={<ReloadOutlined aria-hidden="true" />}
            onClick={state.reload}
          >
            刷新
          </Button>
        </div>
        <Load state={state}>
          <Table<Row>
            rowKey="id"
            dataSource={(state.data || []).filter(
              (r: Row) =>
                (!q ||
                  (
                    r.waybill +
                    " " +
                    (r.stock_numbers || []).join(" ")
                  ).includes(q)) &&
                (!s || r.state === s),
            )}
            scroll={{ x: 1960 }}
            columns={[
              {
                title: "运单号",
                dataIndex: "waybill",
                width: 230,
                render: (v, r) => (
                  <a href={"#/shipments/" + r.id}>{v || "待补充运单号"}</a>
                ),
              },
              { title: "承运商", dataIndex: "carrier_name", width: 150 },
              {
                title: "备货单",
                width: 220,
                render: (_, r) => (
                  <Space direction="vertical">
                    {(r.stock_numbers || []).map((stock: string) => (
                      <a
                        key={stock}
                        href={"#/orders?q=" + encodeURIComponent(stock)}
                      >
                        {stock}
                      </a>
                    ))}
                  </Space>
                ),
              },
              {
                title: "异常状态",
                dataIndex: "exception_state",
                width: 120,
                render: (_, r) => (
                  <Tooltip
                    title={
                      r.next_node
                        ? `下一节点：${NODES[r.next_node]}；预计：${bj(r.next_estimated)}`
                        : undefined
                    }
                  >
                    {exceptionStatus(r.exception_state)}
                  </Tooltip>
                ),
              },
              {
                title: "物流方式",
                render: (_, r) => r.service.mode,
                width: 110,
              },
              {
                title: "清关方式",
                render: (_, r) => r.service.customs,
                width: 140,
              },
              { title: "货品数量（件）", dataIndex: "quantity", width: 130 },
              {
                title: "订单数",
                render: (_, r) => r.order_ids.length,
                width: 90,
              },
              { title: "运输状态", dataIndex: "state", render: status },
              {
                title: "同步状态",
                width: 110,
                render: (_, r) =>
                  r.sync_error ? (
                    <Tag color="error">同步失败</Tag>
                  ) : r.last_sync ? (
                    <Tag color="success">已同步</Tag>
                  ) : (
                    <Tag>尚未同步</Tag>
                  ),
              },
              {
                title: "最后成功同步",
                dataIndex: "last_sync",
                width: 190,
                render: bj,
              },
              {
                title: "操作",
                fixed: "right",
                render: (_, r) => (
                  <Button type="link" onClick={() => go("/shipments/" + r.id)}>
                    查看轨迹
                  </Button>
                ),
              },
            ]}
          />
        </Load>
      </Card>
      {open && (
        <Editor
          kind="shipment"
          initial={{}}
          onClose={() => setOpen(false)}
          onSaved={() => {
            setOpen(false);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function ShipmentDetail({ ident, op }: { ident: number; op: boolean }) {
  const state = useData("/shipments/" + ident),
    tracks = useData(`/shipments/${ident}/tracks`),
    [fillWaybill, setFillWaybill] = useState(false),
    [preview, setPreview] = useState<Row | null>(null),
    [confirmTrack, setConfirmTrack] = useState<Row | null>(null);
  const [node, setNode] = useState<string | undefined>(),
    [reason, setReason] = useState("");
  const { message } = AntApp.useApp();
  const d = state.data;
  const reload = () => {
    state.reload();
    tracks.reload();
  };
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      message.success("操作成功");
      reload();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <>
      <Button type="link" onClick={() => go("/shipments")}>
        ← 返回物流追踪
      </Button>
      <Load state={state}>
        {d && (
          <>
            <PageHead
              eyebrow="SHIPMENT DETAIL"
              title={d.waybill || "待补充运单号"}
              description={d.carrier_name}
              actions={
                <>
                  {status(d.state)}
                  {op && !d.waybill && d.state !== "已取消" && (
                    <Button type="primary" onClick={() => setFillWaybill(true)}>
                      补充运单号
                    </Button>
                  )}
                  {op && d.state !== "已取消" && (
                    <>
                      <Button
                        icon={<CloudSyncOutlined aria-hidden="true" />}
                        disabled={d.provider === "manual"}
                        onClick={() =>
                          run(() =>
                            api("/sync-jobs", "POST", {
                              provider: d.provider,
                              kind: "tracks",
                              shipment_ids: [ident],
                            }),
                          )
                        }
                      >
                        同步轨迹
                      </Button>
                    </>
                  )}
                </>
              }
            />
            {d.sync_error && (
              <Alert
                showIcon
                type="error"
                message="最近同步失败"
                description={d.sync_error}
                style={{ marginBottom: 20 }}
              />
            )}
            <div className="milestone-strip">
              {Object.entries(NODES)
                .filter(([n]) => n !== "received")
                .map(([n, label]) => (
                  <div key={n} className={d.actual[n] ? "done" : ""}>
                    <i>
                      {d.actual[n] ? (
                        <CheckCircleOutlined />
                      ) : (
                        <ClockCircleOutlined />
                      )}
                    </i>
                    <b>{label}</b>
                    <small>预计 {bj(d.estimated[n])}</small>
                    <span>实际 {bj(d.actual[n])}</span>
                    {d.locks[n] && <Tag>预计已锁定</Tag>}
                  </div>
                ))}
            </div>
            <div className="detail-grid">
              <Card
                title="物流轨迹"
                extra={
                  op &&
                  d.state !== "已取消" && (
                    <Button
                      size="small"
                      onClick={async () => {
                        try {
                          setPreview(
                            await api(`/shipments/${ident}/reprocess`, "POST", {
                              apply: false,
                            }),
                          );
                        } catch (e) {
                          message.error(errorText(e));
                        }
                      }}
                    >
                      预览规则重算
                    </Button>
                  )
                }
              >
                <Load state={tracks}>
                  {tracks.data?.length ? (
                    <Timeline
                      items={tracks.data.map((t: Row) => ({
                        color: t.node ? "blue" : "gray",
                        children: (
                          <div className="track-content">
                            <span className="muted">
                              {bj(t.time)} · {t.location || "位置未提供"}
                            </span>
                            <p>{t.text}</p>
                            <Space wrap>
                              <Tag>
                                {t.source === "manual"
                                  ? "人工录入"
                                  : PROVIDERS[t.source] || t.source}
                              </Tag>
                              <Tag color={t.node ? "blue" : "orange"}>
                                {t.node ? NODES[t.node] : "待识别"}
                              </Tag>
                              {t.manual_node && (
                                <Tag color="green">人工确认</Tag>
                              )}
                              {t.sub_number && <Tag>子单 {t.sub_number}</Tag>}
                              {op && d.state !== "已取消" && (
                                <Button
                                  size="small"
                                  type="link"
                                  onClick={() => {
                                    setConfirmTrack(t);
                                    setNode(t.node || undefined);
                                    setReason("");
                                  }}
                                >
                                  确认节点
                                </Button>
                              )}
                            </Space>
                          </div>
                        ),
                      }))}
                    />
                  ) : (
                    <Empty description="尚无轨迹，可点击同步轨迹获取最新物流信息" />
                  )}
                </Load>
              </Card>
              <Card title="运输资料">
                <Descriptions
                  column={1}
                  items={[
                    ["承运商", d.carrier_name],
                    ["国家地区", d.service.region || "待补充"],
                    ["物流方式", d.service.mode],
                    ["清关方式", d.service.customs],
                    ["发货仓", d.origin],
                    ["目的仓", d.destination],
                    ["转单号", d.transfer_number || "—"],
                    ["承运商原始状态", d.raw_status || "—"],
                    ["最后成功同步", bj(d.last_sync)],
                    ["最近尝试", bj(d.last_attempt)],
                    ["备注", d.notes || "—"],
                  ].map(([label, children]) => ({
                    key: label,
                    label,
                    children,
                  }))}
                />
              </Card>
            </div>
            <Card title="关联 SKU 订单及数量" style={{ marginTop: 20 }}>
              <Table<Row>
                rowKey="order_id"
                dataSource={d.allocations}
                pagination={false}
                columns={[
                  {
                    title: "系统单号",
                    dataIndex: "number",
                    render: (v, r) => (
                      <a href={"#/orders/" + r.order_id}>{v}</a>
                    ),
                  },
                  { title: "备货单号", dataIndex: "stock_number" },
                  { title: "SKU", dataIndex: "sku" },
                  { title: "数量（件）", dataIndex: "quantity" },
                ]}
                scroll={{ x: 650 }}
              />
            </Card>
            {fillWaybill && (
              <Editor
                kind="shipmentInfo"
                initial={{ ...d, shipment_id: ident }}
                onClose={() => setFillWaybill(false)}
                onSaved={() => {
                  setFillWaybill(false);
                  reload();
                }}
              />
            )}
            <Modal
              width={760}
              open={!!preview}
              title="历史节点重算预览"
              onCancel={() => setPreview(null)}
              okText="确认应用"
              okButtonProps={{ disabled: !preview?.diffs.length }}
              onOk={() =>
                run(async () => {
                  await api(`/shipments/${ident}/reprocess`, "POST", {
                    apply: true,
                    preview_hash: preview?.preview_hash,
                  });
                  setPreview(null);
                })
              }
            >
              <Alert
                type="info"
                message="人工确认的轨迹节点及人工维护的实际时间受保护。"
              />
              <Table<Row>
                size="small"
                rowKey="id"
                dataSource={preview?.diffs || []}
                columns={[
                  { title: "轨迹原文", dataIndex: "text" },
                  {
                    title: "原节点",
                    dataIndex: "before",
                    render: (v) => NODES[v] || "待识别",
                  },
                  {
                    title: "新节点",
                    dataIndex: "after",
                    render: (v) => NODES[v] || "待识别",
                  },
                ]}
              />
            </Modal>
            <Modal
              open={!!confirmTrack}
              title="人工确认轨迹节点"
              onCancel={() => setConfirmTrack(null)}
              onOk={() =>
                run(async () => {
                  await api("/tracks/" + confirmTrack?.id, "PATCH", {
                    node: node || null,
                    reason,
                  });
                  setConfirmTrack(null);
                })
              }
            >
              <p>{confirmTrack?.text}</p>
              <Select
                allowClear
                placeholder="标准节点（清空为待识别）"
                options={nodeOptions}
                value={node}
                onChange={setNode}
                style={{ width: "100%", marginBottom: 16 }}
              />
              <Input.TextArea
                placeholder="填写确认原因"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Modal>
          </>
        )}
      </Load>
    </>
  );
}

function BusinessConfig() {
  const state = useData("/business-config"),
    carriers = useData("/carriers");
  const [form] = Form.useForm();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [parameterForm] = Form.useForm();
  const [parameterEditor, setParameterEditor] = useState<{
    type: "regions" | "modes";
    index?: number;
  } | null>(null);
  const regions = Form.useWatch("regions", { form, preserve: true }) || [];
  const modes = Form.useWatch("modes", { form, preserve: true }) || [];
  const mappings = Form.useWatch("mappings", { form, preserve: true }) || [];
  const [mappingForm] = Form.useForm();
  const [mappingEditor, setMappingEditor] = useState<{ index?: number } | null>(
    null,
  );
  const editMapping = (index?: number) => {
    mappingForm.resetFields();
    mappingForm.setFieldsValue(
      index === undefined
        ? { active: true }
        : form.getFieldValue("mappings")[index],
    );
    setMappingEditor({ index });
  };
  const saveMapping = async () => {
    try {
      const values = await mappingForm.validateFields();
      if (!mappingEditor) return;
      const items = [...(form.getFieldValue("mappings") || [])];
      const index = mappingEditor.index;
      if (
        items.some(
          (item: Row, i: number) =>
            i !== index &&
            item.carrier_id === values.carrier_id &&
            item.source_mode === values.source_mode.trim(),
        )
      ) {
        mappingForm.setFields([
          { name: "source_mode", errors: ["该承运商的服务方式已存在"] },
        ]);
        return;
      }
      const value = {
        ...(index === undefined
          ? { source_field: "service_name" }
          : items[index]),
        ...values,
        source_mode: values.source_mode.trim(),
      };
      if (index === undefined) items.push(value);
      else items[index] = value;
      form.setFieldValue("mappings", items);
      setMappingEditor(null);
    } catch {
      // Field validation messages are shown in the editor.
    }
  };
  const { message } = AntApp.useApp();
  useEffect(() => {
    if (state.data) form.setFieldsValue(state.data);
  }, [state.data]);
  const editParameter = (type: "regions" | "modes", index?: number) => {
    parameterForm.resetFields();
    parameterForm.setFieldsValue({
      type,
      ...(index === undefined
        ? { name: "", active: true }
        : form.getFieldValue(type)[index]),
    });
    setParameterEditor({ type, index });
  };
  const saveParameter = async () => {
    try {
      const values = await parameterForm.validateFields();
      if (!parameterEditor) return;
      const type =
        parameterEditor.index === undefined
          ? values.type
          : parameterEditor.type;
      const items = [...(form.getFieldValue(type) || [])];
      const value = { name: values.name.trim(), active: values.active };
      if (
        items.some(
          (item: Row, index: number) =>
            item.name === value.name && index !== parameterEditor.index,
        )
      ) {
        parameterForm.setFields([
          { name: "name", errors: ["同类型参数值不可重复"] },
        ]);
        return;
      }
      if (parameterEditor.index === undefined) items.push(value);
      else items[parameterEditor.index] = value;
      form.setFieldValue(type, items);
      setParameterEditor(null);
    } catch {
      // Validation errors are displayed beside the relevant field.
    }
  };
  const save = async () => {
    try {
      await form.validateFields();
      const values = form.getFieldsValue(true);
      setSaving(true);
      setError("");
      await api("/business-config", "PUT", {
        ...values,
        revision: state.data.revision,
      });
      message.success("业务配置已保存，新的维护和导入使用此配置");
      state.reload();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };
  return (
    <>
      <PageHead
        eyebrow="BUSINESS CONFIGURATION"
        title="业务配置"
        description="统一维护国家地区、内部运输方式和承运商服务映射。停用后不再用于新增业务，已有运单保留原始快照。"
        actions={
          <Button
            type="primary"
            loading={saving}
            disabled={!state.data}
            onClick={save}
          >
            保存配置
          </Button>
        }
      />
      {error && (
        <Alert
          type="error"
          showIcon
          message="配置未保存"
          description={error}
          style={{ marginBottom: 16 }}
        />
      )}
      <Load state={state}>
        <Form form={form} layout="vertical">
          <Tabs
            items={[
              {
                key: "parameters",
                label: "枚举配置",
                children: (
                  <Card>
                    <Space
                      style={{
                        marginBottom: 16,
                        width: "100%",
                        justifyContent: "space-between",
                      }}
                    >
                      <span>
                        按类型统一维护国家地区和物流方式；修改后请保存配置。停用不影响历史业务。
                      </span>
                      <Button
                        type="primary"
                        onClick={() => editParameter("regions")}
                      >
                        新增参数
                      </Button>
                    </Space>
                    <Table
                      rowKey="key"
                      pagination={false}
                      dataSource={[
                        ...modes.map((item: Row, index: number) => ({
                          ...item,
                          type: "modes",
                          index,
                          key: `modes-${index}`,
                        })),
                        ...regions.map((item: Row, index: number) => ({
                          ...item,
                          type: "regions",
                          index,
                          key: `regions-${index}`,
                        })),
                      ]}
                      columns={[
                        {
                          title: "类型",
                          dataIndex: "type",
                          width: 200,
                          render: (type: string) =>
                            type === "regions" ? "国家地区" : "物流方式",
                          filters: [
                            { text: "国家地区", value: "regions" },
                            { text: "物流方式", value: "modes" },
                          ],
                          onFilter: (value, row) => row.type === value,
                        },
                        { title: "参数值", dataIndex: "name" },
                        {
                          title: "状态",
                          dataIndex: "active",
                          width: 160,
                          render: (active: boolean) => (
                            <Tag color={active ? "green" : "default"}>
                              {active ? "启用" : "停用"}
                            </Tag>
                          ),
                        },
                        {
                          title: "操作",
                          width: 200,
                          render: (_, row) => (
                            <Space>
                              <Button
                                type="link"
                                onClick={() =>
                                  editParameter(
                                    row.type as "regions" | "modes",
                                    row.index,
                                  )
                                }
                              >
                                编辑
                              </Button>
                              <Button
                                type="link"
                                onClick={() => {
                                  const items = [
                                    ...form.getFieldValue(row.type),
                                  ];
                                  items[row.index] = {
                                    ...items[row.index],
                                    active: !row.active,
                                  };
                                  form.setFieldValue(row.type, items);
                                }}
                              >
                                {row.active ? "停用" : "启用"}
                              </Button>
                            </Space>
                          ),
                        },
                      ]}
                    />
                  </Card>
                ),
              },
              {
                key: "mappings",
                label: "承运商服务映射",
                children: (
                  <Card>
                    <Space
                      style={{
                        marginBottom: 16,
                        width: "100%",
                        justifyContent: "space-between",
                      }}
                    >
                      <span>
                        将承运商服务方式统一映射为内部运输方式，按名称精确匹配；修改后请保存配置。
                      </span>
                      <Button type="primary" onClick={() => editMapping()}>
                        新增服务映射
                      </Button>
                    </Space>
                    <Table<Row>
                      rowKey="index"
                      pagination={false}
                      dataSource={mappings.map((item: Row, index: number) => ({
                        ...item,
                        index,
                      }))}
                      columns={[
                        {
                          title: "承运商",
                          dataIndex: "carrier_id",
                          render: (id: number) =>
                            (carriers.data || []).find((c: Row) => c.id === id)
                              ?.name || `承运商 #${id}`,
                        },
                        { title: "承运商服务方式", dataIndex: "source_mode" },
                        { title: "内部运输方式", dataIndex: "internal_mode" },
                        {
                          title: "状态",
                          dataIndex: "active",
                          width: 140,
                          render: (active: boolean) => (
                            <Tag color={active ? "green" : "default"}>
                              {active ? "启用" : "停用"}
                            </Tag>
                          ),
                        },
                        {
                          title: "操作",
                          width: 240,
                          render: (_, row) => (
                            <Space>
                              <Button
                                type="link"
                                onClick={() => editMapping(row.index)}
                              >
                                编辑
                              </Button>
                              <Button
                                type="link"
                                onClick={() => {
                                  const items = [
                                    ...form.getFieldValue("mappings"),
                                  ];
                                  items[row.index] = {
                                    ...items[row.index],
                                    active: !row.active,
                                  };
                                  form.setFieldValue("mappings", items);
                                }}
                              >
                                {row.active ? "停用" : "启用"}
                              </Button>
                              <Button
                                type="link"
                                danger
                                onClick={() =>
                                  form.setFieldValue(
                                    "mappings",
                                    mappings.filter(
                                      (_: Row, index: number) =>
                                        index !== row.index,
                                    ),
                                  )
                                }
                              >
                                移除
                              </Button>
                            </Space>
                          ),
                        },
                      ]}
                    />
                  </Card>
                ),
              },
            ]}
          />
        </Form>
        <Modal
          title={parameterEditor?.index === undefined ? "新增参数" : "编辑参数"}
          open={parameterEditor !== null}
          onCancel={() => setParameterEditor(null)}
          onOk={saveParameter}
          okText="确定"
          cancelText="取消"
          destroyOnClose
        >
          <Form form={parameterForm} layout="vertical">
            <Form.Item name="type" label="类型" rules={[{ required: true }]}>
              <Select
                disabled={parameterEditor?.index !== undefined}
                options={[
                  { value: "regions", label: "国家地区" },
                  { value: "modes", label: "物流方式" },
                ]}
              />
            </Form.Item>
            <Form.Item
              name="name"
              label="参数值"
              rules={[
                { required: true, whitespace: true, message: "请填写参数值" },
              ]}
            >
              <Input maxLength={100} />
            </Form.Item>
            <Form.Item name="active" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Form>
        </Modal>
        <Modal
          title={
            mappingEditor?.index === undefined ? "新增服务映射" : "编辑服务映射"
          }
          open={mappingEditor !== null}
          onCancel={() => setMappingEditor(null)}
          onOk={saveMapping}
          okText="确定"
          cancelText="取消"
          destroyOnClose
        >
          <Form form={mappingForm} layout="vertical">
            <Form.Item
              name="carrier_id"
              label="承运商"
              rules={[{ required: true, message: "请选择承运商" }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={(carriers.data || []).map((c: Row) => ({
                  value: c.id,
                  label: c.name,
                }))}
              />
            </Form.Item>
            <Form.Item
              name="source_mode"
              label="承运商服务方式"
              rules={[
                {
                  required: true,
                  whitespace: true,
                  message: "请填写承运商服务方式",
                },
              ]}
            >
              <Input maxLength={200} placeholder="填写承运商原始服务名称" />
            </Form.Item>
            <Form.Item
              name="internal_mode"
              label="内部运输方式"
              rules={[{ required: true, message: "请选择内部运输方式" }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={modes
                  .filter((v: Row) => v?.active && v?.name)
                  .map((v: Row) => ({ value: v.name, label: v.name }))}
              />
            </Form.Item>
            <Form.Item name="active" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Form>
        </Modal>
      </Load>
    </>
  );
}

function Carriers({ op }: { op: boolean }) {
  const state = useData("/carriers"),
    [editor, setEditor] = useState<Row | null>(null),
    [importing, setImporting] = useState(false);
  const { message, modal } = AntApp.useApp();
  const importFile = async (file: File) => {
    const data = new FormData();
    data.append("file", file);
    setImporting(true);
    try {
      const result = await api("/carriers/import", "POST", data);
      message.success(
        `导入成功：新增${result.created}家，更新${result.updated}家；新增${result.services_added}条时效，更新${result.services_updated}条时效`,
      );
      state.reload();
    } catch (error) {
      modal.error({
        title: "导入未完成",
        content: <pre className="error-pre">{errorText(error)}</pre>,
      });
    } finally {
      setImporting(false);
    }
  };
  return (
    <>
      <PageHead
        eyebrow="CARRIER DIRECTORY"
        title="承运商管理"
        description="选择运输方与清关方式，轻松管理每一段旅程的时效。"
        actions={
          op && (
            <Space wrap>
              <Button
                onClick={async () => {
                  try {
                    await download(
                      "/carriers/import-template",
                      "承运商及清关时效导入模板.xlsx",
                    );
                  } catch (error) {
                    message.error(errorText(error));
                  }
                }}
              >
                下载导入模板
              </Button>
              <Upload
                accept=".xlsx"
                showUploadList={false}
                disabled={importing}
                beforeUpload={(file) => {
                  void importFile(file);
                  return false;
                }}
              >
                <Button loading={importing}>导入承运商及清关时效</Button>
              </Upload>
              <Button
                type="primary"
                icon={<PlusOutlined aria-hidden="true" />}
                onClick={() => setEditor({})}
              >
                新增承运商
              </Button>
            </Space>
          )
        }
      />
      {op && (
        <Alert
          showIcon
          type="info"
          style={{ marginBottom: 16 }}
          message="按承运商编码新增或更新；同一编码可填写多行时效。相同地区、物流方式、清关方式组合更新，未列出的原有时效保留。请先下载模板查看填写说明。"
        />
      )}
      <Load state={state}>
        <div className="carrier-grid">
          {(state.data || []).map((c: Row) => (
            <Card
              key={c.id}
              title={
                <Space>
                  <Avatar
                    shape="square"
                    style={{ background: "#E6F4FB", color: "#247FAF" }}
                    icon={<GlobalOutlined aria-hidden="true" />}
                  />
                  {c.name}
                </Space>
              }
              extra={
                <Tag color={c.active ? "success" : "default"}>
                  {c.active ? "启用" : "停用"}
                </Tag>
              }
            >
              <Descriptions
                column={1}
                size="small"
                items={[
                  { key: "code", label: "承运商编码", children: c.code },
                  {
                    key: "contact",
                    label: "联系人",
                    children: c.contact || "—",
                  },
                  { key: "phone", label: "联系电话", children: c.phone || "—" },
                ]}
              />
              {c.service_upgrade_review?.length > 0 && (
                <Alert
                  type="warning"
                  message="历史重复时效已保留，请核对物流方式和清关方式配置。"
                />
              )}
              <div className="carrier-time-table">
                <Table<Row>
                  size="small"
                  rowKey="name"
                  pagination={false}
                  dataSource={c.services}
                  scroll={{ x: 680 }}
                  columns={[
                    {
                      title: "国家地区",
                      dataIndex: "region",
                      width: 110,
                      render: (v) => v || "待补充",
                    },
                    { title: "物流方式", dataIndex: "mode", width: 120 },
                    { title: "清关方式", dataIndex: "customs", width: 130 },
                    {
                      title: "发出时效（天）",
                      dataIndex: "departure_days",
                      width: 110,
                    },
                    {
                      title: "运输时效（天）",
                      dataIndex: "transit_days",
                      width: 110,
                    },
                    {
                      title: "清关时效（天）",
                      dataIndex: "clearance_days",
                      width: 110,
                    },
                    {
                      title: "派送时效（天）",
                      dataIndex: "delivery_days",
                      width: 110,
                    },
                  ]}
                />
              </div>
              {op && (
                <Button block onClick={() => setEditor(c)}>
                  维护档案与时效
                </Button>
              )}
            </Card>
          ))}
        </div>
        {state.data?.length === 0 && <Empty description="尚无承运商" />}
      </Load>
      {editor && (
        <Editor
          kind="carrier"
          initial={editor}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function Rules({ op }: { op: boolean }) {
  const state = useData("/node-rules"),
    [editor, setEditor] = useState<Row | null>(null);
  return (
    <>
      <PageHead
        eyebrow="MILESTONE RULES"
        title="节点识别配置"
        description="按优先级识别物流原文。规则修改后，先预览再应用历史重算。"
        actions={
          op && (
            <Button
              type="primary"
              icon={<PlusOutlined aria-hidden="true" />}
              onClick={() => setEditor({})}
            >
              新增识别规则
            </Button>
          )
        }
      />
      <Alert
        showIcon
        type="info"
        message="排除词优先阻止误识别；同优先级承运商专属规则优先。人工确认的节点受保护。"
        style={{ marginBottom: 20 }}
      />
      <Card className="table-card">
        <Load state={state}>
          <Table<Row>
            rowKey="id"
            dataSource={state.data || []}
            scroll={{ x: 950 }}
            columns={[
              { title: "规则名称", dataIndex: "name" },
              {
                title: "目标节点",
                dataIndex: "node",
                render: (v) => <Tag color="blue">{NODES[v]}</Tag>,
              },
              { title: "匹配文本", dataIndex: "pattern" },
              { title: "排除文本", dataIndex: "exclude", ellipsis: true },
              {
                title: "模式",
                dataIndex: "regex",
                render: (v) => (v ? "受限正则" : "关键词"),
              },
              {
                title: "优先级",
                dataIndex: "priority",
                sorter: (a, b) => b.priority - a.priority,
              },
              {
                title: "状态",
                dataIndex: "active",
                render: (v) => (
                  <Tag color={v ? "success" : "default"}>
                    {v ? "启用" : "停用"}
                  </Tag>
                ),
              },
              {
                title: "操作",
                render: (_, r) =>
                  op ? (
                    <Button type="link" onClick={() => setEditor(r)}>
                      编辑与测试
                    </Button>
                  ) : (
                    "只读"
                  ),
              },
            ]}
          />
        </Load>
      </Card>
      {editor && (
        <Editor
          kind="rule"
          initial={editor}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function Integrations() {
  const [acknowledge, setAcknowledge] = useState<Row | null>(null),
    [ackReason, setAckReason] = useState("");
  const state = useData("/integrations"),
    jobs = useData("/sync-jobs"),
    raw = useData("/raw-records"),
    matches = useData("/waybill-matches");
  const [payload, setPayload] = useState(""),
    [rawEdit, setRawEdit] = useState<Row | null>(null),
    [match, setMatch] = useState<Row | null>(null),
    [importing, setImporting] = useState(false);
  const { message } = AntApp.useApp();
  const reload = () => {
    state.reload();
    jobs.reload();
    raw.reload();
    matches.reload();
  };
  useEffect(() => {
    const timer = window.setInterval(() => {
      jobs.reload();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [jobs.reload]);
  const sync = async (provider: string, kind: string) => {
    try {
      const r = await api("/sync-jobs", "POST", {
        provider,
        kind,
        shipment_ids: [],
      });
      message.success("任务 #" + r.id + " 已排队，由后台worker执行");
      jobs.reload();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <>
      <PageHead
        eyebrow="CONNECTED OPERATIONS"
        title="数据同步中心"
        description="统一查看接口配置、同步任务和待处理资料，失败不会覆盖上次成功结果。"
        actions={
          <Button icon={<ReloadOutlined aria-hidden="true" />} onClick={reload}>
            刷新状态
          </Button>
        }
      />
      <Load state={state}>
        {state.data && (
          <>
            <Alert
              style={{ marginBottom: 20 }}
              showIcon
              type={
                state.data.worker_heartbeat &&
                Date.now() - Date.parse(state.data.worker_heartbeat) < 180000
                  ? "success"
                  : "warning"
              }
              message={
                state.data.worker_heartbeat
                  ? "后台任务最后心跳：" + bj(state.data.worker_heartbeat)
                  : "尚未检测到后台任务，请单独启动 worker；排队任务需要 worker 执行。"
              }
            />
            <div className="integration-grid">
              {state.data.providers.map((p: Row) => (
                <Card
                  key={p.provider}
                  title={
                    <Space>
                      <CloudSyncOutlined />
                      {PROVIDERS[p.provider]}
                    </Space>
                  }
                  extra={
                    <Tag color={p.configured ? "success" : "orange"}>
                      {p.configured ? "已配置" : "待配置"}
                    </Tag>
                  }
                >
                  <p className="muted">
                    {p.provider === "lingxing"
                      ? state.data.lingxing_note
                      : "只读查询运单列表和物流轨迹，不创建或修改第三方运单。"}
                  </p>
                  <div className="env-labels">
                    {p.required.map((v: string) => (
                      <code key={v}>{v}</code>
                    ))}
                  </div>
                  <Space wrap>
                    <Button
                      icon={<CloudSyncOutlined aria-hidden="true" />}
                      onClick={() =>
                        sync(
                          p.provider,
                          p.provider === "lingxing" ? "orders" : "waybills",
                        )
                      }
                    >
                      {p.provider === "lingxing"
                        ? "同步备货单"
                        : "同步运单列表"}
                    </Button>
                    {p.provider !== "lingxing" && (
                      <Button onClick={() => sync(p.provider, "tracks")}>
                        同步全部轨迹
                      </Button>
                    )}
                  </Space>
                </Card>
              ))}
            </div>
          </>
        )}
      </Load>
      <Card style={{ marginTop: 24 }}>
        <Tabs
          items={[
            {
              key: "jobs",
              label: "同步任务",
              children: (
                <Load state={jobs}>
                  <Table<Row>
                    rowKey="id"
                    dataSource={jobs.data || []}
                    scroll={{ x: 850 }}
                    columns={[
                      {
                        title: "任务",
                        dataIndex: "id",
                        render: (v) => "#" + v,
                      },
                      {
                        title: "提供方",
                        dataIndex: "provider",
                        render: (v) => PROVIDERS[v],
                      },
                      {
                        title: "类型",
                        dataIndex: "kind",
                        render: (v) =>
                          ({
                            orders: "备货计划",
                            waybills: "运单列表",
                            tracks: "物流轨迹",
                          })[v as string],
                      },
                      {
                        title: "状态",
                        dataIndex: "status",
                        render: (v) => (
                          <Tag
                            color={
                              v === "succeeded"
                                ? "success"
                                : v === "failed"
                                  ? "error"
                                  : v === "partial"
                                    ? "warning"
                                    : "processing"
                            }
                          >
                            {
                              {
                                queued: "排队中",
                                running: "执行中",
                                succeeded: "成功",
                                partial: "部分失败",
                                failed: "失败",
                              }[v as string]
                            }
                          </Tag>
                        ),
                      },
                      {
                        title: "结果",
                        render: (_, r) =>
                          r.error ||
                          r.result?.shipments
                            ?.filter((s: Row) => !s.ok)
                            .map((s: Row) => s.message)
                            .join("；") ||
                          (r.result?.records !== undefined
                            ? `${r.result.records} 条记录`
                            : "—"),
                      },
                      {
                        title: "更新时间",
                        dataIndex: "updated_at",
                        render: bj,
                      },
                    ]}
                  />
                </Load>
              ),
            },
            {
              key: "raw",
              label: "待补全 / 待确认",
              children: (
                <>
                  <Button
                    style={{ marginBottom: 16 }}
                    onClick={() => {
                      setPayload(
                        '{\n  "stock_number": "",\n  "origin": "",\n  "destination": "",\n  "items": []\n}',
                      );
                      setRawEdit({});
                    }}
                  >
                    导入ERP标准数据
                  </Button>
                  <Load state={raw}>
                    <Table<Row>
                      rowKey="id"
                      dataSource={raw.data || []}
                      columns={[
                        { title: "备货单号", dataIndex: "external_id" },
                        {
                          title: "处理状态",
                          dataIndex: "status",
                          render: (v) => (
                            <Tag
                              color={v === "pending" ? "warning" : "success"}
                            >
                              {v === "pending"
                                ? "待处理"
                                : v === "acknowledged"
                                  ? "已人工确认"
                                  : "已同步"}
                            </Tag>
                          ),
                        },
                        {
                          title: "问题",
                          dataIndex: "issues",
                          render: (issues) =>
                            issues.map((i: Row) => i.reason).join("；") || "无",
                        },
                        {
                          title: "最后同步",
                          dataIndex: "synced_at",
                          render: bj,
                        },
                        {
                          title: "操作",
                          render: (_, r) => (
                            <Space>
                              <Button
                                type="link"
                                onClick={async () => {
                                  try {
                                    const detail = await api(
                                      "/raw-records/" + r.id,
                                    );
                                    setPayload(
                                      JSON.stringify(detail.response, null, 2),
                                    );
                                    setRawEdit(r);
                                  } catch (e) {
                                    message.error(errorText(e));
                                  }
                                }}
                              >
                                查看与补全
                              </Button>
                              {r.status === "pending" && (
                                <Button
                                  type="link"
                                  onClick={() => {
                                    setAcknowledge(r);
                                    setAckReason("");
                                  }}
                                >
                                  保留当前数据
                                </Button>
                              )}
                            </Space>
                          ),
                        },
                      ]}
                    />
                  </Load>
                </>
              ),
            },
            {
              key: "matches",
              label: "运单待关联",
              children: (
                <>
                  <Alert
                    style={{ marginBottom: 16 }}
                    type="info"
                    showIcon
                    message="匹配候选仅作提示。确认订单、运输方和清关方式后创建运输关联，不依据单号外观猜测。"
                  />
                  <Load state={matches}>
                    <Table<Row>
                      rowKey="id"
                      dataSource={matches.data || []}
                      scroll={{ x: 850 }}
                      columns={[
                        { title: "运单号", dataIndex: "waybill" },
                        {
                          title: "服务方式映射",
                          render: (_, r) =>
                            r.service_matches?.length
                              ? r.service_matches
                                  .map(
                                    (m: Row) =>
                                      `${m.carrier_name}：${m.source_mode} → ${m.internal_mode}`,
                                  )
                                  .join("；")
                              : "未匹配，可人工选择服务",
                        },
                        {
                          title: "提供方",
                          dataIndex: "provider",
                          render: (v) => PROVIDERS[v],
                        },
                        {
                          title: "备货单号",
                          dataIndex: "stock_number",
                          render: (v) => v || "需人工确认",
                        },
                        {
                          title: "SKU",
                          dataIndex: "sku",
                          render: (v) => v || "需人工确认",
                        },
                        {
                          title: "商品数量",
                          dataIndex: "quantity",
                          render: (v) => (v == null ? "待人工填写" : `${v}件`),
                        },
                        {
                          title: "客户参考号一",
                          render: (_, r) => r.reference?.customernumber1 || "—",
                        },
                        {
                          title: "客户参考号二",
                          render: (_, r) => r.reference?.customernumber2 || "—",
                        },
                        {
                          title: "客户单号",
                          render: (_, r) =>
                            r.reference?.client_reference || "—",
                        },
                        {
                          title: "货品名称",
                          render: (_, r) => r.reference?.totalname || "—",
                        },
                        {
                          title: "状态",
                          dataIndex: "status",
                          render: (v) => (
                            <Tag>
                              {v === "confirmed"
                                ? "已关联"
                                : v === "candidate"
                                  ? "存在候选"
                                  : "待关联"}
                            </Tag>
                          ),
                        },
                        {
                          title: "操作",
                          render: (_, r) =>
                            r.status === "confirmed" ? (
                              <a href={"#/shipments/" + r.shipment_id}>
                                查看运单
                              </a>
                            ) : (
                              <Button type="link" onClick={() => setMatch(r)}>
                                确认关联
                              </Button>
                            ),
                        },
                      ]}
                    />
                  </Load>
                </>
              ),
            },
          ]}
        />
      </Card>
      <Modal
        width={820}
        open={!!rawEdit}
        title={rawEdit?.id ? "补全备货单资料" : "导入标准备货单资料"}
        onCancel={() => setRawEdit(null)}
        confirmLoading={importing}
        onOk={async () => {
          setImporting(true);
          try {
            const stock = JSON.parse(payload);
            await api(
              rawEdit?.id
                ? `/raw-records/${rawEdit.id}/resolve`
                : "/raw-records/import",
              "POST",
              { stock },
            );
            message.success("资料已处理，请检查待处理列表");
            setRawEdit(null);
            reload();
          } catch (e) {
            message.error(errorText(e));
          } finally {
            setImporting(false);
          }
        }}
      >
        <Alert
          type="info"
          message="每个items条目使用订单字段：sku、name、quantity、origin、destination。相同SKU自动合并；原始数据及人工修正保留。"
        />
        <Input.TextArea
          style={{ marginTop: 16, fontFamily: "monospace" }}
          rows={18}
          value={payload}
          onChange={(e) => setPayload(e.target.value)}
          aria-label="备货单JSON资料"
        />
      </Modal>
      {match && (
        <Editor
          kind="match"
          initial={match}
          onClose={() => setMatch(null)}
          onSaved={() => {
            setMatch(null);
            reload();
          }}
        />
      )}
      <Modal
        open={!!acknowledge}
        title="确认异常并保留当前业务数据"
        onCancel={() => setAcknowledge(null)}
        onOk={async () => {
          try {
            await api(`/raw-records/${acknowledge?.id}/acknowledge`, "POST", {
              reason: ackReason,
            });
            setAcknowledge(null);
            reload();
            message.success("处理决定已记录；上游发生新变化时重新提示");
          } catch (e) {
            message.error(errorText(e));
          }
        }}
      >
        <Alert
          type="warning"
          message="此操作不撤销或修改订单、运输。请先核实撤销、数量变更或人工修正冲突的业务处理结果。"
        />
        <Input.TextArea
          style={{ marginTop: 16 }}
          value={ackReason}
          onChange={(e) => setAckReason(e.target.value)}
          placeholder="填写处理依据和保留原因"
        />
      </Modal>
    </>
  );
}

function Finance() {
  const state = useData("/expenses");
  return (
    <>
      <PageHead
        eyebrow="FINANCE OVERVIEW"
        title="财务管理"
        description="首期仅提供费用字段展示，不包含费用录入、付款或分摊操作。"
      />
      <Load state={state}>
        {state.data && (
          <Card>
            <Alert
              showIcon
              type="info"
              message={state.data.note}
              style={{ marginBottom: 24 }}
            />
            <Table<Row>
              scroll={{ x: 1000 }}
              dataSource={[]}
              columns={state.data.fields.map((f: string) => ({
                title: f,
                key: f,
              }))}
              locale={{ emptyText: <Empty description="尚未接入费用数据" /> }}
            />
          </Card>
        )}
      </Load>
    </>
  );
}

function Settings({ user }: { user: Row }) {
  const state = useData("/settings"),
    [lead, setLead] = useState<number | null>(0);
  const { message } = AntApp.useApp();
  useEffect(() => {
    if (state.data) setLead(state.data.overdue_days);
  }, [state.data]);
  return (
    <>
      <PageHead
        eyebrow="SYSTEM SETTINGS"
        title="系统设置"
        description="管理内部访问权限、飞书账号绑定及预警提醒规则。"
      />
      <Tabs
        items={[
          {
            key: "alerts",
            label: "超时预警配置",
            children: (
              <Card title="关键节点超时预警">
                <p className="muted">
                  对发出、到港 /
                  到站、清关、到仓当前节点生效；仅当当前时间大于预计完成时间加宽限天数时标为超时，刚好相等不算超时。
                </p>
                <Space>
                  <InputNumber
                    aria-label="超时宽限天数"
                    min={0}
                    max={720}
                    value={lead}
                    onChange={setLead}
                    disabled={user.role !== "admin"}
                  />
                  <span>天（0–720，可填小数）</span>
                  {user.role === "admin" && (
                    <Button
                      type="primary"
                      onClick={async () => {
                        try {
                          await api("/settings", "PUT", { overdue_days: lead });
                          message.success("超时预警配置已保存");
                        } catch (e) {
                          message.error(errorText(e));
                        }
                      }}
                    >
                      保存配置
                    </Button>
                  )}
                </Space>
                <p className="muted">
                  仅站内提醒；缺少预计时间的运单单独提示。
                </p>
              </Card>
            ),
          },
          ...(user.role === "admin"
            ? [
                {
                  key: "users",
                  label: "内部账号与飞书绑定",
                  children: <Users />,
                },
                { key: "audits", label: "操作日志", children: <Audits /> },
              ]
            : []),
        ]}
      />
    </>
  );
}
function Users() {
  const state = useData("/users"),
    [editor, setEditor] = useState<Row | null>(null),
    [binding, setBinding] = useState<Row | null>(null),
    [fid, setFid] = useState("");
  const { message } = AntApp.useApp();
  return (
    <Card
      title="内部账号"
      extra={
        <Button
          type="primary"
          icon={<PlusOutlined aria-hidden="true" />}
          onClick={() => setEditor({})}
        >
          新增账号
        </Button>
      }
    >
      <Load state={state}>
        <Table<Row>
          rowKey="id"
          dataSource={state.data || []}
          scroll={{ x: 800 }}
          columns={[
            { title: "姓名", dataIndex: "name" },
            { title: "账号", dataIndex: "username" },
            { title: "角色", dataIndex: "role", render: (v) => ROLES[v] },
            {
              title: "飞书Open ID",
              dataIndex: "feishu_id",
              render: (v) => v || "未绑定",
            },
            {
              title: "状态",
              dataIndex: "active",
              render: (v, r) => (
                <Switch
                  checked={v}
                  checkedChildren="启用"
                  unCheckedChildren="停用"
                  onChange={async (active) => {
                    try {
                      await api("/users/" + r.id, "PATCH", { active });
                      state.reload();
                    } catch (e) {
                      message.error(errorText(e));
                    }
                  }}
                />
              ),
            },
            {
              title: "操作",
              render: (_, r) => (
                <Button
                  type="link"
                  onClick={() => {
                    setBinding(r);
                    setFid(r.feishu_id || "");
                  }}
                >
                  绑定飞书
                </Button>
              ),
            },
          ]}
        />
      </Load>
      {editor && (
        <Editor
          kind="user"
          initial={editor}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            state.reload();
          }}
        />
      )}
      <Modal
        open={!!binding}
        title="绑定内部账号与飞书身份"
        onCancel={() => setBinding(null)}
        onOk={async () => {
          try {
            await api("/users/" + binding?.id, "PATCH", {
              feishu_id: fid || null,
            });
            setBinding(null);
            state.reload();
          } catch (e) {
            message.error(errorText(e));
          }
        }}
      >
        <p>填写当前飞书应用下此用户的 Open ID；留空解除绑定。</p>
        <Input
          aria-label="飞书Open ID"
          value={fid}
          onChange={(e) => setFid(e.target.value)}
        />
      </Modal>
    </Card>
  );
}
function Audits() {
  const state = useData("/audit-logs");
  return (
    <Card title="最近300条操作记录">
      <Load state={state}>
        <Table<Row>
          rowKey="id"
          dataSource={state.data || []}
          scroll={{ x: 900 }}
          columns={[
            { title: "时间", dataIndex: "created_at", render: bj, width: 190 },
            { title: "操作人", dataIndex: "user", width: 110 },
            { title: "操作", dataIndex: "action" },
            { title: "对象", dataIndex: "entity" },
          ]}
          expandable={{
            expandedRowRender: (r) => (
              <pre>
                {JSON.stringify({ before: r.before, after: r.after }, null, 2)}
              </pre>
            ),
          }}
        />
      </Load>
    </Card>
  );
}

function Editor({
  kind,
  initial,
  onClose,
  onSaved,
}: {
  kind: string;
  initial: Row;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form] = Form.useForm(),
    [error, setError] = useState(""),
    [saving, setSaving] = useState(false),
    [testText, setTestText] = useState(""),
    [testResult, setTestResult] = useState("");
  const carriers = useData("/carriers"),
    orders = useData("/orders"),
    shipments = useData("/shipments"),
    businessConfig = useData("/business-config");
  const carrierId = Form.useWatch("carrier_id", form);
  const chosenOrders: number[] = Form.useWatch("order_ids", form) || [];
  const quantityValues = Form.useWatch("allocation_quantities", form) || {};
  const existingShipment = Form.useWatch("existing_shipment_id", form);
  const selectedCarrier = carriers.data?.find((c: Row) => c.id === carrierId);
  const mappedCarriers = [
    ...new Set((initial.service_matches || []).map((m: Row) => m.carrier_id)),
  ];
  const mappedNames = [
    ...new Set(
      (initial.service_matches || []).flatMap(
        (m: Row) => m.service_names || [],
      ),
    ),
  ];
  const orderKeys = [
    "stock_number",
    "sku",
    "name",
    "quantity",
    "origin",
    "destination",
    "inbound_number",
    "platform",
    "owner",
    "notes",
    "box_count",
    "weight",
    "length",
    "width",
    "height",
  ];
  const defaults: Row = {
    shipmentInfo: {
      waybill: initial.waybill,
      sub_numbers: initial.sub_numbers,
      notes: initial.notes,
    },
    order: { platform: "", box_count: 0 },
    shipment: {
      planned_handover: new Date(Date.now() + 8 * 3600000)
        .toISOString()
        .slice(0, 16),
      order_ids: initial.order_id ? [initial.order_id] : [],
      sub_numbers: [],
    },
    match: {
      waybill: initial.waybill,
      carrier_id: mappedCarriers.length === 1 ? mappedCarriers[0] : undefined,
      service_name:
        mappedNames.length === 1 && mappedCarriers.length === 1
          ? mappedNames[0]
          : undefined,
      planned_handover: new Date(Date.now() + 8 * 3600000)
        .toISOString()
        .slice(0, 16),
      order_ids:
        initial.candidate_order_ids?.length === 1
          ? initial.candidate_order_ids
          : [],
      sub_numbers: [],
    },
    carrier: { active: true, provider: "manual", services: [] },
    rule: { active: true, priority: 100, regex: false, exclude: "预计|计划" },
    track: {
      time: new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16),
    },
    milestone: { kind: "estimated", locked: true },
    user: { role: "operator" },
  };
  const cleanInitial =
    kind === "order"
      ? Object.fromEntries(
          orderKeys
            .filter((k) => initial[k] !== undefined)
            .map((k) => [k, initial[k]]),
        )
      : kind === "carrier"
        ? Object.fromEntries(
            [
              "code",
              "name",
              "provider",
              "contact",
              "phone",
              "notes",
              "active",
              "services",
            ]
              .filter((k) => initial[k] !== undefined)
              .map((k) => [
                k,
                k === "services"
                  ? initial[k].map((v: Row) =>
                      Object.fromEntries(
                        Object.entries(v).filter(
                          ([key]) => !["origin", "destination"].includes(key),
                        ),
                      ),
                    )
                  : initial[k],
              ]),
          )
        : kind === "rule"
          ? Object.fromEntries(
              [
                "name",
                "carrier_id",
                "node",
                "pattern",
                "exclude",
                "regex",
                "priority",
                "active",
              ]
                .filter((k) => initial[k] !== undefined)
                .map((k) => [k, initial[k]]),
            )
          : {};
  const titles: Row = {
    shipmentInfo: "维护运单资料",
    order: initial.id ? "编辑SKU订单" : "新建SKU订单",
    shipment: "关联运单",
    match: "确认运单关联",
    carrier: "维护承运商",
    rule: "节点识别规则",
    track: "录入物流轨迹",
    milestone: "调整运输节点",
    user: "新增内部账号",
  };
  const save = async () => {
    try {
      const d = await form.validateFields();
      if (kind === "carrier") d.provider = initial.provider || "manual";
      setSaving(true);
      setError("");
      if (["shipment", "match"].includes(kind)) {
        d.allocations = d.order_ids.map((order_id: number) => ({
          order_id,
          quantity: d.allocation_quantities[String(order_id)],
        }));
        delete d.order_ids;
        delete d.allocation_quantities;
        delete d.existing_shipment_id;
        d.planned_handover += ":00+08:00";
        d.sub_numbers = (d.sub_numbers || []).map((v: string) => v.trim());
      }
      if (kind === "track") {
        d.time += ":00+08:00";
        d.location = d.location || "";
        d.sub_number = d.sub_number || "";
      }
      if (kind === "milestone") {
        d.time = d.time ? d.time + ":00+08:00" : null;
      }
      const url =
        kind === "shipmentInfo"
          ? `/shipments/${initial.shipment_id}`
          : kind === "order"
            ? "/orders" + (initial.id ? "/" + initial.id : "")
            : kind === "carrier"
              ? "/carriers" + (initial.id ? "/" + initial.id : "")
              : kind === "rule"
                ? "/node-rules" + (initial.id ? "/" + initial.id : "")
                : kind === "shipment"
                  ? "/shipments"
                  : kind === "match"
                    ? "/waybill-matches/" + initial.id + "/confirm"
                    : kind === "user"
                      ? "/users"
                      : `/shipments/${initial.shipment_id}/${kind === "track" ? "tracks" : "milestones"}`;
      const method = ["milestone", "shipmentInfo"].includes(kind)
        ? "PATCH"
        : initial.id && ["order", "carrier", "rule"].includes(kind)
          ? "PUT"
          : "POST";
      if (kind === "shipment" && existingShipment) {
        await api(`/shipments/${existingShipment}/allocations`, "POST", {
          allocations: d.allocations,
        });
      } else {
        await api(url, method, d);
      }
      onSaved();
    } catch (e) {
      if (e instanceof Error) setError(e.message);
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal
      width={kind === "carrier" ? 900 : 760}
      title={titles[kind]}
      open
      onCancel={onClose}
      onOk={save}
      okText="保存"
      cancelText="取消"
      confirmLoading={saving}
      destroyOnClose
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ ...defaults[kind], ...cleanInitial }}
      >
        <div className="editor-content">
          {error && (
            <Alert
              type="error"
              showIcon
              message="保存未成功"
              description={<pre className="error-pre">{error}</pre>}
              style={{ marginBottom: 20 }}
            />
          )}
          {kind === "order" && (
            <>
              <Alert
                type="info"
                message="录入备货商品需求，承运商下单后可分批关联运单。箱数和尺寸仅作资料记录。"
                style={{ marginBottom: 20 }}
              />
              <div className="form-grid">
                <Field name="stock_number" label="备货单号" required />
                <Field name="sku" label="SKU" required />
                <Field name="name" label="品名" required />
                <Field name="quantity" label="数量（件）" required>
                  <InputNumber
                    min={1}
                    precision={0}
                    style={{ width: "100%" }}
                  />
                </Field>
                <Field name="origin" label="发货仓" required />
                <Field name="destination" label="目的仓" required />
                <Field name="inbound_number" label="入库单号" />
                <Field name="platform" label="平台">
                  <Select
                    allowClear
                    options={opts(["Amazon", "TikTok", "Shopify", "美多客"])}
                  />
                </Field>
                <Field name="owner" label="负责人" />
                <Field name="box_count" label="箱数（资料）">
                  <InputNumber
                    min={0}
                    precision={0}
                    style={{ width: "100%" }}
                  />
                </Field>
                <Field name="weight" label="总毛重（kg）">
                  <InputNumber min={0.001} style={{ width: "100%" }} />
                </Field>
                {["length", "width", "height"].map((k, i) => (
                  <Field
                    key={k}
                    name={k}
                    label={["长（cm）", "宽（cm）", "高（cm）"][i]}
                  >
                    <InputNumber min={0.01} style={{ width: "100%" }} />
                  </Field>
                ))}
              </div>
              <Field name="notes" label="备注">
                <Input.TextArea rows={2} />
              </Field>
            </>
          )}
          {["shipment", "match"].includes(kind) && (
            <>
              <Alert
                type="info"
                message={
                  kind === "match"
                    ? "核对备货单、SKU及本票运输数量后确认。承运商未提供商品数量时，请人工填写，不自动拆分备货数量。"
                    : "请先在承运商下单，取得运单号及实际数量后再关联。支持分批运输和多商品合运。"
                }
                style={{ marginBottom: 20 }}
              />
              {kind === "shipment" && (
                <Field name="existing_shipment_id" label="关联已有运单（可选）">
                  <Select
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    placeholder="留空则录入已取得的运单号"
                    options={(shipments.data || [])
                      .filter((s: Row) => s.state !== "已取消" && !!s.waybill)
                      .map((s: Row) => ({
                        value: s.id,
                        label: `${s.waybill || "待补充运单号"} · ${s.carrier_name}`,
                      }))}
                    onChange={(id) => {
                      const s = shipments.data?.find((v: Row) => v.id === id);
                      if (s)
                        form.setFieldsValue({
                          carrier_id: s.carrier_id,
                          service_name: s.service.name,
                          waybill: s.waybill,
                          planned_handover: new Date(
                            new Date(s.planned_handover).getTime() +
                              8 * 3600000,
                          )
                            .toISOString()
                            .slice(0, 16),
                          order_ids: chosenOrders.filter(
                            (orderId) => !s.order_ids.includes(orderId),
                          ),
                        });
                      else form.setFieldsValue({ waybill: undefined });
                    }}
                  />
                </Field>
              )}
              <div className="form-grid">
                <Field name="carrier_id" label="承运商" required>
                  <Select
                    disabled={!!existingShipment}
                    options={(carriers.data || [])
                      .filter(
                        (c: Row) =>
                          c.active &&
                          (kind !== "match" || c.provider === initial.provider),
                      )
                      .map((c: Row) => ({ value: c.id, label: c.name }))}
                    onChange={() =>
                      form.setFieldValue("service_name", undefined)
                    }
                  />
                </Field>
                <Field
                  name="service_name"
                  label="国家地区、物流方式与清关方式"
                  required
                >
                  <Select
                    disabled={!!existingShipment}
                    options={(selectedCarrier?.services || []).map(
                      (s: Row) => ({
                        value: s.name,
                        label: [s.region, s.mode, s.customs]
                          .filter(Boolean)
                          .join(" · "),
                      }),
                    )}
                  />
                </Field>
                <Field
                  name="waybill"
                  label={
                    selectedCarrier?.provider === "huoxing"
                      ? "火星系统运单号"
                      : "运单号"
                  }
                  required
                >
                  <Input disabled={kind === "match" || !!existingShipment} />
                </Field>
                <Field
                  name="planned_handover"
                  label="计划交货时间（北京时间）"
                  required
                >
                  <Input type="datetime-local" disabled={!!existingShipment} />
                </Field>
              </div>
              <Field name="order_ids" label="关联订单" required>
                <Select
                  mode="multiple"
                  showSearch
                  optionFilterProp="label"
                  placeholder="选择仍有待关联数量的商品"
                  options={(orders.data || [])
                    .filter(
                      (o: Row) =>
                        o.unallocated > 0 &&
                        o.state !== "已取消" &&
                        !o.legacy_conflict &&
                        (!existingShipment ||
                          !o.shipment_ids.includes(existingShipment)) &&
                        (kind !== "match" ||
                          !initial.stock_number ||
                          !initial.sku ||
                          (o.stock_number === initial.stock_number &&
                            o.sku === initial.sku)),
                    )
                    .map((o: Row) => ({
                      value: o.id,
                      label: `${o.number} · ${o.stock_number} · ${o.sku} · 待关联 ${o.unallocated} / 备货 ${o.quantity} 件`,
                    }))}
                />
              </Field>
              {chosenOrders.map((id) => {
                const o = orders.data?.find((row: Row) => row.id === id);
                if (!o) return null;
                return (
                  <Card
                    key={id}
                    size="small"
                    style={{ marginBottom: 12 }}
                    title={`${o.stock_number} / ${o.sku}`}
                  >
                    <p>
                      备货 {o.quantity} 件 · 已关联 {o.allocated} 件 · 待关联{" "}
                      {o.unallocated} 件
                    </p>
                    <Form.Item
                      name={["allocation_quantities", String(id)]}
                      label="本次运输数量（件）"
                      preserve={false}
                      initialValue={
                        kind === "match"
                          ? chosenOrders.length === 1
                            ? initial.quantity
                            : undefined
                          : o.unallocated
                      }
                      rules={[
                        {
                          required: true,
                          message: "请填写本票商品的实际运输数量",
                        },
                        {
                          type: "integer",
                          min: 1,
                          max: o.unallocated,
                          message: `请输入1至${o.unallocated}之间的整数`,
                        },
                      ]}
                    >
                      <InputNumber
                        min={1}
                        max={o.unallocated}
                        precision={0}
                        style={{ width: "100%" }}
                      />
                    </Form.Item>
                    <span className="muted">
                      确认后该商品待关联{" "}
                      {Math.max(
                        0,
                        o.unallocated - (quantityValues[String(id)] || 0),
                      )}{" "}
                      件
                    </span>
                  </Card>
                );
              })}
              {chosenOrders.length > 0 && (
                <p>
                  本次合计关联{" "}
                  {num(
                    chosenOrders.reduce(
                      (total, id) => total + (quantityValues[String(id)] || 0),
                      0,
                    ),
                  )}{" "}
                  件
                </p>
              )}
              <Field name="sub_numbers" label="事先登记的子单号（回车确认）">
                <Select
                  mode="tags"
                  tokenSeparators={[",", "，"]}
                  open={false}
                />
              </Field>
              <Field name="notes" label="备注" />
              {kind === "match" && (
                <Field name="reason" label="人工匹配确认说明" required />
              )}
            </>
          )}
          {kind === "carrier" && (
            <>
              <div className="form-grid">
                <Field name="code" label="承运商编码" required />
                <Field name="name" label="名称" required />
                <Field name="contact" label="联系人" />
                <Field name="phone" label="联系电话" />
                <Form.Item
                  name="active"
                  label="启用状态"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </div>
              <Field name="notes" label="备注" />
              <Form.List name="services">
                {(fields, { add, remove }) => (
                  <>
                    <h4>国家地区、物流方式与清关方式时效（自然天）</h4>
                    {fields.map((f) => (
                      <div className="service-editor" key={f.key}>
                        <div className="form-grid three">
                          <Field
                            name={[f.name, "region"]}
                            label="国家地区"
                            required
                          >
                            <Select
                              showSearch
                              optionFilterProp="label"
                              placeholder="请选择国家地区"
                              options={configOptions(
                                businessConfig.data,
                                "regions",
                              )}
                            />
                          </Field>
                          <Field
                            name={[f.name, "mode"]}
                            label="物流方式"
                            required
                          >
                            <Select
                              showSearch
                              optionFilterProp="label"
                              options={configOptions(
                                businessConfig.data,
                                "modes",
                              )}
                            />
                          </Field>
                          <Field
                            name={[f.name, "carrier_service"]}
                            label="承运商服务方式（可选）"
                          >
                            <Input
                              placeholder="已配置映射的原始服务名称"
                              maxLength={200}
                              onChange={(e) => {
                                const mapping =
                                  businessConfig.data?.mappings.find(
                                    (m: Row) =>
                                      m.active &&
                                      m.carrier_id === initial.id &&
                                      m.source_mode === e.target.value.trim(),
                                  );
                                if (mapping)
                                  form.setFieldValue(
                                    ["services", f.name, "mode"],
                                    mapping.internal_mode,
                                  );
                              }}
                            />
                          </Field>
                          <Field
                            name={[f.name, "customs"]}
                            label="清关方式"
                            required
                          />
                          {[
                            "departure_days",
                            "transit_days",
                            "clearance_days",
                            "delivery_days",
                          ].map((k, i) => (
                            <Field
                              key={k}
                              name={[f.name, k]}
                              label={
                                [
                                  "发出时效（天）",
                                  "运输时效（天）",
                                  "清关时效（天）",
                                  "派送时效（天）",
                                ][i]
                              }
                              required
                            >
                              <InputNumber
                                min={0.1}
                                style={{ width: "100%" }}
                              />
                            </Field>
                          ))}
                        </div>
                        <Button
                          danger
                          type="text"
                          onClick={() => remove(f.name)}
                        >
                          删除服务
                        </Button>
                      </div>
                    ))}
                    <Button
                      type="dashed"
                      block
                      onClick={() =>
                        add({
                          region: configOptions(
                            businessConfig.data,
                            "regions",
                          )[0]?.value,
                          mode: configOptions(businessConfig.data, "modes")[0]
                            ?.value,
                          customs: "双清包税",
                          departure_days: 1,
                          transit_days: 15,
                          clearance_days: 2,
                          delivery_days: 3,
                        })
                      }
                    >
                      ＋ 添加清关时效
                    </Button>
                  </>
                )}
              </Form.List>
            </>
          )}
          {kind === "rule" && (
            <>
              <div className="form-grid">
                <Field name="name" label="规则名称" required />
                <Field name="node" label="目标节点" required>
                  <Select options={nodeOptions} />
                </Field>
                <Field name="carrier_id" label="适用承运商">
                  <Select
                    allowClear
                    placeholder="留空为通用规则"
                    options={(carriers.data || []).map((c: Row) => ({
                      value: c.id,
                      label: c.name,
                    }))}
                  />
                </Field>
                <Field name="priority" label="优先级" required>
                  <InputNumber precision={0} />
                </Field>
                <Form.Item
                  name="regex"
                  label="受限正则"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
                <Form.Item name="active" label="启用" valuePropName="checked">
                  <Switch />
                </Form.Item>
              </div>
              <Field
                name="pattern"
                label="匹配文本（关键词使用 | 分隔）"
                required
              />
              <Field name="exclude" label="排除文本" />
              <Alert
                type="info"
                message="受限正则允许字符类、锚点、可选字符及分支；不允许分组、重复量词和反斜线。"
              />
              <h4>草稿规则测试</h4>
              <Input.TextArea
                placeholder="输入轨迹样例，无需保存即可测试"
                value={testText}
                onChange={(e) => setTestText(e.target.value)}
              />
              <Space style={{ marginTop: 12 }}>
                <Button
                  onClick={async () => {
                    try {
                      const rule = await form.validateFields();
                      const r = await api("/node-rules/test", "POST", {
                        rule,
                        text: testText,
                      });
                      setTestResult(
                        r.matched ? "命中：" + NODES[r.node] : "未命中",
                      );
                    } catch (e) {
                      setTestResult(errorText(e));
                    }
                  }}
                >
                  测试当前草稿
                </Button>
                <span>{testResult}</span>
              </Space>
            </>
          )}
          {kind === "shipmentInfo" && (
            <>
              <Field name="waybill" label="运单号" required />
              <Field name="sub_numbers" label="事先登记的子单号">
                <Select
                  mode="tags"
                  tokenSeparators={[",", "，"]}
                  open={false}
                />
              </Field>
              <Field name="notes" label="备注" />
              <Field name="reason" label="修改原因" required />
              <Alert
                type="info"
                message="有历史轨迹的运单号不可替换，已产生轨迹的子单不可移除。"
              />
            </>
          )}
          {kind === "track" && (
            <>
              <Field name="time" label="发生时间（北京时间）" required>
                <Input type="datetime-local" />
              </Field>
              <Field name="text" label="轨迹原文" required>
                <Input.TextArea rows={4} />
              </Field>
              <div className="form-grid">
                <Field name="location" label="位置" />
                <Field name="sub_number" label="登记子单号">
                  <Select
                    allowClear
                    options={opts(initial.sub_numbers || [])}
                  />
                </Field>
                <Field name="node" label="人工指定节点（可选）">
                  <Select allowClear options={nodeOptions} />
                </Field>
              </div>
            </>
          )}
          {kind === "milestone" && (
            <>
              <div className="form-grid">
                <Field name="node" label="节点" required>
                  <Select options={nodeOptions} />
                </Field>
                <Field name="kind" label="调整类型" required>
                  <Select
                    options={[
                      { value: "estimated", label: "预计时间" },
                      { value: "actual", label: "实际时间" },
                    ]}
                  />
                </Field>
              </div>
              <Field name="time" label="时间（北京时间，留空清除）">
                <Input type="datetime-local" />
              </Field>
              <Form.Item
                name="locked"
                label="锁定预计时间（关闭后恢复推算）"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Field name="reason" label="调整原因" required />
            </>
          )}
          {kind === "user" && (
            <>
              <Field name="username" label="登录账号" required />
              <Field name="name" label="姓名" required />
              <Field name="password" label="初始密码（至少12位）" required>
                <Input.Password autoComplete="new-password" />
              </Field>
              <Field name="role" label="角色" required>
                <Select
                  options={Object.entries(ROLES).map(([value, label]) => ({
                    value,
                    label,
                  }))}
                />
              </Field>
            </>
          )}
        </div>
      </Form>
    </Modal>
  );
}
