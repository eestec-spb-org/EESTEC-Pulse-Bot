from aiogram import Dispatcher

from src.infrastructure.telegram.handlers.handlers import system_router, config_router, tag_router
from src.infrastructure.telegram.middlewares import MemberTrackingMiddleware


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    # Порядок важен: сначала tag_router, потом system/config при необходимости.
    dp.include_router(tag_router)
    dp.include_router(config_router)
    dp.include_router(system_router)
    # Ненавязчивый трекинг участников
    dp.message.middleware(MemberTrackingMiddleware())
    return dp
