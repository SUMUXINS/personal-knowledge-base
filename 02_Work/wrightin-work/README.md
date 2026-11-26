# Codex 从 Mac 迁移到 Windows

先在 Windows 安装 ChatGPT 桌面版，用 Mac 上的同一 ChatGPT 账号和工作区登录。账号中的 ChatGPT 项目从账号界面打开。Mac 本地对话、记忆和工作文件需要从备份恢复。

本目录提供恢复工具。实际迁移包放在 Mac 的 `.local`，单独保管解密密钥。通过受信任的设备或文件传输方式将这两个文件分别交给 Windows。使用 NTFS 或 exFAT 介质可避免 FAT32 单文件限制。Windows 恢复时需有空间同时容纳解密归档与解包后的工作文件。

## 在 Windows 恢复

1. 安装 Python 3.10 或更高版本。在 PowerShell 进入本目录，执行以下命令，将路径替换为文件实际位置。目标目录必须尚未创建。

   ```powershell
   py -3 -m pip install cryptography
   py -3 .\migrate.py restore --archive "E:\codex-mac.backup" --key "F:\codex-mac.key" --destination "C:\CodexMigration"
   ```

2. 检查 `C:\CodexMigration\manifest.json` 中的工作目录、排除项与文件名映射。还原脚本会调整对话和项目的工作目录。历史正文里的 Mac 路径仍能帮助定位原始出处。
3. 用恢复后的目录启动单独的 Codex CLI，打开一条熟悉的对话验证。首次使用该目录时按提示重新登录。在桌面应用中可先打开还原后的 `Projects` 下的项目目录。桌面应用对隔离配置目录和旧会话的识别依版本而定。先用 CLI 验证，再尝试从同一个设置了 `CODEX_HOME` 的 PowerShell 重新启动应用。

   ```powershell
   $env:CODEX_HOME = 'C:\CodexMigration\CodexHome'
   Set-Location 'C:\CodexMigration\Projects'
   codex resume --all
   ```

4. 从应用内重新安装插件、连接服务、配置技能和 MCP。备份中的 `Reference` 供核对旧配置、桌面状态和数据库。直接用其中内容替换正在运行的 Windows 配置可能覆盖本机状态。

## 备份范围

- 本地及已归档对话、会话索引、当前工作目录关联、用户自定义技能、本地记忆、可读取的附件和生成图片。
- 已登记项目与对话引用的可用工作目录。保存项目当前文件，排除 Git 元数据、可重建的运行依赖、明确命名的凭据文件和符号链接。需要 Git 历史的项目请另外从原远端克隆。Mac 签名应用和原生插件需按 Windows 版本重新安装。
- 本机桌面设置、对话数据库、插件资料及账号项目清单的参考副本。登录令牌和远程控制身份由 Windows 重新建立。
- 备份是一次运行时快照。后续新增对话需重新导出。

[Windows 桌面版文档](https://learn.chatgpt.com/docs/windows/windows-app) · [Codex CLI 文档](https://learn.chatgpt.com/docs/codex/cli)
