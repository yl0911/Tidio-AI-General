# Tidio Connector Migration Guide

This guide explains how to populate the `connectors/tidio/` module with the actual Tidio platform implementation from the source project (`Tidio-AI-master/tidio/tidioapi/`).

## Overview

The `TidioConnector` in `connectors/tidio/connector.py` is currently a stub that delegates to the underlying Tidio API modules. To make it fully functional, you need to copy the implementation files from the source project and update their imports.

## Source Project Structure

```
Tidio-AI-master/
  tidio/
    tidioapi/
      __init__.py
      web/
        __init__.py
        client.py          # TidioAPIClient - REST API client
        tag_sync.py         # TidioTagSync - visitor tag management
      websocket/
        __init__.py
        CAPAI/
          __init__.py
          client.py         # WebSocketClient
          handler.py        # WebSocketEventHandler
          operations.py     # WebSocketOperations
          message_handler.py # MessageHandler
          processor.py      # MessageProcessor
          mongodb_prompt_loader.py # MongoDBPromptLoader
          operators/
            __init__.py
            grace_period.py  # GracePeriodManager
            typing.py        # TypingIndicatorManager
          startup/
            __init__.py
            processor.py     # StartupProcessor
        Joyce/
          __init__.py
          operator_client.py # OperatorWebSocketClient
```

## Target Structure

```
connectors/tidio/
  __init__.py              # exports TidioConnector
  connector.py             # TidioConnector (BaseConnector implementation)
  adapter.py               # message format adapter
  MIGRATION_GUIDE.md       # this file
  web/
    __init__.py            # exports TidioAPIClient, TidioTagSync
    client.py              # <- copy from tidioapi/web/client.py
    tag_sync.py            # <- copy from tidioapi/web/tag_sync.py
  websocket/
    __init__.py            # exports all WebSocket components
    client.py              # <- copy from tidioapi/websocket/CAPAI/client.py
    handler.py             # <- copy from tidioapi/websocket/CAPAI/handler.py
    operations.py          # <- copy from tidioapi/websocket/CAPAI/operations.py
    message_handler.py     # <- copy from tidioapi/websocket/CAPAI/message_handler.py
    processor.py           # <- copy from tidioapi/websocket/CAPAI/processor.py
    mongodb_prompt_loader.py # <- copy from tidioapi/websocket/CAPAI/mongodb_prompt_loader.py
    operator_client.py     # <- copy from tidioapi/websocket/Joyce/operator_client.py
    operators/
      __init__.py
      grace_period.py      # <- copy from tidioapi/websocket/CAPAI/operators/grace_period.py
      typing.py            # <- copy from tidioapi/websocket/CAPAI/operators/typing.py
    startup/
      __init__.py
      processor.py         # <- copy from tidioapi/websocket/CAPAI/startup/processor.py
```

## Step-by-Step Migration

### Step 1: Copy REST API Files

```bash
# From the project root (Tidio-AI-General)
cp ../../Tidio-AI-master/tidio/tidioapi/web/client.py connectors/tidio/web/client.py
cp ../../Tidio-AI-master/tidio/tidioapi/web/tag_sync.py connectors/tidio/web/tag_sync.py
```

### Step 2: Copy WebSocket Files (CAPAI)

```bash
# CAPAI root files
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/client.py connectors/tidio/websocket/client.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/handler.py connectors/tidio/websocket/handler.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/operations.py connectors/tidio/websocket/operations.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/message_handler.py connectors/tidio/websocket/message_handler.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/processor.py connectors/tidio/websocket/processor.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/mongodb_prompt_loader.py connectors/tidio/websocket/mongodb_prompt_loader.py

# Operators
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/operators/grace_period.py connectors/tidio/websocket/operators/grace_period.py
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/operators/typing.py connectors/tidio/websocket/operators/typing.py

# Startup
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/CAPAI/startup/processor.py connectors/tidio/websocket/startup/processor.py
```

### Step 3: Copy WebSocket Files (Joyce)

