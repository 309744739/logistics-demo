import { test, expect } from "@playwright/test";

async function login(page: any, username = "admin") {
  await page.goto("/");
  await page.getByLabel("账号", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill("Demo2026!logistics");
  await page.getByRole("button", { name: "登录工作台" }).click();
  await expect(
    page.getByRole("heading", { name: "物流运营概览" }),
  ).toBeVisible();
  await expect(page.getByText("有效订单总数", { exact: true })).toBeVisible();
}

test("desktop dashboard, all modules, shareable detail and screenshots", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page);
  await page.screenshot({
    path: "test-results/dashboard-desktop.png",
    fullPage: true,
  });
  for (const [label, heading] of [
    ["订单管理", "订单管理"],
    ["物流追踪", "物流追踪"],
    ["承运商管理", "承运商管理"],
    ["节点配置", "节点识别配置"],
    ["数据同步", "数据同步中心"],
    ["财务管理", "财务管理"],
    ["系统设置", "系统设置"],
  ]) {
    await page.getByRole("link", { name: label, exact: true }).click();
    await expect(
      page.getByRole("heading", { name: heading, exact: true }),
    ).toBeVisible();
    await expect(page.getByText("数据加载失败", { exact: true })).toHaveCount(
      0,
    );
  }
  await page.goto("/#/orders/1");
  await expect(page.getByText("订单资料", { exact: true })).toBeVisible();
  await expect(page.getByText("本单运输", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("订单资料", { exact: true })).toBeVisible();
  await page.goto("/#/shipments/1");
  await expect(page.getByText("物流轨迹", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "test-results/shipment-detail.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});

test("create whole SKU order, link waybill and keep tracking actions limited", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "订单管理", exact: true }).click();
  await page.getByRole("button", { name: "新建订单", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const stock = "E2E-" + Date.now();
  await dialog.getByLabel("备货单号", { exact: true }).fill(stock);
  await dialog.getByLabel("SKU", { exact: true }).fill("SKU-E2E");
  await dialog.getByLabel("品名", { exact: true }).fill("浏览器测试产品");
  await dialog.getByLabel("数量（件）", { exact: true }).fill("20");
  await dialog.getByLabel("发货仓", { exact: true }).fill("深圳备货仓");
  await dialog.getByLabel("目的仓", { exact: true }).fill("美国西部仓");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await page
    .getByPlaceholder("搜索单号、备货单、SKU、品名、运单号")
    .fill(stock);
  await page
    .locator("tr.ant-table-row")
    .filter({ hasText: stock })
    .first()
    .locator("button.ant-table-row-expand-icon")
    .click();
  await expect(
    page
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: stock, exact: true }) })
      .getByRole("cell", { name: "SKU-E2E", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "物流追踪", exact: true }).click();
  await page.getByRole("button", { name: "关联运单", exact: true }).click();
  await dialog.getByLabel("承运商", { exact: true }).click();
  await page.getByText("创展国际物流", { exact: true }).last().click();
  await dialog
    .getByLabel("国家地区、物流方式与清关方式", { exact: true })
    .click();
  await page.getByText("海运 · 双清包税", { exact: true }).last().click();
  await dialog.getByLabel("运单号", { exact: true }).fill(stock + "-WB");
  await dialog.getByLabel("关联订单", { exact: true }).click();
  await dialog.getByLabel("关联订单", { exact: true }).fill(stock);
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: stock })
    .last()
    .click();
  await expect(
    dialog.getByLabel("本次运输数量（件）", { exact: true }),
  ).toHaveValue("20");
  await dialog.getByLabel("运单号", { exact: true }).click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await page.getByPlaceholder("搜索运单号或备货单").fill(stock + "-WB");
  await page.getByRole("button", { name: "查看轨迹", exact: true }).click();
  for (const label of [
    "调整节点",
    "维护运单资料",
    "录入轨迹",
    "取消运输关联",
  ]) {
    await expect(
      page.getByRole("button", { name: label, exact: true }),
    ).toHaveCount(0);
  }
  await expect(
    page.getByRole("button", { name: "同步轨迹", exact: true }),
  ).toBeVisible();
  await page.goto("/#/orders?q=" + stock);
  await page
    .locator("tr.ant-table-row")
    .filter({ hasText: stock })
    .first()
    .locator("button.ant-table-row-expand-icon")
    .click();
  for (const title of [
    "系统单号",
    "备货单号",
    "运单号",
    "SKU",
    "品名",
    "备货数量",
    "发出仓库",
    "收货仓库",
  ])
    await expect(
      page.getByRole("columnheader", { name: title, exact: true }).first(),
    ).toBeVisible();
  await expect(
    page.getByRole("link", { name: stock + "-WB · 20件", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("待分配", { exact: false })).toHaveCount(0);
});

test("viewer permissions and desktop navigation", async ({ page }) => {
  await login(page, "viewer");
  await page.getByRole("link", { name: "订单管理", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "新建订单", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "财务管理", exact: true }),
  ).toHaveCount(0);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflow).toBe(false);
  await page.screenshot({
    path: "test-results/orders-viewer-desktop.png",
    fullPage: true,
  });
});

