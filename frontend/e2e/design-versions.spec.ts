import { test, expect } from "@playwright/test";

for (const entry of ["/", "/?design=mistral", "/?design=lifestyle"]) {
  test(`single lifestyle interface and legacy link ${entry}`, async ({
    page,
  }) => {
    await page.goto(entry);
    await expect(page.locator("html")).toHaveAttribute(
      "data-design",
      "lifestyle",
    );
    await expect(page.locator(".design-switch")).toHaveCount(0);
    await expect(
      page.getByRole("link", { name: "暖橙新版", exact: true }),
    ).toHaveCount(0);
    await expect(page.locator(".golden-landscape")).toHaveCount(0);
    await page.getByLabel("账号", { exact: true }).fill("admin");
    await page.getByLabel("密码", { exact: true }).fill("Demo2026!logistics");
    await page.getByRole("button", { name: "登录工作台" }).click();
    await expect(page.locator(".metric>strong")).toHaveCount(4);
    await expect(page.locator(".sidebar")).toHaveCSS("border-radius", "26px");
    await page.getByRole("link", { name: "订单管理", exact: true }).click();
    await expect(
      page.getByRole("columnheader", { name: "物流轨迹状态", exact: true }),
    ).toBeVisible();
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute(
      "data-design",
      "lifestyle",
    );
    await expect(
      page.getByRole("heading", { name: "订单管理", exact: true }),
    ).toBeVisible();
    await expect(page.getByText("暖橙新版", { exact: true })).toHaveCount(0);
  });
}
