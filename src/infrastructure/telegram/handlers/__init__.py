# экспорт роутеров для удобства, если понадобится
from .config import config_router
from .system import system_router
from .tag_all import tag_router as tag_all_router
from .tag_groups import tag_groups_router

__all__ = ["system_router", "config_router", "tag_all_router", "tag_groups_router"]