```bash
cp ../../Tidio-AI-master/tidio/tidioapi/websocket/Joyce/operator_client.py connectors/tidio/websocket/operator_client.py
```

### Step 4: Update Imports

The source files use imports relative to the old package structure (`tidio.tidioapi.*`). These need to be updated to the new structure (`connectors.tidio.*`).

#### Common import changes:

| Old Import | New Import |
|------------|------------|
| `from ...core.logging import log` | `from core.logging import log` (or update to new core location) |
| `from ...core.utils.formatting import format_conversation` | `from core.utils.formatting import format_conversation` |
| `from ...core.utils.text import clean_markdown` | `from core.utils.text import clean_markdown` |
| `from ...core.config import ...` | `from core.config import ...` |
| `from ...core.types import ...` | `from core.types import ...` |
| `from ..web.client import TidioAPIClient` | `from ..web.client import TidioAPIClient` (unchanged) |
| `from ..web.tag_sync import TidioTagSync` | `from ..web.tag_sync import TidioTagSync` (unchanged) |
| `from .CAPAI.client import WebSocketClient` | `from .client import WebSocketClient` |
| `from .CAPAI.handler import WebSocketEventHandler` | `from .handler import WebSocketEventHandler` |
| `from .CAPAI.operations import WebSocketOperations` | `from .operations import WebSocketOperations` |
| `from .Joyce import OperatorWebSocketClient` | `from .operator_client import OperatorWebSocketClient` |

#### In `connectors/tidio/web/__init__.py`:

Uncomment the existing TODO imports:
```python
from .client import TidioAPIClient
from .tag_sync import TidioTagSync

__all__ = ["TidioAPIClient", "TidioTagSync"]
```

#### In `connectors/tidio/websocket/__init__.py`:

Uncomment the existing TODO imports:
```python
from .client import WebSocketClient
from .handler import WebSocketEventHandler
from .operations import WebSocketOperations
from .message_handler import MessageHandler
from .processor import MessageProcessor
from .operators.grace_period import GracePeriodManager
from .operators.typing import TypingIndicatorManager
from .startup.processor import StartupProcessor
from .operator_client import OperatorWebSocketClient

__all__ = [
    "WebSocketClient", "WebSocketEventHandler", "WebSocketOperations",
    "MessageHandler", "MessageProcessor", "GracePeriodManager",
    "TypingIndicatorManager", "StartupProcessor", "OperatorWebSocketClient",
]
```

### Step 5: Update TidioConnector to Use Migrated Modules

In `connectors/tidio/connector.py`, uncomment the initialization code in each method:

1. In `connect()`: Uncomment the TidioAPIClient, WebSocketClient, WebSocketOperations, and TidioTagSync initialization.
2. In `send_message()`: Uncomment the WebSocketOperations delegation.
3. In `receive_messages()`: Wire up the WebSocketEventHandler to feed into `self._message_queue`.
4. In `fetch_conversation()`: Uncomment the TidioAPIClient usage.
5. In `fetch_visitor_info()`: Uncomment the TidioAPIClient usage.
6. In `send_typing_indicator()`: Uncomment the typing operations delegation.
7. In `transfer_to_human()`: Uncomment the WebSocketOperations transfer.
8. In `sync_tags()`: Uncomment the TidioTagSync usage.

### Step 6: Verify

```bash
# Run a quick import test
python -c "from connectors.tidio import TidioConnector; print('Import OK')"

# Run the full test suite
python -m pytest tests/ -v
```

## Notes

- The `core/` module (logging, config, types, utils) is shared infrastructure. Ensure it has been migrated to `Tidio-AI-General/core/` before updating imports.
- The adapter module (`connectors/tidio/adapter.py`) does not need any source files copied -- it is a new addition that handles message format conversion.
- If you encounter circular import errors, check that `__init__.py` files use lazy imports or conditional imports where needed.
- The `mongodb_prompt_loader.py` may require additional dependencies (pymongo). Check `requirements.txt` for the full list.
