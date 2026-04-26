# Apollo (阿波罗) - Hot Wheels 业务 API 中心

> **“光明之神，颁布真理。”**

Apollo 是 HotWheel 生态系统的业务中枢，基于 FastAPI 构建，负责数据的安全分发、用户管理以及个人收藏逻辑处理。

## 🏛️ 核心职责
- **数据分发**: 提供经过整理的 Hot Wheels 車辆与模型查询接口。
- **用户管理**: 包含注册、登录、RBAC 权限控制及邮件验证。
- **个人车库**: 管理用户的收藏、上传图片及个人偏好。
- **数据一致性**: 负责维护全局唯一的确定性 ID 生成逻辑。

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