test("ERP SKU split, sync failure state, rule draft and preview controls", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "数据同步", exact: true }).click();
  await page.getByRole("tab", { name: "待补全 / 待确认", exact: true }).click();
  await page
    .getByRole("button", { name: "导入ERP标准数据", exact: true })
    .click();
  const stock = "E2E-ERP-" + Date.now();
  await page
    .getByRole("dialog")
    .getByLabel("备货单JSON资料")
    .fill(
      JSON.stringify({
        stock_number: stock,
        origin: "深圳备货仓",
        destination: "美国西部仓",
        items: [
          { sku: "ERP-A", name: "ERP产品A", quantity: 20 },
          { sku: "ERP-A", name: "ERP产品A", quantity: 30 },
          { sku: "ERP-B", name: "ERP产品B", quantity: 10 },
        ],
      }),
    );
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "确定", exact: true })
    .click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await page.goto("/#/orders?q=" + stock);
  await page
    .locator("tr.ant-table-row")
    .filter({ hasText: stock })
    .first()
    .locator("button.ant-table-row-expand-icon")
    .click();
  await expect(
    page
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: stock, exact: true }) })
      .getByRole("cell", { name: "ERP-A", exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: stock, exact: true }) })
      .getByRole("cell", { name: "ERP-B", exact: true }),
  ).toBeVisible();
  const summary = page
    .locator("tr.ant-table-row")
    .filter({ hasText: stock })
    .first();
  await expect(
    summary.getByRole("cell", { name: "60", exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("link", { name: "节点配置", exact: true }).click();
  await page.getByRole("button", { name: "新增识别规则", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("规则名称", { exact: true }).fill("E2E草稿");
  await dialog.getByLabel("目标节点", { exact: true }).click();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: "已发出" })
    .click();
  await dialog
    .getByLabel("匹配文本（关键词使用 | 分隔）", { exact: true })
    .fill("货物发出");
  await dialog
    .getByPlaceholder("输入轨迹样例，无需保存即可测试")
    .fill("预计货物发出");
  await dialog
    .getByRole("button", { name: "测试当前草稿", exact: true })
    .click();
  await expect(dialog.getByText("未命中", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await page.goto("/#/shipments/1");
  await page.getByRole("button", { name: "预览规则重算", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "人工确认的轨迹节点及人工维护的实际时间受保护",
  );
});

test("carrier lead times use transport and customs with no warehouse fields", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("link", { name: "承运商管理", exact: true }).click();
  await page.getByRole("button", { name: "新增承运商", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog
    .getByLabel("承运商编码", { exact: true })
    .fill("E2E-CARRIER-" + Date.now());
  const carrierName = "轻旅运输-" + Date.now();
  await dialog.getByLabel("名称", { exact: true }).fill(carrierName);
  await dialog
    .getByRole("button", { name: "＋ 添加清关时效", exact: true })
    .click();
  await dialog
    .locator(".ant-form-item")
    .filter({ hasText: "国家地区" })
    .locator(".ant-select-selector")
    .click();
  for (const region of ["美国西部", "美国中部", "美国东部", "墨西哥"])
    await expect(
      page
        .locator(".ant-select-item-option-content")
        .filter({ hasText: region })
        .last(),
    ).toBeVisible();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: "墨西哥" })
    .last()
    .click();
  await dialog
    .locator(".ant-form-item")
    .filter({ hasText: "物流方式" })
    .locator(".ant-select-selector")
    .click();
  for (const mode of [
    "美森快船",
    "美森加班",
    "普船",
    "以星快船",
    "空运经济",
    "空运快线",
    "经济普船",
    "限时达",
    "空运",
  ])
    await expect(
      page
        .locator(".ant-select-item-option-content")
        .filter({ hasText: mode })
        .last(),
    ).toBeAttached();
  await page.getByTitle("空运经济", { exact: true }).last().click();
  await expect(dialog.getByLabel("发货仓", { exact: true })).toHaveCount(0);
  await expect(dialog.getByLabel("目的仓", { exact: true })).toHaveCount(0);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByText(carrierName, { exact: true })).toBeVisible();
  for (const label of [
    "国家地区",
    "物流方式",
    "清关方式",
    "发出时效（天）",
    "运输时效（天）",
    "清关时效（天）",
    "派送时效（天）",
  ])
    await expect(
      page.getByRole("columnheader", { name: label, exact: true }).first(),
    ).toBeVisible();
  const carrierCard = page
    .locator(".ant-card")
    .filter({ hasText: carrierName })
    .last();
  await expect(
    carrierCard.getByRole("cell", { name: "墨西哥", exact: true }),
  ).toBeVisible();
  await expect(
    carrierCard.getByRole("cell", { name: "空运经济", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/carriers-lifestyle.png",
    fullPage: true,
  });
});
