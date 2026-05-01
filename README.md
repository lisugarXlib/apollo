![Apollo](./LOGO.png)

# Apollo (阿波罗) - Hot Wheels 业务 API 中心

> **“光明之神，颁布真理。”**

## 🏛️ 寓意与起源
**寓意：真理与光明之神** —— 将抓取到的海量原始数据经由智慧之光整育成真理。

## 🏛️ 核心职责
- **REST API 服务**: 为全生态系统提供安全、高效的数据访问接口。
- **用户管理**: 包含注册、登录、RBAC 权限控制及邮件验证。
- **收藏逻辑处理 (User Garage)**: 管理用户的私人收藏、愿望清单及资产统计。
- **数据模型管理**: 维护全局唯一的确定性 ID 生成逻辑与数据一致性。

## 🛠️ 核心能力
- **确定性 ID 算法**: 基于哈希的 UUID 生成，确保跨设备与跨导入的记录唯一性。
- **RBAC 权限控制**: 细粒度的角色访问控制，保障数据安全。
- **高性能数据 API**: 优化的查询层与缓存机制，支持极速响应。

## 🚀 快速启动

### 环境准备
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 启动服务器
```bash
uvicorn src.main:app --reload
```

### 运行测试
```bash
pytest
```

## 🛠️ 技术栈
- **Framework**: FastAPI, Uvicorn, Starlette
- **ORM & DB**: SQLAlchemy 2.0, PostgreSQL (适配 pgvector), SQLite
- **Security**: Pydantic v2, python-jose, Passlib, Bcrypt (RBAC)

## 🔗 相关链接
- **[项目元管理 (Meta)](../hotwheel_project_meta/)**: 查看需求池与全局规约。
- **[管理前端 (Hermes)](../hermes/)**: 交互管理界面。
- **[AI 决策助理 (Athena)](../athena/)**: 智能问答引擎。
- **[数据采集引擎 (Argus)](../argus/)**: 数据抓取源头。
- **[自动抢购引擎 (Midas)](../midas/)**: 自动下单终端。
