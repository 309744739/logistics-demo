import { test, expect } from "@playwright/test";

for (const design of ["lifestyle"]) {
  test(`ERP100件分两票关联并回溯备货单 ${design}`, async ({
    page,
    request,
  }) => {
    const login = await request.post("/api/login", {
      data: { username: "admin", password: "Demo2026!logistics" },
    });
    expect(login.ok()).toBeTruthy();
    const { token } = await login.json();
    const headers = { Authorization: `Bearer ${token}` };
    const stock = `SPLIT-${design}-${Date.now()}`;
    const imported = await request.post("/api/raw-records/import", {
      headers,
      data: {
        stock: {
          stock_number: stock,
          origin: "深圳备货仓",
          destination: "美国西部仓",
          items: [{ sku: "SPLIT-A", name: "分批运输产品", quantity: 100 }],
        },
      },
    });
    expect(imported.ok()).toBeTruthy();
    expect((await imported.json()).status).toBe("synced");
    const orders = await (
      await request.get(`/api/orders?q=${stock}`, { headers })
    ).json();
    const order = orders[0];
    expect(order.quantity).toBe(100);
    expect(order.unallocated).toBe(100);
    await page.addInitScript(
      (value) => sessionStorage.setItem("crossborder_token", value),
      token,
    );
    await page.goto(`/?design=${design}#/orders?q=${stock}`);
    const stockRow = page
      .locator("tr.ant-table-row")
      .filter({ hasText: stock })
      .first();
    await expect(stockRow).toBeVisible();
    await expect(
      stockRow.getByText("待下单", { exact: true }).first(),
    ).toBeVisible();
    await stockRow.locator("button.ant-table-row-expand-icon").click();
    await expect(
      page.getByRole("cell", { name: "SPLIT-A", exact: true }),
    ).toBeVisible();

    await page.goto(`/?design=${design}#/orders/${order.id}`);
    await expect(
      page.getByText("暂无关联运单，待承运商下单后关联。", { exact: true }),
    ).toBeVisible();
    for (const [quantity, suffix] of [
      [60, "A"],
      [40, "B"],
    ] as const) {
      await page.getByRole("button", { name: "关联运单", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await expect(
        dialog.getByLabel("本次运输数量（件）", { exact: true }),
      ).toHaveValue(String(suffix === "A" ? 100 : 40));
      await dialog.getByLabel("承运商", { exact: true }).click();
      await page
        .locator(".ant-select-item-option-content")
        .filter({ hasText: "创展国际物流" })
        .last()
        .click();
      await dialog
        .getByLabel("国家地区、物流方式与清关方式", { exact: true })
        .click();
      await page
        .locator(".ant-select-item-option-content")
        .filter({ hasText: "海运 · 双清包税" })
        .last()
        .click();
      await dialog
        .getByLabel("运单号", { exact: true })
        .fill(`${stock}-${suffix}`);
      await dialog
        .getByLabel("本次运输数量（件）", { exact: true })
        .fill(String(quantity));
      await dialog.getByRole("button", { name: "保存", exact: true }).click();
      await expect(dialog).not.toBeVisible();
      await expect(
        page.getByRole("link", { name: `${stock}-${suffix}`, exact: true }),
      ).toBeVisible();
    }
    await expect(
      page.getByRole("button", { name: "关联运单", exact: true }),
    ).toBeDisabled();
    const detail = await (
      await request.get(`/api/orders/${order.id}`, { headers })
    ).json();
    expect([detail.quantity, detail.allocated, detail.unallocated]).toEqual([
      100, 100, 0,
    ]);
    expect(detail.allocations.map((a: any) => a.quantity)).toEqual([60, 40]);
    const firstShipment = detail.allocations[0].shipment_id;
    const secondShipment = detail.allocations[1].shipment_id;
    for (const [id, node] of [
      [firstShipment, "arrival"],
      [secondShipment, "clearance"],
    ] as const) {
      const track = await request.post(`/api/shipments/${id}/tracks`, {
        headers,
        data: {
          time: "2026-01-02T12:00:00+08:00",
          text: `测试节点${node}`,
          node,
        },
      });
      expect(track.ok(), await track.text()).toBeTruthy();
    }
    await page.goto(`/?design=${design}#/orders?q=${stock}`);
    const summaryRow = page
      .locator("tr.ant-table-row")
      .filter({ hasText: stock })
      .first();
    await expect(
      summaryRow.getByRole("cell", { name: "部分清关", exact: true }),
    ).toBeVisible();
    await summaryRow.locator("button.ant-table-row-expand-icon").click();
    await expect(
      page.getByRole("cell", { name: "部分清关", exact: true }),
    ).toHaveCount(2);
    await page.screenshot({
      path: `test-results/partial-clearance-${design}.png`,
      fullPage: true,
    });
    const sameNode = await request.patch(
      `/api/shipments/${firstShipment}/milestones`,
      {
        headers,
        data: {
          node: "clearance",
          kind: "actual",
          time: "2026-01-03T12:00:00+08:00",
          reason: "两票均完成清关",
          locked: true,
        },
      },
    );
    expect(sameNode.ok()).toBeTruthy();
    const deadline = await request.patch(
      `/api/shipments/${firstShipment}/milestones`,
      {
        headers,
        data: {
          node: "warehouse",
          kind: "estimated",
          time: "2026-01-04T12:00:00+08:00",
          reason: "验证下一节点超时",
          locked: true,
        },
      },
    );
    expect(deadline.ok()).toBeTruthy();
    await page.reload();
    for (const title of ["发出仓库", "收货仓库", "承运商", "异常状态"])
      await expect(
        page.getByRole("columnheader", { name: title, exact: true }),
      ).toBeVisible();
    await expect(
      page
        .locator("tr.ant-table-row")
        .filter({ hasText: stock })
        .first()
        .getByRole("cell", { name: "超时", exact: true }),
    ).toBeVisible();
    await expect(
      page
        .locator("tr.ant-table-row")
        .filter({ hasText: stock })
        .first()
        .getByRole("cell", { name: "已清关", exact: true }),
    ).toBeVisible();
    await page.goto(`/?design=${design}#/orders?q=${stock}-B`);
    await expect(
      page.getByRole("cell").filter({ hasText: stock }).first(),
    ).toBeVisible();
    await page
      .locator("tr.ant-table-row")
      .first()
      .locator("button.ant-table-row-expand-icon")
      .click();
    await page.screenshot({
      path: `test-results/split-orders-${design}.png`,
      fullPage: true,
    });
    await page
      .getByRole("link", { name: `${stock}-B · 40件`, exact: true })
      .click();
    await expect(
      page.getByRole("cell", { name: stock, exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("cell", { name: "SPLIT-A", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("cell", { name: "40", exact: true }),
    ).toBeVisible();
    await expect(page.getByText("已登记子单", { exact: true })).toHaveCount(0);
    await page.goto(`/?design=${design}#/shipments`);
    await page.getByPlaceholder("搜索运单号或备货单").fill(stock);
    await expect(page.locator("tr.ant-table-row")).toHaveCount(2);
    await expect(
      page.getByRole("columnheader", { name: "备货单", exact: true }),
    ).toBeVisible();
    await expect(
      page
        .locator("tr.ant-table-row")
        .filter({ hasText: `${stock}-A` })
        .getByRole("cell", { name: "超时", exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: `test-results/split-waybill-${design}.png`,
      fullPage: true,
    });
  });
}
