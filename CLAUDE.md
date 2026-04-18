# CLAUDE.md - Apollo (API 服务器)

本文件为 Apollo Hot Wheels API 服务器的开发提供指引。

## 项目生态导航 (Ecosystem Navigation)

- **[主控入口 (Meta)](../hotwheel_project_meta/CLAUDE.md)**: 核心规范、工作流与需求池。
- **[阿耳戈斯 (Argus)](../argus/CLAUDE.md)**: 爬虫与 OCR 核心。
- **[阿波罗 (Apollo)](./CLAUDE.md)**: 本仓库（业务 API 服务器）。

## ⚠️ 强制性开发工作流 (Strict Implementation Workflow)

在开始新功能或需求时，必须严格遵守以下工作流：
1. **分析与规划**: 从零开始思考问题。创建一个清晰、正式的 `implementation_plan.md` 算子详细说明解决方案。
2. **寻求批准**: 讨论计划并等待用户的明确确认后再修改任何源代码。
3. **逐项执行**: 每次只处理一个需求。严禁进行平行的、大规模的修改。
4. **测试驱动交付 (TDD)**: 为每一个功能变更编写测试用例（如 `pytest`）。
5. **验证无回归**: 确保现有单元测试与新测试一同通过。
6. **标记完成**: 只有在验证成功后，才在 `../hotwheel_project_meta/requirement.md` 中将任务标记为 `[x]`。

## 环境配置

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 构建与运行命令

- **启动 API 服务器 (开发模式)**: `python3 -m uvicorn src.main:app --reload`
- **运行所有测试**: `pytest`
- **运行特定测试文件**: `pytest tests/test_auth_api.py`
- **运行覆盖率测试**: `pytest --cov=src`

## 代码架构

### 核心组件

- `src/main.py`: FastAPI 应用入口，挂载路由和静态文件。
- `src/models.py`: SQLAlchemy 数据库模型（用户、车库、HotWheels 数据）。
- `src/schemas.py`: Pydantic 模型，用于请求/响应验证。
- `src/database.py`: 数据库连接和会话管理。
- `src/routers/`: API 路由模块（认证、用户、车库）。
- `src/utils/id_generator.py`: Hot Wheels 对象的确定性 ID 生成器。

## 开发准则

- **架构**: 保持模型 (Models)、模式 (Schemas) 和路由 (Routers) 的清晰分离。
- **REST 规范**: 使用适当的 HTTP 方法（GET, POST, PUT, DELETE）和状态码。
- **安全性**: 
    - 通过 `src/auth.py` 中的依赖项强制执行 RBAC 权限控制。
    - 敏感操作（写入/删除）需要 `admin` 角色。
    - 响应中严禁返回用户密码。
- **导入**: 在 `src` 包内部使用相对导入（例如 `from . import models`）。
- **数据完整性**: 车辆/车模的 ID 生成必须使用 `id_generator.py` 中的确定性逻辑。
- **测试**: 每一个新端点或逻辑变更必须在 `tests/` 中有对应的测试。
