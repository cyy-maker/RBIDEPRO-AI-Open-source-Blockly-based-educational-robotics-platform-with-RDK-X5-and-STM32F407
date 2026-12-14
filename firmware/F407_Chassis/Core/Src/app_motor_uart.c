#include "app_motor_uart.h"

#include "app_can.h"
#include "main.h"

#include <stdio.h>
#include <string.h>

#define MOTOR_UART_RX_FRAME_MAX       96U
#define MOTOR_UART_RX_QUEUE_DEPTH     4U
#define MOTOR_UART_TX_BUF_LEN         96U
#define MOTOR_UART_TX_TIMEOUT_MS      20U
#define MOTOR_UART_CAN_LIMIT          1000
#define MOTOR_UART_WATCHDOG_MS        500U

#define MOTOR_CONTROL_NONE            0U
#define MOTOR_CONTROL_PWM             1U
#define MOTOR_CONTROL_SPEED           2U

#define MOTOR1_DIR                    1
#define MOTOR2_DIR                    -1
#define MOTOR3_DIR                    1
#define MOTOR4_DIR                    1

#define MOTOR_UART_BATTERY_PREFIX     "$MOTOR_4CH_Battery:"
#define MOTOR_UART_ENCODER_20MS_PREFIX "$MOTOR_4CH_Encoder_20ms:"
#define MOTOR_UART_ENCODER_TOTAL_PREFIX "$MOTOR_4CH_Encoder_Total:"

extern UART_HandleTypeDef huart1;

volatile uint32_t motor_uart_rx_frames = 0U;
volatile uint32_t motor_uart_tx_frames = 0U;
volatile uint32_t motor_uart_parse_errors = 0U;
volatile int32_t motor_battery_raw = 0;
int32_t motor_encoder_total[4] = {0};
int16_t motor_encoder_step[4] = {0};
int16_t motor_speed[4] = {0};
volatile uint32_t motor_last_rx_tick = 0U;
volatile uint8_t motor_query_battery_request = 0U;

static uint8_t motor_uart_rx_byte = 0U;
static char motor_uart_tx_buf[MOTOR_UART_TX_BUF_LEN];

static volatile char motor_uart_frame_queue[MOTOR_UART_RX_QUEUE_DEPTH][MOTOR_UART_RX_FRAME_MAX];
static volatile uint8_t motor_uart_frame_head = 0U;
static volatile uint8_t motor_uart_frame_tail = 0U;
static volatile uint8_t motor_uart_frame_count = 0U;
static volatile uint8_t motor_uart_rx_collecting = 0U;
static volatile uint8_t motor_uart_rx_len = 0U;

static volatile uint8_t motor_control_request_mode = MOTOR_CONTROL_NONE;
static volatile int16_t motor_control_request[4] = {0};
static volatile uint8_t motor_stop_request = 0U;
static volatile uint8_t motor_battery_can_reply_pending = 0U;
static volatile uint8_t motor_control_active = 0U;
static volatile uint8_t motor_watchdog_stop_sent = 1U;
static volatile uint32_t motor_last_control_rx_tick = 0U;

static const int8_t motor_dir[4] = {
  MOTOR1_DIR,
  MOTOR2_DIR,
  MOTOR3_DIR,
  MOTOR4_DIR
};

static int16_t MotorUART_ClampI16(int16_t value, int16_t min_value, int16_t max_value)
{
  if (value < min_value)
  {
    return min_value;
  }

  if (value > max_value)
  {
    return max_value;
  }

  return value;
}

static int16_t MotorUART_ClampI32ToI16(int32_t value)
{
  if (value < -32768L)
  {
    return (int16_t)-32768;
  }

  if (value > 32767L)
  {
    return (int16_t)32767;
  }

  return (int16_t)value;
}

static int32_t MotorUART_ApplyDirectionI32(int32_t value, int8_t dir)
{
  if (dir >= 0)
  {
    return value;
  }

  if (value == INT32_MIN)
  {
    return INT32_MAX;
  }

  return -value;
}

static int16_t MotorUART_ApplyDirectionI16(int16_t value, int8_t dir)
{
  return MotorUART_ClampI32ToI16(MotorUART_ApplyDirectionI32((int32_t)value, dir));
}

static bool MotorUART_SendBuffer(const char *buffer, int length)
{
  HAL_StatusTypeDef status;

  if ((length <= 0) || (length >= (int)MOTOR_UART_TX_BUF_LEN))
  {
    motor_uart_parse_errors++;
    return false;
  }

  status = HAL_UART_Transmit(&huart1, (uint8_t *)buffer, (uint16_t)length, MOTOR_UART_TX_TIMEOUT_MS);
  if (status == HAL_OK)
  {
    motor_uart_tx_frames++;
    return true;
  }

  return false;
}

