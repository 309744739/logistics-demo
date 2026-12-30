# 手动上线

仓库 Actions → **手动上线跨境物流** → **Run workflow** → 选择 `main` → 输入 `deploy` → 运行。

普通 push 不部署。工作流运行测试、构建 `/logistics/` 镜像、上传服务器、备份数据库，再更新程序。发布串行执行，失败回退前一程序镜像，数据库备份保留在服务器，账号和业务数据不从仓库导入。

仓库 Secrets：`DEPLOY_HOST`、`DEPLOY_USER`、`DEPLOY_SSH_KEY`、`DEPLOY_KNOWN_HOSTS`。私钥仅存于 Secrets；SSH 使用预先核实的主机公钥，禁止跳过主机验证。服务器使用专用账号，仅可通过 sudo 执行固定的 `/usr/local/sbin/crossborder-release`。不要授予该账号 docker 用户组权限。

服务器发布脚本由管理员安装，不能由工作流覆盖。`shared/runtime.env` 和数据库不纳入代码仓库。当前版本不执行破坏性数据库迁移；新增删除列、改字段类型等结构变化须先编写并验证迁移和恢复方案，不能仅依赖程序镜像回退。发布失败的数据库备份不自动覆盖在线数据。

运行成功后打开 https://47.111.1.205/logistics/ 。查看本次 Actions 日志了解测试、备份和发布结果。
