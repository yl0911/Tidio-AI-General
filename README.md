# AI Bot General — 通用智能客服机器人

一个通用化、可插拔的 AI 客服机器人框架，支持多种大语言模型提供商和平台连接器，配备本地 MongoDB 数据存储和 Web 管理后台。

## 特性

- **多 LLM 提供商**：支持 OpenAI、Anthropic Claude、Google Gemini、DeepSeek、Ollama 等
- **可插拔连接器**：内置 Tidio 和 Demo 连接器，支持自定义扩展
- **本地数据存储**：MongoDB 存储会话记录、知识库和配置
- **Web 管理后台**：可视化管理配置、查看会话、管理知识库
- **灵活部署**：Bot 和管理后台可独立或联合运行
- **RAG 知识增强**：支持向量嵌入和检索增强生成

---

## 快速开始

### 环境要求

| 依赖 | 版本要求 |
|------|---------|
| Python | 3.10+ |
| MongoDB | 5.0+ |
| pip | 最新版 |

### 1. 安装依赖

```bash
cd D:\yl\project\Tidio-AI-General
pip install -r requirements.txt
```

### 2. 配置项目

复制示例配置并根据需要修改：

```bash
cp config.example.yaml config.yaml
```

编辑 `config.yaml`，至少需要配置以下内容：

```yaml
llm:
  provider: openai          # 或 anthropic / gemini / deepseek / ollama
  config:
    api_key: "sk-xxx"       # 你的 API Key
    model: "gpt-4o"         # 模型名称

connector:
  name: demo                # 或 tidio

database:
  host: localhost
  port: 27017
  database_name: ai_bot
```

### 3. 启动

```bash
# 同时启动 Bot 和管理后台（默认模式）
python main.py

# 仅启动 Bot
python main.py --bot-only

# 仅启动管理后台
python main.py --admin-only

# 指定配置文件
python main.py -c /path/to/config.yaml

# 覆盖管理后台端口
python main.py --admin-port 8080
```

---

## 启动参数说明

| 参数 | 缩写 | 说明 | 默认值 |
|------|------|------|--------|
| `--config` | `-c` | 配置文件路径 | `config.yaml` |
| `--bot-only` | — | 仅启动 Bot 引擎 | `false` |
| `--admin-only` | — | 仅启动管理后台 | `false` |
| `--admin-port` | — | 覆盖管理后台端口 | 配置文件中的值或 `5000` |

---

## 配置参考

### LLM 提供商

#### OpenAI

```yaml
llm:
  provider: openai
  config:
    api_key: "sk-xxx"
    model: "gpt-4o"
    temperature: 0.7
    max_tokens: 2048
```

#### Anthropic Claude

```yaml
llm:
  provider: anthropic
  config:
    api_key: "sk-ant-xxx"
    model: "claude-3-5-sonnet-20241022"
    temperature: 0.7
    max_tokens: 2048
```

#### Google Gemini

```yaml
llm:
  provider: gemini
  config:
    api_key: "AIza..."
    model: "gemini-1.5-pro"
    temperature: 0.7
```

#### DeepSeek

```yaml
llm:
  provider: deepseek
  config:
    api_key: "sk-xxx"
    model: "deepseek-chat"
    temperature: 0.7
    max_tokens: 2048
```

#### Ollama（本地部署）

```yaml
llm:
  provider: ollama
  config:
    base_url: "http://localhost:11434"
    model: "llama3"
    temperature: 0.7
```

### 平台连接器

#### Demo 连接器（内置测试）

```yaml
connector:
  name: demo
  config:
    # Demo 连接器无需额外配置
```

#### Tidio 连接器

```yaml
connector:
  name: tidio
  config:
    api_key: "your-tidio-api-key"
    webhook_secret: "your-webhook-secret"
```

#### 自定义连接器

