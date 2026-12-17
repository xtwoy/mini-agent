from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Session(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(default="新会话", min_length=1, max_length=50)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: StrictBool


class Chat(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    prompt: str = Field(min_length=1, max_length=2000)
    request_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
