export type Row = Record<string, any>;
export function token() {
  return sessionStorage.getItem("crossborder_token") || "";
}
export async function api(path: string, method = "GET", data?: unknown) {
  const r = await fetch(import.meta.env.BASE_URL + "api" + path, {
    method,
    headers: {
      Authorization: "Bearer " + token(),
      ...(data instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body:
      data === undefined
        ? undefined
        : data instanceof FormData
          ? data
          : JSON.stringify(data),
  });
  if (
    r.status === 401 &&
    !path.startsWith("/login") &&
    !path.startsWith("/auth/")
  ) {
    sessionStorage.removeItem("crossborder_token");
    window.dispatchEvent(new Event("session-expired"));
  }
  const body = await r.json();
  if (!r.ok) {
    let message =
      typeof body.detail === "string"
        ? body.detail
        : JSON.stringify(body.detail);
    if (body.errors)
      message +=
        "\n" +
        body.errors.map((e: Row) => `第${e.line}行：${e.message}`).join("\n");
    throw new Error(message);
  }
  return body;
}
export async function download(path: string, name: string) {
  const r = await fetch(import.meta.env.BASE_URL + "api" + path, {
    headers: { Authorization: "Bearer " + token() },
  });
  if (!r.ok) throw new Error("下载失败，请检查登录状态与权限");
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
export function go(path: string) {
  window.location.hash = path;
}
export function parseRoute() {
  const [path, query = ""] = window.location.hash.slice(1).split("?");
  return { path: path || "/dashboard", params: new URLSearchParams(query) };
}
export function bj(value?: string) {
  return value
    ? new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(new Date(value))
    : "—";
}
