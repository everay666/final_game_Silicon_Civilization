"""方案中的词汇表；不包含决策或动作合法性判断。"""
from enum import Enum


class Personality(str, Enum):
    SELFISH = "selfish"
    GENEROUS = "generous"
    FAIR = "fair"
    PUNISHER = "punisher"


class ActionKind(str, Enum):
    MOVE = "MOVE"
    HARVEST = "HARVEST"
    FETCH_WATER = "FETCH_WATER"
    GIVE = "GIVE"
    PICKUP = "PICKUP"
    REST = "REST"
    IDLE = "IDLE"
    DEFEND = "DEFEND"
    ROB = "ROB"
    ATTACK = "ATTACK"
    HUNT = "HUNT"
    # DEAD is an engine state, not a command an agent may request.


class ActionState(str, Enum):
    """用户已确认：DEAD仅用于引擎报告，不是策略可提交的指令。"""

    MOVE = "MOVE"
    HARVEST = "HARVEST"
    FETCH_WATER = "FETCH_WATER"
    GIVE = "GIVE"
    PICKUP = "PICKUP"
    REST = "REST"
    IDLE = "IDLE"
    DEFEND = "DEFEND"
    ROB = "ROB"
    ATTACK = "ATTACK"
    HUNT = "HUNT"
    GOVERNANCE = "GOVERNANCE"
    DEAD = "DEAD"


class SocialKind(str, Enum):
    APPLY = "apply"
    ACCEPT = "accept"
    JOIN = "join"
    LEAVE = "leave"
    PROPOSE = "propose"
    VOTE = "vote"


class RunStatus(str, Enum):
    READY = "READY"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    FINISHED = "FINISHED"


class DecisionMode(str, Enum):
    CODE = "code"
    MOCK = "mock"
    LLM = "llm"