static void MotorUART_GetScaledParts(int16_t value, const char **sign, int *whole, int *frac)
{
  int32_t scaled;

  scaled = value;
  if (scaled < 0)
  {
    *sign = "-";
    scaled = -scaled;
  }
  else
  {
    *sign = "";
  }

  *whole = (int)(scaled / 1000L);
  *frac = (int)(scaled % 1000L);
}

static bool MotorUART_SendScaledCommand(const char *prefix,
                                        int16_t m1,
                                        int16_t m2,
                                        int16_t m3,
                                        int16_t m4)
{
  const char *s1;
  const char *s2;
  const char *s3;
  const char *s4;
  int w1;
  int w2;
  int w3;
  int w4;
  int f1;
  int f2;
  int f3;
  int f4;
  int length;

  MotorUART_GetScaledParts(m1, &s1, &w1, &f1);
  MotorUART_GetScaledParts(m2, &s2, &w2, &f2);
  MotorUART_GetScaledParts(m3, &s3, &w3, &f3);
  MotorUART_GetScaledParts(m4, &s4, &w4, &f4);

  length = snprintf(motor_uart_tx_buf,
                    sizeof(motor_uart_tx_buf),
                    "%s%s%d.%03d,%s%d.%03d,%s%d.%03d,%s%d.%03d!",
                    prefix,
                    s1,
                    w1,
                    f1,
                    s2,
                    w2,
                    f2,
                    s3,
                    w3,
                    f3,
                    s4,
                    w4,
                    f4);

  return MotorUART_SendBuffer(motor_uart_tx_buf, length);
}

