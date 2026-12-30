import { test, expect } from "@playwright/test";

test("order page removes obsolete controls and shows each waybill timeline in its card", async ({
  page,
  request,
}) => {
  const login = await request.post("/api/login", {
    data: { username: "admin", password: "Demo2026!logistics" },
  });
  expect(login.ok()).toBeTruthy();
  const { token } = await login.json();
  const headers = { Authorization: `Bearer ${token}` };
  const unique = `TRANSPORT-${Date.now()}`;
  const orderResponse = await request.post("/api/orders", {
    headers,
    data: {
      stock_number: unique,
      sku: "TIMELINE-SKU",
      name: "轨迹卡片产品",
      quantity: 100,
      origin: "深圳",
      destination: "美国西部",
    },
  });
  expect(orderResponse.ok()).toBeTruthy();
  const order = await orderResponse.json();
  const carriers = await (
    await request.get("/api/carriers", { headers })
  ).json();
  const carrier = carriers.find((c: any) => c.active && c.services.length);
  const shipments = [];
  for (const [quantity, suffix] of [
    [60, "A"],
    [40, "B"],
  ] as const) {
    const r = await request.post("/api/shipments", {
      headers,
      data: {
        carrier_id: carrier.id,
        service_name: carrier.services[0].name,
        waybill: `${unique}-${suffix}`,
        planned_handover: "2026-01-01T08:00:00+08:00",
        allocations: [{ order_id: order.id, quantity }],
      },
    });
    expect(r.ok(), await r.text()).toBeTruthy();
    shipments.push(await r.json());
  }
  for (const [time, text] of [
    ["2026-01-03T10:00:00+08:00", "第一票较新轨迹"],
    ["2026-01-02T10:00:00+08:00", "第一票较早轨迹"],
  ]) {
    expect(
      (
        await request.post(`/api/shipments/${shipments[0].id}/tracks`, {
          headers,
          data: { time, text, node: "arrival", location: "洛杉矶" },
        })
      ).ok(),
    ).toBeTruthy();
  }
  await page.addInitScript(
    (value) => sessionStorage.setItem("crossborder_token", value),
    token,
  );
  await page.goto(`/#/orders?q=${unique}`);
  for (const name of ["同步领星", "同步承运商运单"])
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(
      0,
    );
  await expect(
    page.getByRole("checkbox", { name: "按备货单分组" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "刷新订单列表", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "新建订单", exact: true }),
  ).toBeVisible();
  await page
    .locator("tr.ant-table-row")
    .filter({ hasText: unique })
    .first()
    .locator("button.ant-table-row-expand-icon")
    .click();
  await expect(
    page.getByRole("cell", { name: "TIMELINE-SKU", exact: true }),
  ).toBeVisible();
  await page.goto(`/#/orders/${order.id}`);
  for (const name of ["同步承运商运单", "变更记录", "ERP来源与人工修正"])
    await expect(page.getByText(name, { exact: true })).toHaveCount(0);
  await expect(
    page.locator(".ant-card-head-title").filter({ hasText: /^关联运单$/ }),
  ).toHaveCount(0);
  await expect(page.locator(".order-waybill")).toHaveCount(2);
  const first = page.locator(".order-waybill").filter({
    has: page.getByRole("link", { name: shipments[0].waybill, exact: true }),
  });
  const second = page.locator(".order-waybill").filter({
    has: page.getByRole("link", { name: shipments[1].waybill, exact: true }),
  });
  await expect(first.locator(".ant-card-head")).toContainText("已到港/到站");
  await expect(first).toContainText("本商品运输 60 件");
  await expect(first.locator(".track-content p")).toHaveText([
    "第一票较新轨迹",
    "第一票较早轨迹",
  ]);
  await expect(second).toContainText("本商品运输 40 件");
  await expect(second).toContainText("暂无物流轨迹");
  await expect(second).not.toContainText("第一票较新轨迹");
  await request.post(`/api/shipments/${shipments[1].id}/cancel`, {
    headers,
    data: { reason: "测试历史卡片" },
  });
  await page.reload();
  await expect(second.locator(".ant-card-head")).toContainText("已取消");
  await page.screenshot({
    path: "test-results/order-waybill-timelines.png",
    fullPage: true,
  });
});
