from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Position(IntEnum):
    GOALKEEPER = 1
    DEFENDER = 2
    MIDFIELDER = 3
    FORWARD = 4


class GameCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    gameweek: int = Field(ge=1, le=38)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Game name cannot be blank.")
        return name


class ParticipantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Participant name cannot be blank.")
        return name


class ParticipantOrderUpdate(BaseModel):
    participant_ids: list[str] = Field(min_length=2)


class PickCreate(BaseModel):
    player_id: int = Field(gt=0)


GameStatus = Literal["setup", "drafting", "complete"]

