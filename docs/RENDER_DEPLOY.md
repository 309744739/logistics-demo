# Render 免费演示部署

1. 打开 https://dashboard.render.com/select-repo?type=blueprint ，使用 GitHub 登录。
2. 授权 Render 读取 `309744739/logistics-demo` 仓库；私有仓库需明确授予访问权限。
3. 选择该仓库，使用根目录的 `render.yaml` 创建 Blueprint，确认服务方案为 Free，再点击 Deploy Blueprint。
4. 等待构建完成、服务状态变为 Live。在服务页面打开 Render 分配的 `https://….onrender.com` 地址，该地址即分享链接。
5. 使用只读账号 `viewer`、密码 `Demo2026!logistics` 查看演示。

管理员账号为 `admin`，密码由 Render 自动生成，可在该服务的 Environment 页面查看 `CROSSBORDER_ADMIN_PASSWORD`。请勿把管理员密码公开分享。

免费服务会在闲置后休眠，首次访问可能需要等待唤醒。SQLite 位于临时磁盘，重启、重新部署或平台回收实例可能重置数据。这里只使用生成的演示数据，不要录入真实业务资料。默认未部署后台 worker，不执行定时外部同步；现有网页和 API 可以运行。

若平台提示付费或账户验证，请先核对 Free 方案和平台要求。长期保存数据、定时同步需要另行配置持久数据库和 worker。

排错：在服务 Logs 中检查 npm/pip 构建输出和应用启动错误；健康检查路径为 `/api/health`。若仓库未出现，前往 GitHub 的 Render 应用授权设置，允许访问本仓库。
