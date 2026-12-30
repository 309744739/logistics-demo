# 云端部署

访问地址：https://47.111.1.205/logistics/

部署目录：`/opt/crossborder`。程序版本位于 `releases/20261230`，数据库位于 `shared/crossborder.db`，初始迁移副本位于 `shared/migration-20261230.db`。SQLite仅运行一个后台worker；web与worker均配置自动重启。

前端以 `/logistics/` 为 base 构建，API与下载请求读取该base；本机默认 `/` 不变。Nginx复用现有HTTPS，新增独立前缀，不改变原站点路由。原Nginx配置保存在 `backups/nginx-project-pages-before-20261230.conf`。

迁移使用SQLite backup API，初始副本完整性检查通过：4个账号、40条商品订单、23票运单、8家承运商。账号和密码保持原样。此后云端与本机数据库独立，数据不会自动互相同步。

凭据从桌面服务器文件直接读取，不写入源码或部署包。第三方接口环境变量需在云端单独配置，不从桌面SSH密码文件推断。

检查服务：`docker ps --filter name=crossborder`；查看日志：`docker logs crossborder-web`、`docker logs crossborder-worker`。健康检查：`https://47.111.1.205/logistics/api/health`。

## 验收结果

HTTPS主页与健康检查均为200，TLS证书正常校验。数据库integrity_check为ok，迁移后数据数量一致。浏览器使用原管理员账号登录成功，订单/运单/承运商API分别返回40/23/8条，清关超时卡片、合并枚举配置及映射表格可见，数据同步菜单隐藏，未捕获页面脚本错误。后台worker心跳正常，web和worker均配置unless-stopped重启策略。部署前71项后端测试通过。