参见下方 [创建自定义连接器](#创建自定义连接器) 章节。

### 向量嵌入

```yaml
embedding:
  provider: openai           # 或 ollama / local
  config:
    api_key: "sk-xxx"
    model: "text-embedding-3-small"
```

### 数据库

```yaml
database:
  host: localhost
  port: 27017
  database_name: ai_bot
  # username: ""             # 可选
  # password: ""             # 可选
```

### 管理后台

```yaml
admin_panel:
  enabled: true
  host: "0.0.0.0"
  port: 5000
  secret_key: "change-me-to-a-random-string"
```

---

## 项目结构

```
Tidio-AI-General/
├── main.py                 # 统一入口点
├── config.yaml             # 运行配置（需创建）
├── config.example.yaml     # 配置模板
├── requirements.txt        # Python 依赖
│
├── core/                   # 核心模块
│   ├── config.py           #   配置加载
│   ├── logging.py          #   日志系统
│   └── types.py            #   类型定义
│
├── ai/                     # AI 引擎
│   ├── client.py           #   AI 客户端（统一调用接口）
│   ├── providers/          #   LLM 提供商实现
│   │   ├── base.py         #     基类
│   │   ├── factory.py      #     工厂模式
│   │   ├── openai_provider.py
│   │   ├── anthropic_provider.py
│   │   ├── gemini_provider.py
│   │   ├── deepseek_provider.py
│   │   └── ollama_provider.py
│   └── embeddings/         #   向量嵌入
│       ├── base.py         #     嵌入基类
│       └── providers/      #     嵌入提供商实现
│
├── connectors/             # 平台连接器
│   ├── base.py             #   连接器基类
│   ├── registry.py         #   连接器注册表
│   ├── demo/               #   Demo 连接器
│   └── tidio/              #   Tidio 连接器
│
├── orchestrator/           # 编排层
│   └── bot.py              #   Bot 编排器（消息处理流程）
│
├── admin_panel/            # Web 管理后台
│   ├── app.py              #   Flask 应用工厂
│   ├── templates/          #   Jinja2 模板
│   └── static/             #   静态资源
│
├── data/                   # 数据文件
├── reports/                # 报告输出
└── tests/                  # 测试
```

---

## 创建自定义连接器

自定义连接器只需继承 `BaseConnector` 并在注册表中注册即可。

### 1. 创建连接器文件

```python
# connectors/myplatform/connector.py

from connectors.base import BaseConnector, BaseMessage, BaseSession, MessageRole
from connectors.registry import ConnectorRegistry


@ConnectorRegistry.register("myplatform")
class MyPlatformConnector(BaseConnector):
    """MyPlatform 连接器实现。"""

    async def start(self):
        """启动连接器（建立 webhook、长轮询等）。"""
        self.logger.info("MyPlatform connector started")
        # 在此建立连接...

    async def stop(self):
        """停止连接器并释放资源。"""
        self.logger.info("MyPlatform connector stopped")

    async def send_message(self, session: BaseSession, text: str):
        """向用户发送消息。"""
        # 调用平台 API 发送消息
        pass

    async def handle_incoming(self, payload: dict):
        """处理收到的消息。"""
        # 解析平台消息格式，构造 BaseMessage
        message = BaseMessage(
            role=MessageRole.USER,
            content=payload["text"],
            session_id=payload["session_id"],
        )
        # 交给编排器处理
        await self.on_message(message)
```

### 2. 在注册表中引入

确保连接器模块被导入（通常在 `connectors/__init__.py` 中）：

```python
# connectors/__init__.py
from connectors.demo.connector import DemoConnector
from connectors.tidio.connector import TidioConnector
from connectors.myplatform.connector import MyPlatformConnector  # 新增
```

### 3. 配置使用

```yaml
connector:
  name: myplatform
  config:
    api_key: "your-api-key"
    # 其他自定义配置...
```

---

## 管理后台

管理后台提供 Web 界面，默认运行在 `http://localhost:5000`。

主要功能：

- **仪表盘**：查看系统运行状态和统计
- **会话管理**：查看所有对话记录，支持搜索和筛选
- **知识库管理**：上传、编辑和删除知识库文档
- **配置管理**：在线修改运行配置（部分选项需重启生效）
- **日志查看**：实时查看系统日志

---

## MongoDB 安装与配置

### Windows

1. 从 [MongoDB 官网](https://www.mongodb.com/try/download/community) 下载 Community Server
2. 安装时选择 "Install as a Service"
3. 默认监听 `localhost:27017`

### Docker（推荐开发环境）

```bash
docker run -d \
  --name mongodb \
  -p 27017:27017 \
  -v mongo_data:/data/db \
  mongo:7
```

### 验证连接

```bash
mongosh --eval "db.runCommand({ ping: 1 })"
```

---

## 常见问题

### 1. 启动时提示 `ModuleNotFoundError`

确保已安装所有依赖：

```bash
pip install -r requirements.txt
```

### 2. MongoDB 连接失败

- 确认 MongoDB 服务正在运行：`net start MongoDB`（Windows）或 `systemctl status mongod`（Linux）
- 检查 `config.yaml` 中的数据库连接配置
- 确认端口 `27017` 未被占用

### 3. API Key 无效

- 确认 API Key 正确且未过期
- 检查网络是否能访问对应 API 服务
- 对于中国大陆用户，部分服务可能需要代理

### 4. 管理后台无法访问

- 确认防火墙未阻止对应端口
- 尝试访问 `http://127.0.0.1:5000` 代替 `localhost`
- 检查 `config.yaml` 中 `admin_panel.enabled` 是否为 `true`

### 5. 自定义连接器未加载

- 确认连接器文件已通过 `@ConnectorRegistry.register("name")` 注册
- 确认连接器模块已在 `connectors/__init__.py` 中导入
- 检查 `config.yaml` 中 `connector.name` 与注册名一致

---

## 许可证

本项目仅供内部使用。
