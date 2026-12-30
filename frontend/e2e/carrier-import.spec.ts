import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import path from "node:path";

test("download carrier template and import multiple services from the page", async ({
  page,
}) => {
  const root = path.resolve("../..");
  const fixture = path.join(root, "outputs", "carrier-import-ui.xlsx");
  execFileSync(
    path.join(root, ".venv", "Scripts", "python.exe"),
    [
      "-c",
      `
from app.carrier_import import template_workbook
wb=template_workbook()
ws=wb['导入数据']
rows=[['E2E-IMPORT-UI','浏览器导入承运商','manual','测试联系人','0012345','启用',None,'美国西部','美森快船','双清包税',1,15,2,3],['E2E-IMPORT-UI',None,None,None,None,None,None,'墨西哥','空运经济','双清包税',1,7,2,2]]
for i,row in enumerate(rows,2):
 for j,value in enumerate(row,1): ws.cell(i,j,value)
wb.save(${JSON.stringify(fixture)})
`,
    ],
    {
      env: {
        ...process.env,
        PYTHONPATH: path.join(root, "crossborder", "backend"),
      },
    },
  );
  await page.goto("/");
  await page.getByLabel("账号", { exact: true }).fill("admin");
  await page.getByLabel("密码", { exact: true }).fill("Demo2026!logistics");
  await page.getByRole("button", { name: "登录工作台" }).click();
  await page.getByRole("link", { name: "承运商管理", exact: true }).click();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载导入模板", exact: true }).click();
  expect((await downloaded).suggestedFilename()).toBe(
    "承运商及清关时效导入模板.xlsx",
  );
  await page.locator('input[type="file"]').setInputFiles(fixture);
  await expect(page.getByText("导入成功：", { exact: false })).toBeVisible();
  const card = page
    .locator(".ant-card")
    .filter({ hasText: "浏览器导入承运商" })
    .last();
  await expect(
    card.getByRole("cell", { name: "美国西部", exact: true }),
  ).toBeVisible();
  await expect(
    card.getByRole("cell", { name: "墨西哥", exact: true }),
  ).toBeVisible();
  await expect(
    card.getByRole("cell", { name: "美森快船", exact: true }),
  ).toBeVisible();
  await expect(
    card.getByRole("cell", { name: "空运经济", exact: true }),
  ).toBeVisible();
});
