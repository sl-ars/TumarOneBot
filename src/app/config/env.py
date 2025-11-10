from dataclasses import dataclass
from environs import Env


@dataclass
class AppConfig:
    tg_bot_token: str
    tg_chat_id: int
    tumar_users: list[str]


def load_config() -> AppConfig:
    env = Env()
    env.read_env()

    tg_bot_token: str = env.str("TG_BOT_TOKEN")
    tg_chat_id: int = env.int("TG_CHAT_ID")

    tumar_users: list[str] = [u.strip(' ') for u in env.list("TUMAR_USERS", subcast=str)]



    if not tg_bot_token:
        raise ValueError("Missing TG_BOT_TOKEN")
    if not tg_chat_id:
        raise ValueError("Missing TG_CHAT_ID")
    if not tumar_users:
        raise ValueError("TUMAR_USERNAMES is empty")

    return AppConfig(
        tg_bot_token=tg_bot_token,
        tg_chat_id=tg_chat_id,
        tumar_users=tumar_users
    )
