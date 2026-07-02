"""Tidio WebSocket module (stub).

This package will contain the Tidio WebSocket client components:
- CAPAI/ bot WebSocket client and message processing
- Joyce/ human operator WebSocket client
- operators/ grace period and typing indicator management
- startup/ initial connection processor

To populate this module, copy the implementation files from the source project:
    Source: Tidio-AI-master/tidio/tidioapi/websocket/
    Target: connectors/tidio/websocket/

Directory structure after migration:
    websocket/
        __init__.py
        operators/
            __init__.py
            grace_period.py    <- GracePeriodManager
            typing.py          <- TypingIndicatorManager, send/stop typing
        startup/
            __init__.py
            processor.py       <- StartupProcessor

    (CAPAI/ contents are inlined into websocket/ root)
    client.py          <- WebSocketClient
    handler.py         <- WebSocketEventHandler
    operations.py      <- WebSocketOperations
    message_handler.py <- MessageHandler
    processor.py       <- MessageProcessor

    (Joyce/ contents are inlined)
    operator_client.py <- OperatorWebSocketClient

After copying, update the imports to use relative paths from the new location.
See connectors/tidio/MIGRATION_GUIDE.md for detailed instructions.
"""

# TODO: Uncomment after migrating source files
# from .client import WebSocketClient
# from .handler import WebSocketEventHandler
# from .operations import WebSocketOperations
# from .message_handler import MessageHandler
# from .processor import MessageProcessor
# from .operators.grace_period import GracePeriodManager
# from .operators.typing import TypingIndicatorManager
# from .startup.processor import StartupProcessor
# from .operator_client import OperatorWebSocketClient

__all__: list = []
