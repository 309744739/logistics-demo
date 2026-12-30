import { test, expect } from "@playwright/test";
test("day-based service times and overdue-only configuration in lifestyle workspace", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("账号", { exact: true }).fill("admin");
  await page.getByLabel("密码", { exact: true }).fill("Demo2026!logistics");
  await page.getByRole("button", { name: "登录工作台" }).click();
  await expect(page.locator(".metric>strong")).toHaveCount(4);
  await expect(page.getByText("临期", { exact: false })).toHaveCount(0);
  await page.getByRole("link", { name: "系统设置", exact: true }).click();
  await expect(
    page.getByRole("tab", { name: "超时预警配置", exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("超时宽限天数")).toBeVisible();
  await expect(
    page.getByText("天（0–720，可填小数）", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "承运商管理", exact: true }).click();
  for (const label of [
    "发出时效（天）",
    "运输时效（天）",
    "清关时效（天）",
    "派送时效（天）",
  ])
    await expect(
      page.getByRole("columnheader", { name: label, exact: true }).first(),
    ).toBeVisible();
  await page
    .getByRole("button", { name: "维护档案与时效", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("dialog").getByLabel("运输时效（天）"),
  ).toBeVisible();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "取消", exact: true })
    .click();
  await page.reload();
  await expect(
    page
      .getByRole("columnheader", { name: "运输时效（天）", exact: true })
      .first(),
  ).toBeVisible();
  await page.getByRole("link", { name: "主页概览", exact: true }).click();
  await expect(page.locator(".metric>strong")).toHaveCount(4);
  await expect(page.getByText("临期", { exact: false })).toHaveCount(0);
  await expect(
    page.getByText("超时宽限天数可在系统设置调整", { exact: false }),
  ).toBeVisible();
});
