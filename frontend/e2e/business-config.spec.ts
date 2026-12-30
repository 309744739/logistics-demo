import { test, expect } from "@playwright/test";

test("configure countries and carrier mapping together, use new country in carrier form", async ({
  page,
  request,
}) => {
  const unique = String(Date.now());
  const region = `加拿大-${unique}`;
  const mode = `经济专线-${unique}`;
  const external = `外部快线-${unique}`;
  await page.goto("/");
  await page.getByLabel("账号", { exact: true }).fill("admin");
  await page.getByLabel("密码", { exact: true }).fill("Demo2026!logistics");
  await page.getByRole("button", { name: "登录工作台" }).click();
  await page.getByRole("link", { name: "业务配置", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "业务配置", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("tab", { name: "枚举配置", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("columnheader", { name: "参数值", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "新增参数", exact: true }).click();
  let parameterDialog = page.getByRole("dialog");
  await parameterDialog.getByLabel("参数值", { exact: true }).fill(region);
  await parameterDialog
    .getByRole("button", { name: "确定", exact: true })
    .click();
  await page.getByRole("button", { name: "新增参数", exact: true }).click();
  parameterDialog = page.getByRole("dialog");
  await parameterDialog.locator(".ant-select-selector").click();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: /^物流方式$/ })
    .click();
  await parameterDialog.getByLabel("参数值", { exact: true }).fill(mode);
  await parameterDialog
    .getByRole("button", { name: "确定", exact: true })
    .click();
  const regionRow = page
    .getByRole("row")
    .filter({ has: page.getByRole("cell", { name: region, exact: true }) });
  await regionRow.getByRole("button", { name: "停用", exact: true }).click();
  await expect(regionRow.getByText("停用", { exact: true })).toBeVisible();
  await regionRow.getByRole("button", { name: "启用", exact: true }).click();
  await regionRow.getByRole("button", { name: "编辑", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByLabel("参数值", { exact: true }),
  ).toHaveValue(region);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "确定", exact: true })
    .click();
  await page.getByRole("tab", { name: "承运商服务映射", exact: true }).click();
  await page.getByRole("button", { name: "新增服务映射", exact: true }).click();
  await page
    .locator(".ant-form-item")
    .filter({ has: page.locator('label[title="承运商"]') })
    .locator(".ant-select-selector")
    .last()
    .click();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: "创展国际物流" })
    .last()
    .click();
  await page
    .getByLabel("承运商服务方式", { exact: true })
    .last()
    .fill(external);
  await page
    .locator(".ant-form-item")
    .filter({ has: page.locator('label[title="内部运输方式"]') })
    .locator(".ant-select-selector")
    .last()
    .click();
  await page.getByLabel("内部运输方式", { exact: true }).last().fill(mode);
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: mode })
    .last()
    .click();
  await expect(page.getByLabel("接口服务字段", { exact: true })).toHaveCount(0);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "确定", exact: true })
    .click();
  const mappingRow = page
    .getByRole("row")
    .filter({ has: page.getByRole("cell", { name: external, exact: true }) });
  await expect(
    mappingRow.getByRole("cell", { name: mode, exact: true }),
  ).toBeVisible();
  await mappingRow.getByRole("button", { name: "停用", exact: true }).click();
  await mappingRow.getByRole("button", { name: "启用", exact: true }).click();
  await mappingRow.getByRole("button", { name: "编辑", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByLabel("承运商服务方式", { exact: true }),
  ).toHaveValue(external);
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "确定", exact: true })
    .click();
  await page.getByRole("button", { name: "保存配置", exact: true }).click();
  await expect(
    page.getByText("业务配置已保存", { exact: false }),
  ).toBeVisible();
  const token = await page.evaluate(() =>
    sessionStorage.getItem("crossborder_token"),
  );
  const headers = { Authorization: `Bearer ${token}` };
  const config = await (
    await request.get("/api/business-config", { headers })
  ).json();
  expect(config.regions.some((v: any) => v.name === region)).toBeTruthy();
  expect(config.modes.some((v: any) => v.name === mode)).toBeTruthy();
  expect(
    config.mappings.some(
      (v: any) => v.source_mode === external && v.internal_mode === mode,
    ),
  ).toBeTruthy();
  await page.getByRole("link", { name: "承运商管理", exact: true }).click();
  await page.getByRole("button", { name: "新增承运商", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("承运商编码", { exact: true }).fill(`CFG-${unique}`);
  await dialog.getByLabel("名称", { exact: true }).fill(`配置联动-${unique}`);
  await dialog
    .getByRole("button", { name: "＋ 添加清关时效", exact: true })
    .click();
  await dialog
    .locator(".ant-form-item")
    .filter({ hasText: "国家地区" })
    .locator(".ant-select-selector")
    .click();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: region })
    .last()
    .click();
  await dialog
    .locator(".ant-form-item")
    .filter({ hasText: "物流方式" })
    .locator(".ant-select-selector")
    .click();
  const search = dialog.getByLabel("物流方式", { exact: true });
  await search.fill(mode);
  await page.getByTitle(mode, { exact: true }).last().click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(
    page.getByRole("cell", { name: region, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: mode, exact: true }),
  ).toBeVisible();
});
