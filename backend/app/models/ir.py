"""唯一可执行输入；操作与表达式均为封闭的、严格的白名单。"""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Identifier = Annotated[str, Field(strict=True, min_length=1, max_length=128, pattern=r"\S")]
SensorName = Literal[
    "front_distance", "left_distance", "right_distance", "rear_distance",
    "left_force", "right_force", "rear_force", "x", "y", "yaw",
    "lidar_distance", "depth_distance", "contact_force",
]
VariableName = Annotated[str, Field(strict=True, min_length=1, max_length=64)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Block(StrictModel):
    block_id: Identifier


class NumberExpr(Block):
    kind: Literal["number"]
    value: Annotated[Finite, Field(ge=-1_000_000, le=1_000_000)]


class BooleanExpr(Block):
    kind: Literal["boolean"]
    value: bool


class TextExpr(Block):
    kind: Literal["text"]
    value: Annotated[str, Field(strict=True, max_length=2000)]


class VariableExpr(Block):
    kind: Literal["variable"]
    name: VariableName


class SensorExpr(Block):
    kind: Literal["sensor"]
    name: SensorName


class ArithmeticExpr(Block):
    kind: Literal["arithmetic"]
    operator: Literal["ADD", "MINUS", "MULTIPLY", "DIVIDE", "POWER"]
    left: "Expression"
    right: "Expression"


class CompareExpr(Block):
    kind: Literal["compare"]
    operator: Literal["EQ", "NEQ", "LT", "LTE", "GT", "GTE"]
    left: "Expression"
    right: "Expression"


class LogicExpr(Block):
    kind: Literal["logic"]
    operator: Literal["AND", "OR"]
    left: "Expression"
    right: "Expression"


class NotExpr(Block):
    kind: Literal["not"]
    operand: "Expression"


class TextJoinExpr(Block):
    kind: Literal["text_join"]
    items: list["Expression"] = Field(max_length=64)


Expression = Annotated[
    Union[NumberExpr, BooleanExpr, TextExpr, VariableExpr, SensorExpr, ArithmeticExpr, CompareExpr, LogicExpr, NotExpr, TextJoinExpr],
    Field(discriminator="kind"),
]


class SetVariable(Block):
    op: Literal["set_variable"]
    name: VariableName
    value: Expression


class ChangeVariable(Block):
    op: Literal["change_variable"]
    name: VariableName
    delta: Expression


class Print(Block):
    op: Literal["print"]
    value: Expression


class ScreenWrite(Block):
    op: Literal["screen_write"]
    value: Expression


class ScreenClear(Block):
    op: Literal["screen_clear"]


class LedSet(Block):
    op: Literal["led_set"]
    led: Annotated[int, Field(strict=True, ge=1, le=3)]
    brightness: Annotated[Finite, Field(ge=0, le=100)]


class LedBreathe(Block):
    op: Literal["led_breathe"]
    led: Annotated[int, Field(strict=True, ge=1, le=3)]
    period_s: Annotated[Finite, Field(ge=0.2, le=20)]


class LedBreatheStop(Block):
    op: Literal["led_breathe_stop"]
    led: Annotated[int, Field(strict=True, ge=1, le=3)]


class UdpSend(Block):
    op: Literal["udp_send"]
    target_ip: Annotated[str, Field(min_length=7, max_length=15)]
    port: Annotated[int, Field(strict=True, ge=1, le=65535)]
    message: Expression


class UdpReceive(Block):
    op: Literal["udp_receive"]
    source_ip: Annotated[str, Field(min_length=7, max_length=15)]
    port: Annotated[int, Field(strict=True, ge=1, le=65535)]
    timeout_s: Annotated[Finite, Field(ge=0.1, le=30)]
    variable: Annotated[str, Field(min_length=1, max_length=64)]


class SetSpeed(Block):
    op: Literal["set_speed"]
    value: Annotated[Finite, Field(ge=0.01, le=1)]


class Move(Block):
    op: Literal["move"]
    direction: Literal["forward", "backward", "left", "right"]
    distance_m: Annotated[Finite, Field(ge=0, le=10)]


class Rotate(Block):
    op: Literal["rotate"]
    angle_deg: Annotated[Finite, Field(ge=-360, le=360)]


class MoveDirection(Block):
    op: Literal["move_direction"]
    angle_deg: Annotated[Finite, Field(ge=-360, le=360)]
    distance_m: Annotated[Finite, Field(ge=0, le=10)]


class SetVelocity(Block):
    op: Literal["set_velocity"]
    axis: Literal["x", "y", "rotation"]
    value: Finite


class Stop(Block):
    op: Literal["stop"]


class Wait(Block):
    op: Literal["wait"]
    seconds: Annotated[Finite, Field(ge=0, le=60)]


class Goto(Block):
    op: Literal["goto"]
    x: Annotated[Finite, Field(ge=-4, le=4)]
    y: Annotated[Finite, Field(ge=-4, le=4)]


class Avoidance(Block):
    op: Literal["avoidance"]
    enabled: bool


class Replan(Block):
    op: Literal["replan"]


class Home(Block):
    op: Literal["home"]


class Servo(Block):
    op: Literal["servo"]
    joint: Annotated[int, Field(strict=True, ge=1, le=3)]
    angle_deg: Annotated[Finite, Field(ge=0, le=180)]


class ServoReset(Block):
    op: Literal["servo_reset"]


class Repeat(Block):
    op: Literal["repeat"]
    count: Annotated[int, Field(strict=True, ge=0, le=100)] | Expression
    body: list["Instruction"]


class Until(Block):
    op: Literal["until"]
    condition: Expression
    body: list["Instruction"]


class If(Block):
    op: Literal["if"]
    condition: Expression
    then_body: list["Instruction"]
    else_body: list["Instruction"]


Instruction = Annotated[
    Union[SetVariable, ChangeVariable, Print, ScreenWrite, ScreenClear, LedSet, LedBreathe, LedBreatheStop, UdpSend, UdpReceive, SetSpeed, Move, Rotate, MoveDirection, SetVelocity, Stop, Wait,
          Goto, Avoidance, Replan, Home, Servo, ServoReset, Repeat, Until, If],
    Field(discriminator="op"),
]


class RobotIR(StrictModel):
    version: Literal[1]
    robot_id: Annotated[str, Field(strict=True, pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    start_block_id: Identifier | None
    program: list[Instruction]

    @field_validator("version", mode="before")
    @classmethod
    def integer_version(cls, value):
        if type(value) is not int:
            raise ValueError("version 必须为整数 1")
        return value


for model in (ArithmeticExpr, CompareExpr, LogicExpr, NotExpr, TextJoinExpr, Repeat, Until, If, RobotIR):
    model.model_rebuild()


OPS = frozenset([
    "set_variable", "change_variable", "print", "screen_write", "screen_clear", "led_set", "led_breathe", "led_breathe_stop", "udp_send", "udp_receive",
    "set_speed", "move", "rotate", "move_direction", "set_velocity", "stop", "wait",
    "goto", "avoidance", "replan", "home", "servo", "servo_reset", "repeat", "until", "if",
])


class Issue(StrictModel):
    severity: Literal["info", "warning", "error", "critical"]
    block_id: str | None = None
    code: str
    message: str


class ValidationResult(StrictModel):
    valid: bool
    issues: list[Issue]
