# OpenBook

OpenBook 是一个以知识库为中心的一页式学习工作台。普通用户在同一页面沿着“资料 → 学习 → 测评 → 巩固”推进，从可信资料一直走到错题迁移训练。

## 当前可用能力

- 仅 admin 可访问的统一管理控制台，覆盖概览、用户、模型、转换、设置和高级状态
- 管理员创建、停用用户和重置临时密码
- 服务端登录会话、首次登录强制改密、CSRF 和用户数据隔离
- 多知识库创建与切换，记住每个知识库当前流程步骤
- URL、PDF、DOCX、TXT、Markdown 和粘贴文本资料
- MinerU PDF OCR 状态刷新、失败重试，受保护的原文件下载
- 基于当前知识库资料的流式 AI 助教和来源约束
- 从资料生成知识点路径、摘要、来源和学习进度
- 从教材生成概念层级、先修关系、应用路径和自学策略思维导图
- 快捷组卷与按知识点、题型、难度、题量、时长的高级组卷
- 单选、多选、判断、填空的确定性评分，以及简答、论述题的评分点判分
- 答案自动保存、服务端安全存储标准答案、交卷后结果与知识点掌握度更新
- 错题自动归档、错误分析、两种解法和最多三轮更难迁移题
- 根据真实测评与错题模式生成学习方法、练习技巧和下一轮行动计划
- 桌面与移动端的一页式四步工作台

## 本地运行

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/python manage.py create-admin admin --display-name "Administrator"
.venv/bin/python app.py
```

打开 [http://127.0.0.1:4173/login](http://127.0.0.1:4173/login)。本地未配置数据库时默认使用 `data/openbook.db`；生产环境应使用 MySQL 8+。

## 当前本机开发实例

本机 OpenBook 已切换到独立的 MySQL 数据库：

- 数据库：`openbook`
- 应用账号：`openbook_app`
- 地址：`127.0.0.1:3306`
- 字符集：`utf8mb4`
- 初始管理员用户名：`admin`
- 应用数据库密码与初始管理员密码：保存在 Git 忽略的 `.env` 中，分别见 `OPENBOOK_DATABASE_URL` 和 `OPENBOOK_LOCAL_ADMIN_PASSWORD`

当前验收基线（2026-08-11）：

- Alembic 版本：`20260811_0003`
- MySQL 已创建 14 张表
- 初始管理员真实登录验证通过
- 37 项自动化测试全部通过

`.env` 仅用于本机开发，不应提交到 Git。生产环境必须更换数据库密码和管理员密码，并通过部署系统的密钥管理功能注入。

## MySQL 配置

先创建使用 `utf8mb4` 的数据库和最小权限用户，再在 `.env` 中配置：

```dotenv
OPENBOOK_DATABASE_URL=mysql+pymysql://openbook_app:replace-me@127.0.0.1:3306/openbook?charset=utf8mb4
OPENBOOK_AUTO_CREATE_DB=false
OPENBOOK_COOKIE_SECURE=true
```

生产部署必须通过 `.venv/bin/alembic upgrade head` 执行迁移，不要依赖自动建表。上传文件默认保存在 `data/uploads/`，可用 `OPENBOOK_UPLOAD_DIR` 指向受保护的持久目录。

## 模型与 PDF 解析

AI 助教、知识点生成、组卷、主观题评分和错题迁移题使用 `.env` 中的 `HKGAI_API_TOKEN`。PDF 使用 MinerU 精确解析 API，默认启用 pipeline OCR、公式识别和表格识别；需要设置 `MINERU_API_TOKEN`。

URL 导入会拒绝本地、私有和保留网络地址；原上传文件不会通过静态目录直接公开。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests
node --check static/app.js
node --check static/login.js
node --check static/admin.js
```

测试覆盖资料解析、URL 安全、MinerU 客户端、登录与强制改密、CSRF、管理员建号、知识库持久化、跨用户资源隔离、结构化 AI 输出重试、思维导图关系校验、证据驱动学习复盘、客观题评分，以及“学习地图 → 学习计划 → 组卷 → 自动保存 → 评分 → 错题 → 方法复盘 → 迁移掌握”的完整接口闭环。