bool MotorUART_SetPWM(int16_t m1, int16_t m2, int16_t m3, int16_t m4)
{
  int16_t out1;
  int16_t out2;
  int16_t out3;
  int16_t out4;

  m1 = MotorUART_ClampI16(m1, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m2 = MotorUART_ClampI16(m2, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m3 = MotorUART_ClampI16(m3, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m4 = MotorUART_ClampI16(m4, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);

  out1 = MotorUART_ApplyDirectionI16(m1, MOTOR1_DIR);
  out2 = MotorUART_ApplyDirectionI16(m2, MOTOR2_DIR);
  out3 = MotorUART_ApplyDirectionI16(m3, MOTOR3_DIR);
  out4 = MotorUART_ApplyDirectionI16(m4, MOTOR4_DIR);

  return MotorUART_SendScaledCommand("$Car_Pwm:", out1, out2, out3, out4);
}

bool MotorUART_SetSpeed(int16_t m1, int16_t m2, int16_t m3, int16_t m4)
{
  int16_t out1;
  int16_t out2;
  int16_t out3;
  int16_t out4;

  m1 = MotorUART_ClampI16(m1, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m2 = MotorUART_ClampI16(m2, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m3 = MotorUART_ClampI16(m3, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m4 = MotorUART_ClampI16(m4, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);

  out1 = MotorUART_ApplyDirectionI16(m1, MOTOR1_DIR);
  out2 = MotorUART_ApplyDirectionI16(m2, MOTOR2_DIR);
  out3 = MotorUART_ApplyDirectionI16(m3, MOTOR3_DIR);
  out4 = MotorUART_ApplyDirectionI16(m4, MOTOR4_DIR);

  return MotorUART_SendScaledCommand("$Car:", out1, out2, out3, out4);
}

bool MotorUART_Stop(void)
{
  static const char stop_cmd[] = "$Car_Pwm:0.0,0.0,0.0,0.0!";

  return MotorUART_SendBuffer(stop_cmd, (int)(sizeof(stop_cmd) - 1U));
}

bool MotorUART_QueryBattery(void)
{
  static const char query_cmd[] = "$MOTOR_4CH_READ:battery!";

  return MotorUART_SendBuffer(query_cmd, (int)(sizeof(query_cmd) - 1U));
}

bool MotorUART_QueryEncoder20ms(void)
{
  static const char query_cmd[] = "$MOTOR_4CH_READ:encoder_20ms!";

  return MotorUART_SendBuffer(query_cmd, (int)(sizeof(query_cmd) - 1U));
}

bool MotorUART_QueryEncoderTotal(void)
{
  static const char query_cmd[] = "$MOTOR_4CH_READ:encoder_total!";

  return MotorUART_SendBuffer(query_cmd, (int)(sizeof(query_cmd) - 1U));
}

static uint32_t MotorUART_SaveAndDisableIrq(void)
{
  uint32_t primask;

  primask = __get_PRIMASK();
  __disable_irq();

  return primask;
}

static void MotorUART_RestoreIrq(uint32_t primask)
{
  if (primask == 0U)
  {
    __enable_irq();
  }
}

void MotorUART_RequestBatteryQuery(void)
{
  motor_query_battery_request = 1U;
}

void MotorUART_RequestPWM(int16_t m1, int16_t m2, int16_t m3, int16_t m4)
{
  uint32_t primask;

  m1 = MotorUART_ClampI16(m1, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m2 = MotorUART_ClampI16(m2, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m3 = MotorUART_ClampI16(m3, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m4 = MotorUART_ClampI16(m4, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);

  primask = MotorUART_SaveAndDisableIrq();
  motor_control_request[0] = m1;
  motor_control_request[1] = m2;
  motor_control_request[2] = m3;
  motor_control_request[3] = m4;
  motor_control_request_mode = MOTOR_CONTROL_PWM;
  motor_control_active = 1U;
  motor_watchdog_stop_sent = 0U;
  motor_last_control_rx_tick = HAL_GetTick();
  MotorUART_RestoreIrq(primask);
}

void MotorUART_RequestSpeed(int16_t m1, int16_t m2, int16_t m3, int16_t m4)
{
  uint32_t primask;

  m1 = MotorUART_ClampI16(m1, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m2 = MotorUART_ClampI16(m2, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m3 = MotorUART_ClampI16(m3, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);
  m4 = MotorUART_ClampI16(m4, -MOTOR_UART_CAN_LIMIT, MOTOR_UART_CAN_LIMIT);

  primask = MotorUART_SaveAndDisableIrq();
  motor_control_request[0] = m1;
  motor_control_request[1] = m2;
  motor_control_request[2] = m3;
  motor_control_request[3] = m4;
  motor_control_request_mode = MOTOR_CONTROL_SPEED;
  motor_control_active = 1U;
  motor_watchdog_stop_sent = 0U;
  motor_last_control_rx_tick = HAL_GetTick();
  MotorUART_RestoreIrq(primask);
}

void MotorUART_RequestStop(void)
{
  uint32_t primask;

  primask = MotorUART_SaveAndDisableIrq();
  motor_stop_request = 1U;
  motor_control_request_mode = MOTOR_CONTROL_NONE;
  motor_control_active = 0U;
  motor_watchdog_stop_sent = 1U;
  MotorUART_RestoreIrq(primask);
}

static void MotorUART_HandleRxByte(uint8_t byte)
{
  char ch;

  ch = (char)byte;
  motor_last_rx_tick = HAL_GetTick();

  if (ch == '$')
  {
    if (motor_uart_frame_count >= MOTOR_UART_RX_QUEUE_DEPTH)
    {
      motor_uart_rx_collecting = 0U;
      motor_uart_rx_len = 0U;
      motor_uart_parse_errors++;
      return;
    }

    motor_uart_rx_collecting = 1U;
    motor_uart_rx_len = 0U;
    motor_uart_frame_queue[motor_uart_frame_head][motor_uart_rx_len] = ch;
    motor_uart_rx_len++;
    return;
  }

  if (motor_uart_rx_collecting == 0U)
  {
    return;
  }

  if (motor_uart_rx_len >= (MOTOR_UART_RX_FRAME_MAX - 1U))
  {
    motor_uart_rx_collecting = 0U;
    motor_uart_rx_len = 0U;
    motor_uart_parse_errors++;
    return;
  }

  motor_uart_frame_queue[motor_uart_frame_head][motor_uart_rx_len] = ch;
  motor_uart_rx_len++;

  if (ch == '!')
  {
    motor_uart_frame_queue[motor_uart_frame_head][motor_uart_rx_len] = '\0';
    motor_uart_frame_head = (uint8_t)((motor_uart_frame_head + 1U) % MOTOR_UART_RX_QUEUE_DEPTH);
    motor_uart_frame_count++;
    motor_uart_rx_collecting = 0U;
    motor_uart_rx_len = 0U;
    motor_uart_rx_frames++;
  }
}

static bool MotorUART_PopFrame(char *frame)
{
  uint32_t primask;
  uint8_t index;
  uint8_t i;
  bool has_frame;

  has_frame = false;
  primask = MotorUART_SaveAndDisableIrq();
  if (motor_uart_frame_count > 0U)
  {
    index = motor_uart_frame_tail;
    for (i = 0U; i < MOTOR_UART_RX_FRAME_MAX; i++)
    {
      frame[i] = (char)motor_uart_frame_queue[index][i];
      if (frame[i] == '\0')
      {
        break;
      }
    }
    frame[MOTOR_UART_RX_FRAME_MAX - 1U] = '\0';
    motor_uart_frame_tail = (uint8_t)((motor_uart_frame_tail + 1U) % MOTOR_UART_RX_QUEUE_DEPTH);
    motor_uart_frame_count--;
    has_frame = true;
  }
  MotorUART_RestoreIrq(primask);

  return has_frame;
}

static bool MotorUART_ParseInt32(const char **cursor, int32_t *value)
{
  const char *p;
  int32_t sign;
  int64_t acc;
  uint8_t has_digit;

  p = *cursor;
  sign = 1L;
  acc = 0;
  has_digit = 0U;

  if (*p == '-')
  {
    sign = -1L;
    p++;
  }
  else if (*p == '+')
  {
    p++;
  }

  while ((*p >= '0') && (*p <= '9'))
  {
    has_digit = 1U;
    if (acc <= 2147483648LL)
    {
      acc = (acc * 10) + (int64_t)(*p - '0');
    }
    p++;
  }

  if (has_digit == 0U)
  {
    return false;
  }

  if (sign < 0)
  {
    if (acc > 2147483648LL)
    {
      *value = INT32_MIN;
    }
    else
    {
      *value = -(int32_t)acc;
    }
  }
  else
  {
    if (acc > 2147483647LL)
    {
      *value = INT32_MAX;
    }
    else
    {
      *value = (int32_t)acc;
    }
  }

  *cursor = p;
  return true;
}

static bool MotorUART_ParseFourInt32(const char *payload, int32_t values[4])
{
  const char *p;
  uint8_t i;

  p = payload;
  for (i = 0U; i < 4U; i++)
  {
    if (!MotorUART_ParseInt32(&p, &values[i]))
    {
      return false;
    }

    if (i < 3U)
    {
      if (*p != ',')
      {
        return false;
      }
      p++;
    }
    else if (*p != '!')
    {
      return false;
    }
  }

  return true;
}

static bool MotorUART_ParseSingleInt32(const char *payload, int32_t *value)
{
  const char *p;

  p = payload;
  if (!MotorUART_ParseInt32(&p, value))
  {
    return false;
  }

  return (*p == '!');
}

static void MotorUART_ProcessFrame(const char *frame)
{
  int32_t values[4];
  int32_t battery_raw;
  uint16_t battery_low16;
  uint8_t i;

  if (strncmp(frame, MOTOR_UART_BATTERY_PREFIX, sizeof(MOTOR_UART_BATTERY_PREFIX) - 1U) == 0)
  {
    if (MotorUART_ParseSingleInt32(&frame[sizeof(MOTOR_UART_BATTERY_PREFIX) - 1U], &battery_raw))
    {
      motor_battery_raw = battery_raw;
      if (motor_battery_can_reply_pending != 0U)
      {
        battery_low16 = (uint16_t)((uint32_t)battery_raw & 0xFFFFU);
        motor_battery_can_reply_pending = 0U;
        AppCAN_SendMotorDriverStatus(battery_low16);
      }
    }
    else
    {
      motor_uart_parse_errors++;
    }
  }
  else if (strncmp(frame, MOTOR_UART_ENCODER_20MS_PREFIX, sizeof(MOTOR_UART_ENCODER_20MS_PREFIX) - 1U) == 0)
  {
    if (MotorUART_ParseFourInt32(&frame[sizeof(MOTOR_UART_ENCODER_20MS_PREFIX) - 1U], values))
    {
      for (i = 0U; i < 4U; i++)
      {
        motor_encoder_step[i] = MotorUART_ApplyDirectionI16(MotorUART_ClampI32ToI16(values[i]), motor_dir[i]);
      }
    }
    else
    {
      motor_uart_parse_errors++;
    }
  }
  else if (strncmp(frame, MOTOR_UART_ENCODER_TOTAL_PREFIX, sizeof(MOTOR_UART_ENCODER_TOTAL_PREFIX) - 1U) == 0)
  {
    if (MotorUART_ParseFourInt32(&frame[sizeof(MOTOR_UART_ENCODER_TOTAL_PREFIX) - 1U], values))
    {
      for (i = 0U; i < 4U; i++)
      {
        motor_encoder_total[i] = MotorUART_ApplyDirectionI32(values[i], motor_dir[i]);
      }
    }
    else
    {
      motor_uart_parse_errors++;
    }
  }
  else
  {
    motor_uart_parse_errors++;
  }
}

static bool MotorUART_HandleStopRequest(void)
{
  uint32_t primask;
  uint8_t should_stop;

  should_stop = 0U;
  primask = MotorUART_SaveAndDisableIrq();
  if (motor_stop_request != 0U)
  {
    motor_stop_request = 0U;
    motor_control_request_mode = MOTOR_CONTROL_NONE;
    motor_control_active = 0U;
    motor_watchdog_stop_sent = 1U;
    should_stop = 1U;
  }
  MotorUART_RestoreIrq(primask);

  if (should_stop != 0U)
  {
    (void)MotorUART_Stop();
    return true;
  }

  return false;
}

static void MotorUART_HandleControlRequest(void)
{
  uint32_t primask;
  uint8_t mode;
  int16_t command[4];

  mode = MOTOR_CONTROL_NONE;
  command[0] = 0;
  command[1] = 0;
  command[2] = 0;
  command[3] = 0;

  primask = MotorUART_SaveAndDisableIrq();
  if (motor_control_request_mode != MOTOR_CONTROL_NONE)
  {
    mode = motor_control_request_mode;
    command[0] = motor_control_request[0];
    command[1] = motor_control_request[1];
    command[2] = motor_control_request[2];
    command[3] = motor_control_request[3];
    motor_control_request_mode = MOTOR_CONTROL_NONE;
  }
  MotorUART_RestoreIrq(primask);

  if (mode == MOTOR_CONTROL_PWM)
  {
    (void)MotorUART_SetPWM(command[0], command[1], command[2], command[3]);
  }
  else if (mode == MOTOR_CONTROL_SPEED)
  {
    (void)MotorUART_SetSpeed(command[0], command[1], command[2], command[3]);
  }
}

static void MotorUART_HandleBatteryRequest(void)
{
  uint8_t should_query;

  should_query = 0U;
  if (motor_query_battery_request != 0U)
  {
    motor_query_battery_request = 0U;
    should_query = 1U;
  }

  if (should_query != 0U)
  {
    if (MotorUART_QueryBattery())
    {
      motor_battery_can_reply_pending = 1U;
    }
  }
}

static void MotorUART_HandleWatchdog(void)
{
  uint32_t primask;
  uint8_t should_stop;
  uint32_t now;

  should_stop = 0U;
  now = HAL_GetTick();

  primask = MotorUART_SaveAndDisableIrq();
  if ((motor_control_active != 0U) &&
      (motor_watchdog_stop_sent == 0U) &&
      ((now - motor_last_control_rx_tick) > MOTOR_UART_WATCHDOG_MS))
  {
    motor_control_active = 0U;
    motor_watchdog_stop_sent = 1U;
    should_stop = 1U;
  }
  MotorUART_RestoreIrq(primask);

  if (should_stop != 0U)
  {
    (void)MotorUART_Stop();
  }
}

void AppMotorUART_Init(void)
{
  motor_uart_frame_head = 0U;
  motor_uart_frame_tail = 0U;
  motor_uart_frame_count = 0U;
  motor_uart_rx_collecting = 0U;
  motor_uart_rx_len = 0U;
  motor_query_battery_request = 0U;
  motor_battery_can_reply_pending = 0U;
  motor_control_request_mode = MOTOR_CONTROL_NONE;
  motor_stop_request = 0U;
  motor_control_active = 0U;
  motor_watchdog_stop_sent = 1U;

  if (HAL_UART_Receive_IT(&huart1, &motor_uart_rx_byte, 1U) != HAL_OK)
  {
    motor_uart_parse_errors++;
  }

  (void)MotorUART_Stop();
  (void)MotorUART_QueryBattery();
}

void AppMotorUART_Task(void)
{
  char frame[MOTOR_UART_RX_FRAME_MAX];

  if (MotorUART_HandleStopRequest())
  {
    return;
  }

  while (MotorUART_PopFrame(frame))
  {
    MotorUART_ProcessFrame(frame);
  }

  MotorUART_HandleControlRequest();
  MotorUART_HandleBatteryRequest();
  MotorUART_HandleWatchdog();
}

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart != &huart1)
  {
    return;
  }

  MotorUART_HandleRxByte(motor_uart_rx_byte);
  if (HAL_UART_Receive_IT(&huart1, &motor_uart_rx_byte, 1U) != HAL_OK)
  {
    motor_uart_parse_errors++;
  }
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
  if (huart != &huart1)
  {
    return;
  }

  motor_uart_parse_errors++;
  (void)HAL_UART_Receive_IT(&huart1, &motor_uart_rx_byte, 1U);
}
