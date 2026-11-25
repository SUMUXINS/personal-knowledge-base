# 个人知识库

浏览[工作](02_Work/README.md)、[生活](03_Life/README.md)、[健康](04_Health/README.md)、[运动](05_Exercise/README.md)和[爱好](06_Hobbies/README.md)五个分类。运行索引生成命令后，可从本地 `INDEX.md` 检索条目。

## 新增一篇笔记

1. 登记原件定位、记录日期、覆盖范围和确认程度，在 `01_Profile/sources.md` 的 Markdown 表格首列登记稳定编号（如 `| S1 | … |`）。原始资料留在原处。
2. 从 [模板目录](90_Templates/) 复制合适模板。按主要用途选一个主领域，其他领域填入 secondary_categories。每篇只写一个主题。不确定时放入 [收件箱](00_Inbox/)，将 primary_category 设为 null，正文写明原因和候选分类。
3. 替换模板 ID、标题、来源及日期。日期用 YYYY-MM-DD，review_date 可留 null。健康、医疗、财务、家庭及身份信息标 high。检查正文、标识符和来源路径是否泄露隐私。
4. confidence 用 confirmed（本人确认）、sourced（有资料依据）、inferred（推断）或 unconfirmed（待确认）。未知写在具体字段旁。同一篇内不同依据的陈述分别标明来源与日期。冲突保留双方记录与时间，登记到本地待确认清单，采用最新本人明确确认的信息。
5. related 填关联笔记 ID，正文使用相对链接。移动笔记保留 ID 并调整链接。主要用途优先于主题词，例如烹饪创作归爱好，饮食健康管理归健康。个人明确规则优先。
6. 在本库根目录运行 `ruby scripts/kb.rb build` 更新索引，再运行 `ruby scripts/kb.rb check` 校验。归档时使用[归档目录](99_Archive/)。待复盘清单按运行当日计算。

## 标签

时间用 current、history、waiting，状态用 active、blocked、completed，目标用 short-term、long-term，复核用 needs-review、needs-confirmation，内容用 fact、preference、idea、reference。YAML 中写标签名即可。

## 私有仓库的提交边界

密码、令牌、私钥、证件图像和银行卡信息禁止入库。原始导出、工作区备份和配置仅在本地保管。私库中的文件名、索引与历史版本同样可能暴露信息。提交前检查具体差异与授权范围，将框架和资料分开审查。规则扫描只能提示常见格式。
